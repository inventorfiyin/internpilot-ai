"""Job discovery across Job Search APIs, ATS boards (Greenhouse/Lever/Ashby), and custom company URLs."""

from __future__ import annotations

import json
import random
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from src.config import ATS_COMPANIES_PATH, Settings

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
BROWSER_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
IGNORED_EMAIL_DOMAINS = {
    "example.com", "sentry.io", "wixpress.com", "w3.org", "schema.org",
    "googleapis.com", "googleusercontent.com", "github.com",
}
IGNORED_EMAIL_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js")
PRIORITY_EMAIL_PREFIXES = ("intern", "career", "careers", "job", "jobs", "hr", "talent", "recruit", "recruiting", "people", "hello", "contact", "info")


@dataclass
class JobListing:
    external_id: str
    title: str
    company: str
    location: str
    url: str
    source: str
    description: str
    contact_email: str = ""
    tags: list[str] = field(default_factory=list)


def _matches_keywords(text: str, keywords: Iterable[str]) -> bool:
    kw_list = [k.strip().lower() for k in keywords if k.strip()]
    if not kw_list:
        return True
    lower = text.lower()
    return any(k in lower for k in kw_list)


def extract_emails_from_html(html: str) -> list[str]:
    """Extract and rank valid contact/careers email addresses from HTML."""
    soup = BeautifulSoup(html, "html.parser")
    found: set[str] = set()

    for a in soup.find_all("a", href=True):
        href = a["href"]
        if href.lower().startswith("mailto:"):
            addr = href[7:].split("?")[0].strip().lower()
            if EMAIL_REGEX.fullmatch(addr):
                found.add(addr)

    text = soup.get_text(" ")
    for match in EMAIL_REGEX.findall(text):
        found.add(match.lower())

    valid: list[str] = []
    for email in found:
        if email.endswith(IGNORED_EMAIL_EXTENSIONS):
            continue
        domain = email.split("@")[-1]
        if domain in IGNORED_EMAIL_DOMAINS:
            continue
        valid.append(email)

    def _priority(addr: str) -> tuple[int, str]:
        local = addr.split("@")[0]
        for idx, prefix in enumerate(PRIORITY_EMAIL_PREFIXES):
            if prefix in local:
                return (idx, addr)
        return (len(PRIORITY_EMAIL_PREFIXES), addr)

    return sorted(valid, key=_priority)


def search_remotive(keywords: list[str], limit: int = 30, timeout: int = 15) -> list[JobListing]:
    """Fetch jobs from Remotive public API and filter by keywords."""
    resp = requests.get("https://remotive.com/api/remote-jobs", headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    jobs_data = resp.json().get("jobs", [])

    results: list[JobListing] = []
    for item in jobs_data:
        title = item.get("title", "")
        desc_raw = item.get("description", "")
        desc = BeautifulSoup(desc_raw, "html.parser").get_text(" ", strip=True)
        combined = f"{title} {item.get('category', '')} {desc}"
        if not _matches_keywords(combined, keywords):
            continue
        results.append(
            JobListing(
                external_id=f"remotive:{item.get('id')}",
                title=title,
                company=item.get("company_name", "Unknown"),
                location=item.get("candidate_required_location", "Remote"),
                url=item.get("url", ""),
                source="remotive",
                description=desc[:4000],
                tags=item.get("tags") or [],
            )
        )
        if len(results) >= limit:
            break
    return results


def search_arbeitnow(keywords: list[str], limit: int = 30, timeout: int = 15) -> list[JobListing]:
    """Fetch jobs from Arbeitnow public API and filter by keywords."""
    resp = requests.get("https://www.arbeitnow.com/api/job-board-api", headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    jobs_data = resp.json().get("data", [])

    results: list[JobListing] = []
    for item in jobs_data:
        title = item.get("title", "")
        desc = BeautifulSoup(item.get("description", ""), "html.parser").get_text(" ", strip=True)
        combined = f"{title} {' '.join(item.get('tags') or [])} {desc}"
        if not _matches_keywords(combined, keywords):
            continue
        results.append(
            JobListing(
                external_id=f"arbeitnow:{item.get('slug')}",
                title=title,
                company=item.get("company_name", "Unknown"),
                location=item.get("location", "Remote"),
                url=item.get("url", ""),
                source="arbeitnow",
                description=desc[:4000],
                tags=item.get("tags") or [],
            )
        )
        if len(results) >= limit:
            break
    return results


def search_jsearch(query: str, api_key: str, limit: int = 20, timeout: int = 20) -> list[JobListing]:
    """Search LinkedIn/Indeed/Glassdoor jobs via RapidAPI JSearch."""
    if not api_key:
        return []
    url = "https://jsearch.p.rapidapi.com/search"
    headers = {
        "X-RapidAPI-Key": api_key,
        "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
    }
    params = {"query": query, "page": "1", "num_pages": "2", "employment_types": "INTERN"}
    resp = requests.get(url, headers=headers, params=params, timeout=timeout)
    resp.raise_for_status()
    items = resp.json().get("data", [])

    results: list[JobListing] = []
    for item in items[:limit]:
        loc_parts = [item.get("job_city") or "", item.get("job_country") or ""]
        location = ", ".join(p for p in loc_parts if p) or ("Remote" if item.get("job_is_remote") else "Unspecified")
        results.append(
            JobListing(
                external_id=f"jsearch:{item.get('job_id')}",
                title=item.get("job_title", ""),
                company=item.get("employer_name", "Unknown"),
                location=location,
                url=item.get("job_apply_link") or item.get("job_google_link") or "",
                source="jsearch",
                description=(item.get("job_description") or "")[:4000],
            )
        )
    return results


def search_adzuna(query: str, app_id: str, app_key: str, country: str = "us", limit: int = 20, timeout: int = 15) -> list[JobListing]:
    """Search jobs via Adzuna API."""
    if not (app_id and app_key):
        return []
    url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/1"
    params = {
        "app_id": app_id,
        "app_key": app_key,
        "what": query,
        "results_per_page": min(limit, 50),
    }
    resp = requests.get(url, params=params, timeout=timeout)
    resp.raise_for_status()
    items = resp.json().get("results", [])

    results: list[JobListing] = []
    for item in items:
        results.append(
            JobListing(
                external_id=f"adzuna:{item.get('id')}",
                title=item.get("title", ""),
                company=(item.get("company") or {}).get("display_name", "Unknown"),
                location=(item.get("location") or {}).get("display_name", ""),
                url=item.get("redirect_url", ""),
                source="adzuna",
                description=(item.get("description") or "")[:4000],
            )
        )
    return results


def _fetch_greenhouse_company(slug: str, keywords: list[str], timeout: int = 10) -> list[JobListing]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    if resp.status_code != 200:
        return []
    out: list[JobListing] = []
    for job in resp.json().get("jobs", []):
        title = job.get("title", "")
        content = BeautifulSoup(job.get("content", "") or "", "html.parser").get_text(" ", strip=True)
        if not _matches_keywords(f"{title} {content}", keywords):
            continue
        out.append(
            JobListing(
                external_id=f"greenhouse:{slug}:{job.get('id')}",
                title=title,
                company=slug.capitalize(),
                location=(job.get("location") or {}).get("name", "Unspecified"),
                url=job.get("absolute_url", ""),
                source="greenhouse",
                description=content[:4000],
            )
        )
    return out


def _fetch_lever_company(slug: str, keywords: list[str], timeout: int = 10) -> list[JobListing]:
    url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    if resp.status_code != 200:
        return []
    out: list[JobListing] = []
    for job in resp.json():
        title = job.get("text", "")
        content = job.get("descriptionPlain", "")
        if not _matches_keywords(f"{title} {content}", keywords):
            continue
        cats = job.get("categories") or {}
        out.append(
            JobListing(
                external_id=f"lever:{slug}:{job.get('id')}",
                title=title,
                company=slug.capitalize(),
                location=cats.get("location", "Unspecified"),
                url=job.get("hostedUrl", ""),
                source="lever",
                description=content[:4000],
            )
        )
    return out


def _fetch_ashby_company(slug: str, keywords: list[str], timeout: int = 10) -> list[JobListing]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    if resp.status_code != 200:
        return []
    out: list[JobListing] = []
    for job in resp.json().get("jobs", []):
        title = job.get("title", "")
        content = BeautifulSoup(job.get("descriptionHtml", "") or "", "html.parser").get_text(" ", strip=True)
        if not _matches_keywords(f"{title} {content}", keywords):
            continue
        out.append(
            JobListing(
                external_id=f"ashby:{slug}:{job.get('id')}",
                title=title,
                company=slug.capitalize(),
                location=job.get("location", "Unspecified"),
                url=job.get("jobUrl", ""),
                source="ashby",
                description=content[:4000],
            )
        )
    return out


def search_ats_boards(
    keywords: list[str],
    ats_file: Path = ATS_COMPANIES_PATH,
    max_workers: int = 10,
) -> list[JobListing]:
    """Query Greenhouse, Lever, and Ashby boards concurrently."""
    if not ats_file.exists():
        return []
    data = json.loads(ats_file.read_text(encoding="utf-8"))
    tasks = []
    results: list[JobListing] = []

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        for slug in data.get("greenhouse", []):
            tasks.append(pool.submit(_fetch_greenhouse_company, slug, keywords))
        for slug in data.get("lever", []):
            tasks.append(pool.submit(_fetch_lever_company, slug, keywords))
        for slug in data.get("ashby", []):
            tasks.append(pool.submit(_fetch_ashby_company, slug, keywords))

        for fut in as_completed(tasks):
            try:
                results.extend(fut.result())
            except Exception:
                continue
    return results


def _is_safe_public_url(url: str) -> bool:
    """Block SSRF targets (localhost, private IPs, non-http schemes)."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        host = (parsed.hostname or "").lower()
        if not host or host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.startswith(("10.", "192.168.", "169.254.", "172.16.")):
            return False
        return True
    except Exception:
        return False


def crawl_custom_company_url(url: str, timeout: int = 5) -> JobListing | None:
    """Fast-crawl a company career/contact URL with automatic root-domain fallback on 403/404."""
    clean_url = url.strip()
    if not clean_url:
        return None
    if not clean_url.startswith(("http://", "https://")):
        clean_url = "https://" + clean_url
    if not _is_safe_public_url(clean_url):
        return None

    resp = requests.get(clean_url, headers=BROWSER_HEADERS, timeout=timeout, allow_redirects=True)
    if resp.status_code in (403, 404, 500):
        # Fall back to the final host's root homepage if /careers or /jobs path moved or returned 403/404
        final_parsed = urlparse(resp.url or clean_url)
        root_url = f"{final_parsed.scheme}://{final_parsed.netloc}/"
        if root_url != clean_url and _is_safe_public_url(root_url):
            root_resp = requests.get(root_url, headers=BROWSER_HEADERS, timeout=timeout, allow_redirects=True)
            if root_resp.status_code == 200:
                resp = root_resp
                clean_url = root_url

    resp.raise_for_status()
    html = resp.text
    emails = extract_emails_from_html(html)

    soup = BeautifulSoup(html, "html.parser")
    direct_apply_url = clean_url
    base_netloc = urlparse(clean_url).netloc

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        label = a.get_text(" ", strip=True).lower()
        if any(k in href.lower() or k in label for k in ("intern", "siwes", "student", "industrial")):
            direct_apply_url = urljoin(clean_url, href)
            break

    if not emails:
        # Check up to 2 contact/careers sublinks (plus /contact fallback) to find a real email
        sublinks: list[str] = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if any(k in href.lower() for k in ("contact", "career", "intern")):
                full = urljoin(clean_url, href)
                if urlparse(full).netloc == base_netloc and full != clean_url and full not in sublinks:
                    sublinks.append(full)
            if len(sublinks) >= 2:
                break
        if not sublinks:
            sublinks.append(f"https://{base_netloc}/contact")
        for sub in sublinks:
            try:
                sub_resp = requests.get(sub, headers=BROWSER_HEADERS, timeout=timeout)
                if sub_resp.status_code == 200:
                    emails.extend(extract_emails_from_html(sub_resp.text))
                    if emails:
                        break
            except Exception:
                continue

    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ")).strip()
    domain = base_netloc.replace("www.", "")
    parts = [p for p in domain.split(".") if p not in ("nigeria", "com", "ng", "co", "uk", "org", "tw")]
    company_name = (parts[0] if parts else domain.split(".")[0]).capitalize()
    title = soup.title.string.strip() if soup.title and soup.title.string else f"Internship Inquiry - {company_name}"

    return JobListing(
        external_id=f"custom:{domain}",
        title=title[:120],
        company=company_name,
        location="See website",
        url=direct_apply_url,
        source="custom_url",
        description=text[:4000],
        contact_email=emails[0] if emails else "",
    )


def search_live_web_internships(
    keywords: list[str],
    region: str = "All",
    limit: int = 40,
    timeout: int = 8,
) -> list[JobListing]:
    """Search Bing RSS & Google News RSS for live internships matching any discipline (Chemical, Embedded, Mech, Civil, Software, etc.)."""
    kw_clean = [k.strip() for k in keywords if k.strip() and k.strip().lower() not in ("intern", "internship")]
    kw_part = " ".join(kw_clean[:3]) if kw_clean else "engineering"
    region_norm = region.lower()

    if region_norm == "nigeria":
        queries = [
            f'"{kw_part}" internship OR SIWES Nigeria 2027 -graduate -nysc',
            f'{kw_part} industrial training Lagos Abuja Port Harcourt',
            f'site:myjobmag.com OR site:jobberman.com {kw_part} intern',
            f'{kw_part} undergraduate internship Nigeria careers',
        ]
    elif region_norm == "uk":
        queries = [
            f'{kw_part} summer internship undergraduate UK 2027 -graduate',
            f'site:gradcracker.com OR site:targetjobs.co.uk {kw_part} internship',
            f'{kw_part} industrial placement student UK 2027',
        ]
    elif region_norm == "taiwan":
        queries = [
            f'{kw_part} summer internship Taiwan 2027 student',
            f'{kw_part} intern Taiwan careers',
        ]
    elif region_norm == "europe_global":
        queries = [
            f'{kw_part} summer internship undergraduate Europe Germany Netherlands 2027',
            f'{kw_part} internship Singapore Japan Canada 2027 student',
        ]
    else:
        queries = [
            f'{kw_part} summer internship undergraduate 2027 -graduate',
            f'{kw_part} internship SIWES Nigeria 2027 -nysc',
            f'{kw_part} summer internship UK Europe Taiwan 2027',
            f'site:gradcracker.com OR site:myjobmag.com {kw_part} intern',
        ]

    results: list[JobListing] = []
    seen_links: set[str] = set()
    per_query = max(10, limit // len(queries))

    def _fetch_rss(url: str, params: dict, tag_loc: str) -> list[JobListing]:
        out: list[JobListing] = []
        resp = requests.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "xml")
        for idx, item in enumerate(soup.find_all("item")[:per_query]):
            title = item.title.get_text(strip=True) if item.title else "Internship"
            link = item.link.get_text(strip=True) if item.link else ""
            if not link or link in seen_links:
                continue
            seen_links.add(link)
            desc = item.description.get_text(" ", strip=True) if item.description else ""
            domain = urlparse(link).netloc.replace("www.", "") if link else "web"
            company = domain.split(".")[0].capitalize() if domain else "Web"
            out.append(
                JobListing(
                    external_id=f"web:{domain}:{idx}:{abs(hash(link)) % 100000}",
                    title=title[:120],
                    company=company,
                    location=tag_loc,
                    url=link,
                    source="live_web",
                    description=desc[:2000],
                )
            )
        return out

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = []
        for q in queries:
            loc = "Nigeria" if "nigeria" in q.lower() or "myjobmag" in q.lower() else (region if region != "All" else "Global / See link")
            futs.append(pool.submit(_fetch_rss, "https://www.bing.com/search", {"q": q, "format": "rss"}, loc))
        # Also query Google News RSS for fresh internship announcements in the exact field & region
        gn_params = {"q": f"{kw_part} internship {region if region != 'All' else 'Nigeria OR UK OR Europe'} 2027", "hl": "en-GB", "gl": "GB", "ceid": "GB:en"}
        futs.append(
            pool.submit(
                _fetch_rss,
                "https://news.google.com/rss/search",
                gn_params,
                region if region != "All" else "Global (Excl. USA)",
            )
        )
        for fut in as_completed(futs):
            try:
                results.extend(fut.result())
            except Exception:
                continue

    return results[:limit]


def discover_all_jobs(
    keywords: list[str],
    settings: Settings,
    company_urls: list[str] | None = None,
    region: str = "All",
    max_custom_urls: int = 15,
    exclude_domains: set[str] | None = None,
    use_remotive: bool = True,
    use_arbeitnow: bool = True,
    use_ats: bool = True,
    use_jsearch: bool = True,
    use_adzuna: bool = True,
    use_custom_urls: bool = True,
    use_live_web: bool = True,
) -> tuple[list[JobListing], list[str]]:
    """Run enabled job discovery sources concurrently and return deduplicated listings."""
    listings: list[JobListing] = []
    warnings: list[str] = []
    query = " ".join(keywords) if keywords else "software engineering intern"

    with ThreadPoolExecutor(max_workers=6) as top_pool:
        futures: dict = {}
        if use_live_web:
            futures[top_pool.submit(search_live_web_internships, keywords, region)] = "Live Web"
        if use_remotive:
            futures[top_pool.submit(search_remotive, keywords, 20, 8)] = "Remotive"
        if use_arbeitnow:
            futures[top_pool.submit(search_arbeitnow, keywords, 20, 8)] = "Arbeitnow"
        if use_ats:
            futures[top_pool.submit(search_ats_boards, keywords)] = "ATS boards"
        if use_jsearch and settings.rapidapi_jsearch_key:
            futures[top_pool.submit(search_jsearch, query, settings.rapidapi_jsearch_key)] = "JSearch"
        if use_adzuna and settings.adzuna_app_id and settings.adzuna_app_key:
            futures[top_pool.submit(search_adzuna, query, settings.adzuna_app_id, settings.adzuna_app_key)] = "Adzuna"

        for fut in as_completed(futures):
            name = futures[fut]
            try:
                listings.extend(fut.result())
            except Exception as exc:
                warnings.append(f"{name} error: {exc}")

    if use_custom_urls and company_urls:
        excluded = exclude_domains or set()
        fresh_urls = [
            u for u in company_urls
            if urlparse(u).netloc.replace("www.", "").lower() not in excluded
        ]
        pool_urls = fresh_urls if fresh_urls else list(company_urls)
        # Keep top prioritized industry matches first, shuffle the rest for variety
        top_slice = pool_urls[: max(10, max_custom_urls // 2)]
        rest_slice = pool_urls[max(10, max_custom_urls // 2) :]
        random.shuffle(rest_slice)
        urls_to_scan = (top_slice + rest_slice)[:max_custom_urls]
        with ThreadPoolExecutor(max_workers=24) as pool:
            futs = {pool.submit(crawl_custom_company_url, u, 4): u for u in urls_to_scan}
            for fut in as_completed(futs):
                url = futs[fut]
                try:
                    item = fut.result()
                    if item:
                        listings.append(item)
                except Exception as exc:
                    warnings.append(f"Custom URL ({url}) skipped: {exc}")

    # Deduplicate by external_id
    seen: set[str] = set()
    unique: list[JobListing] = []
    for job in listings:
        if job.external_id not in seen:
            seen.add(job.external_id)
            unique.append(job)
    return unique, warnings
