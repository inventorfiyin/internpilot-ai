"""SQLite persistence for discovered jobs, match scores, tailored CVs, and sent emails."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from src.config import DB_PATH


class ApplicationDB:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS applications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    external_id TEXT UNIQUE NOT NULL,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    location TEXT,
                    url TEXT,
                    source TEXT,
                    contact_email TEXT,
                    match_score INTEGER,
                    ats_pass_score INTEGER DEFAULT 0,
                    matched_keywords TEXT DEFAULT '',
                    missing_keywords TEXT DEFAULT '',
                    match_reasoning TEXT,
                    status TEXT NOT NULL,
                    email_subject TEXT,
                    email_body TEXT,
                    cv_pdf_path TEXT,
                    audit_report_json TEXT DEFAULT '',
                    notes TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            # Migrate existing DBs that lack the new ATS columns
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(applications)").fetchall()}
            if "ats_pass_score" not in cols:
                conn.execute("ALTER TABLE applications ADD COLUMN ats_pass_score INTEGER DEFAULT 0")
            if "matched_keywords" not in cols:
                conn.execute("ALTER TABLE applications ADD COLUMN matched_keywords TEXT DEFAULT ''")
            if "missing_keywords" not in cols:
                conn.execute("ALTER TABLE applications ADD COLUMN missing_keywords TEXT DEFAULT ''")
            if "audit_report_json" not in cols:
                conn.execute("ALTER TABLE applications ADD COLUMN audit_report_json TEXT DEFAULT ''")

    def already_processed(self, external_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM applications WHERE external_id = ?", (external_id,)
            ).fetchone()
            return row is not None

    def upsert_application(
        self,
        external_id: str,
        title: str,
        company: str,
        location: str,
        url: str,
        source: str,
        contact_email: str,
        match_score: int,
        match_reasoning: str,
        status: str,
        email_subject: str = "",
        email_body: str = "",
        cv_pdf_path: str = "",
        notes: str = "",
        ats_pass_score: int = 0,
        matched_keywords: str = "",
        missing_keywords: str = "",
        audit_report_json: str = "",
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO applications (
                    external_id, title, company, location, url, source,
                    contact_email, match_score, ats_pass_score, matched_keywords, missing_keywords,
                    match_reasoning, status, email_subject, email_body, cv_pdf_path, audit_report_json, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(external_id) DO UPDATE SET
                    contact_email = excluded.contact_email,
                    match_score = excluded.match_score,
                    ats_pass_score = excluded.ats_pass_score,
                    matched_keywords = excluded.matched_keywords,
                    missing_keywords = excluded.missing_keywords,
                    match_reasoning = excluded.match_reasoning,
                    status = excluded.status,
                    email_subject = excluded.email_subject,
                    email_body = excluded.email_body,
                    cv_pdf_path = excluded.cv_pdf_path,
                    audit_report_json = excluded.audit_report_json,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at
                """,
                (
                    external_id, title, company, location, url, source,
                    contact_email, match_score, ats_pass_score, matched_keywords, missing_keywords,
                    match_reasoning, status, email_subject, email_body, cv_pdf_path, audit_report_json, notes, now, now,
                ),
            )

    def mark_sent(self, external_id: str, to_email: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE applications SET status = 'sent', contact_email = ?, notes = ?, updated_at = ? WHERE external_id = ?",
                (to_email, f"Sent to {to_email}", now, external_id),
            )

    def list_applications(self, limit: int = 200) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM applications ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def get_stats(self) -> dict[str, int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) as cnt FROM applications GROUP BY status"
            ).fetchall()
            stats = {r["status"]: r["cnt"] for r in rows}
            stats["total"] = sum(stats.values())
            return stats
