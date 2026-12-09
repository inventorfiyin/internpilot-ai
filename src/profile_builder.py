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
