"""Fetch and summarize GitHub repositories and portfolio website content."""

from __future__ import annotations

import io
import re
import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

USER_AGENT = "InternshipApplyBot/1.0 (+https://github.com)"


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """Extract readable text from an uploaded PDF CV."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n\n".join(p.strip() for p in pages if p.strip()).strip()


def fetch_github_summary(username: str, max_repos: int = 12, timeout: int = 15) -> str:
    """Fetch public non-fork repositories for a GitHub username and format a summary."""
    username = username.strip().lstrip("@")
    if not username:
        return ""

    url = f"https://api.github.com/users/{username}/repos"
    params = {"sort": "updated", "per_page": 30, "type": "owner"}
    headers = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}

    resp = requests.get(url, params=params, headers=headers, timeout=timeout)
    if resp.status_code == 403:
        # Fallback to public HTML page if GitHub REST API rate-limits shared cloud IPs
        html_resp = requests.get(f"https://github.com/{username}?tab=repositories", headers={"User-Agent": USER_AGENT}, timeout=timeout)
        html_resp.raise_for_status()
        soup = BeautifulSoup(html_resp.text, "html.parser")
        lines = [f"GitHub Profile: https://github.com/{username}", "Top Repositories:"]
        for li in soup.select("li[itemprop='owns']")[:max_repos]:
            a = li.select_one("a[itemprop='name codeRepository']")
            name = a.get_text(strip=True) if a else ""
            desc_el = li.select_one("p[itemprop='description']")
            desc = desc_el.get_text(strip=True) if desc_el else "No description"
            lang_el = li.select_one("span[itemprop='programmingLanguage']")
            lang = lang_el.get_text(strip=True) if lang_el else "N/A"
            if name:
                lines.append(f"- {name} ({lang}): {desc} [https://github.com/{username}/{name}]")
        return "\n".join(lines) if len(lines) > 2 else f"GitHub Profile: https://github.com/{username}"
    resp.raise_for_status()
    repos = resp.json()

    own_repos = [r for r in repos if not r.get("fork")][:max_repos]
    if not own_repos:
        return f"GitHub user @{username} has no public non-fork repositories."

    lines = [f"GitHub Profile: https://github.com/{username}", "Top Repositories:"]
    for repo in own_repos:
        name = repo.get("name", "")
        desc = (repo.get("description") or "").strip()
        lang = repo.get("language") or "N/A"
        stars = repo.get("stargazers_count", 0)
        topics = ", ".join(repo.get("topics") or [])
        html_url = repo.get("html_url", "")
        homepage = (repo.get("homepage") or "").strip()

        parts = [f"- {name} ({lang}, {stars} stars): {desc or 'No description'} [{html_url}]"]
        if topics:
            parts.append(f"  Topics: {topics}")
        if homepage:
            parts.append(f"  Live: {homepage}")
        lines.append("\n".join(parts))

    return "\n".join(lines)


def fetch_portfolio_summary(portfolio_url: str, max_chars: int = 4000, timeout: int = 15) -> str:
    """Fetch and clean readable text from the user's portfolio website."""
    url = portfolio_url.strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    from urllib.parse import urlparse
    host = (urlparse(url).hostname or "").lower()
    if not host or host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.startswith(("10.", "192.168.", "169.254.")):
        raise ValueError("Invalid portfolio URL.")

    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()

    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    text = re.sub(r"\s+", " ", soup.get_text(separator=" ")).strip()
    if len(text) > max_chars:
        text = text[:max_chars] + "..."

    header = f"Portfolio URL: {url}"
    if title:
        header += f"\nTitle: {title}"
    return f"{header}\nContent:\n{text}"


def build_candidate_context(profile: dict) -> str:
    """Combine master CV, GitHub summary, and portfolio summary into one AI-ready context."""
    sections = [
        f"Candidate Name: {profile.get('full_name', '')}",
        f"Email: {profile.get('email', '')}",
        f"Location: {profile.get('location', '')}",
        f"LinkedIn: {profile.get('linkedin_url', '')}",
        f"Portfolio: {profile.get('portfolio_url', '')}",
        f"Target Roles: {', '.join(profile.get('target_roles', []))}",
        "",
        "=== MASTER CV ===",
        profile.get("master_cv_text", "").strip(),
    ]

    if profile.get("github_summary"):
        sections.extend(["", "=== GITHUB PROJECTS ===", profile["github_summary"].strip()])

    if profile.get("portfolio_summary"):
        sections.extend(["", "=== PORTFOLIO WEBSITE ===", profile["portfolio_summary"].strip()])

    return "\n".join(sections).strip()


DOMAIN_KEYWORD_BANK = {
    "embedded": ["embedded", "stm32", "esp32", "arduino", "kicad", "pcb", "can-fd", "can bus", "firmware", "iot", "microcontroller", "automotive"],
    "chemical": ["chemical", "process engineering", "refinery", "polymer", "thermodynamics", "aspen", "hysys", "petrochemical", "reaction", "distillation", "hse"],
    "mechanical": ["mechanical", "solidworks", "autocad", "ansys", "cad", "manufacturing", "thermodynamics", "robotics", "hvac", "mechatronics"],
    "civil": ["civil", "structural", "construction", "geotechnical", "surveying", "revit", "concrete", "infrastructure", "etabs"],
    "electrical": ["electrical", "power systems", "substation", "transformer", "solar", "renewable", "grid", "switchgear", "matlab", "simulink"],
    "software": ["python", "javascript", "typescript", "react", "node", "django", "fastapi", "sql", "docker", "aws", "git", "software"],
    "english": ["english", "literature", "writing", "editing", "journalism", "editorial", "communications", "copywriting", "publishing", "proofreading", "media"],
    "political_science": ["political science", "policy", "governance", "international relations", "diplomacy", "public affairs", "research", "advocacy", "ngo", "legislative", "public administration"],
    "industrial_math": ["industrial mathematics", "mathematics", "statistics", "actuarial", "operations research", "modeling", "stochastic", "econometrics", "quantitative", "spss", "r programming"],
    "business": ["finance", "accounting", "audit", "marketing", "consulting", "excel", "financial modeling", "operations", "hr", "human resources"],
}


def extract_cv_keywords_and_domain(cv_text: str) -> tuple[str, list[str]]:
    """Detect the candidate's primary field and extract matching search keywords directly from their CV."""
    lower = (cv_text or "").lower()
    if not lower.strip():
        return "general", ["intern"]

    best_domain = "general"
    best_hits: list[str] = []
    all_hits: list[str] = []

    for domain, terms in DOMAIN_KEYWORD_BANK.items():
        hits = [t for t in terms if t in lower]
        all_hits.extend(hits)
        if len(hits) > len(best_hits):
            best_hits = hits
            best_domain = domain

    unique_hits = list(dict.fromkeys(best_hits + all_hits))[:10]
    if not unique_hits:
        unique_hits = ["intern"]
    if "intern" not in unique_hits:
        unique_hits.append("intern")
    return best_domain, unique_hits
