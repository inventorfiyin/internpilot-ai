"""Configuration and path management for the Internship Apply Bot."""

from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
TAILORED_CVS_DIR = DATA_DIR / "tailored_cvs"
PROFILE_PATH = DATA_DIR / "profile.json"
PROFILE_TEMPLATE_PATH = DATA_DIR / "profile.template.json"
COMPANY_URLS_PATH = DATA_DIR / "company_urls.txt"
STARTUP_URLS_PATH = DATA_DIR / "startup_urls.txt"
EXTRA_DIRECTORY_PATH = DATA_DIR / "directory_extra.txt"
ATS_COMPANIES_PATH = DATA_DIR / "ats_companies.json"
DB_PATH = DATA_DIR / "applications.db"

load_dotenv(BASE_DIR / ".env")


@dataclass
class Settings:
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    smtp_host: str = field(default_factory=lambda: os.getenv("SMTP_HOST", "smtp.gmail.com"))
    smtp_port: int = field(default_factory=lambda: int(os.getenv("SMTP_PORT", "587")))
    smtp_user: str = field(default_factory=lambda: os.getenv("SMTP_USER", ""))
    smtp_password: str = field(default_factory=lambda: os.getenv("SMTP_PASSWORD", ""))
    sender_name: str = field(default_factory=lambda: os.getenv("SENDER_NAME", ""))
    rapidapi_jsearch_key: str = field(default_factory=lambda: os.getenv("RAPIDAPI_JSEARCH_KEY", ""))
    adzuna_app_id: str = field(default_factory=lambda: os.getenv("ADZUNA_APP_ID", ""))
    adzuna_app_key: str = field(default_factory=lambda: os.getenv("ADZUNA_APP_KEY", ""))
    admin_username: str = field(default_factory=lambda: os.getenv("ADMIN_USERNAME", ""))
    admin_password: str = field(default_factory=lambda: os.getenv("ADMIN_PASSWORD", ""))
    admin_route_key: str = field(default_factory=lambda: os.getenv("ADMIN_ROUTE_KEY", ""))
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", ""))


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    TAILORED_CVS_DIR.mkdir(parents=True, exist_ok=True)


def get_session_paths(session_id: str) -> tuple[Path, Path]:
    """Return isolated (db_path, tailored_cvs_dir) for a specific user session."""
    safe_id = "".join(c for c in session_id if c.isalnum() or c in ("-", "_"))[:32] or "default"
    session_dir = DATA_DIR / "sessions" / safe_id
    cvs_dir = session_dir / "tailored_cvs"
    cvs_dir.mkdir(parents=True, exist_ok=True)
    return session_dir / "applications.db", cvs_dir


def cleanup_old_sessions(max_age_hours: int = 24) -> int:
    """Delete abandoned session directories older than max_age_hours."""
    sessions_root = DATA_DIR / "sessions"
    if not sessions_root.exists():
        return 0
    cutoff = time.time() - max_age_hours * 3600
    removed = 0
    for child in sessions_root.iterdir():
        if child.is_dir():
            try:
                if child.stat().st_mtime < cutoff:
                    shutil.rmtree(child, ignore_errors=True)
                    removed += 1
            except Exception:
                continue
    return removed


def load_profile(path: Path = PROFILE_PATH) -> dict:
    ensure_dirs()
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if PROFILE_TEMPLATE_PATH.exists():
        return json.loads(PROFILE_TEMPLATE_PATH.read_text(encoding="utf-8"))
    return {}


def save_profile(profile: dict, path: Path = PROFILE_PATH) -> None:
    ensure_dirs()
    path.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")


def _read_urls_from_file(path: Path, region: str = "All") -> list[str]:
    if not path.exists():
        return []
    urls: list[str] = []
    current_region = "other"
    region_norm = region.strip().lower()

    region_tags = (
        ("UNITED KINGDOM", "uk"),
        ("TAIWAN", "taiwan"),
        ("NIGERIA", "nigeria"),
        ("GERMANY", "germany"),
        ("NETHERLANDS", "netherlands"),
        ("SWITZERLAND", "switzerland"),
        ("CANADA", "canada"),
        ("SINGAPORE", "singapore"),
        ("JAPAN", "japan"),
        ("AUSTRALIA", "australia"),
        ("USA", "usa"),
        ("EUROPE", "europe_global"),
    )

    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            upper = stripped.upper()
            for tag, val in region_tags:
                if tag in upper:
                    current_region = val
                    break
            continue

        if region_norm == "all":
            if current_region != "usa":
                urls.append(stripped)
        elif region_norm == current_region:
            urls.append(stripped)
        elif region_norm == "europe_global" and current_region in ("germany", "netherlands", "switzerland", "europe_global"):
            urls.append(stripped)
    return urls


def load_company_urls(
    path: Path = COMPANY_URLS_PATH,
    region: str = "All",
    include_startups: bool = True,
) -> list[str]:
    urls = _read_urls_from_file(path, region=region)
    if include_startups:
        urls.extend(_read_urls_from_file(STARTUP_URLS_PATH, region=region))
        urls.extend(_read_urls_from_file(EXTRA_DIRECTORY_PATH, region=region))
    return list(dict.fromkeys(urls))


def save_company_urls(urls: list[str], path: Path = COMPANY_URLS_PATH) -> None:
    ensure_dirs()
    header = "# Add custom company career or contact page URLs (one per line).\n"
    path.write_text(header + "\n".join(urls) + "\n", encoding="utf-8")
