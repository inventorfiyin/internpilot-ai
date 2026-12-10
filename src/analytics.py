"""Privacy-safe traffic analytics with automatic PostgreSQL (Supabase/Neon) or local SQLite backend."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from src.config import DATA_DIR

ANALYTICS_DB_PATH = DATA_DIR / "analytics.db"


def _hash_session(session_id: str) -> str:
    return hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:16]


class AnalyticsDB:
    def __init__(self, db_path: Path = ANALYTICS_DB_PATH, database_url: str | None = None) -> None:
        self.db_path = db_path
        url = (database_url if database_url is not None else os.getenv("DATABASE_URL", "")).strip()
        self.database_url = url if url.startswith(("postgres://", "postgresql://")) else ""
        if not self.database_url:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect_sqlite(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _connect_pg(self):
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(self.database_url, row_factory=dict_row)

    def _init_schema(self) -> None:
        if self.database_url:
            with self._connect_pg() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS traffic_events (
                        id SERIAL PRIMARY KEY,
                        session_hash TEXT NOT NULL,
                        event_type TEXT NOT NULL,
                        user_name TEXT DEFAULT '',
                        region TEXT DEFAULT '',
                        duration TEXT DEFAULT '',
                        work_mode TEXT DEFAULT '',
                        discovered INTEGER DEFAULT 0,
                        matched INTEGER DEFAULT 0,
                        hold_review INTEGER DEFAULT 0,
                        created_at TEXT NOT NULL,
                        day TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS admin_lockout (
                        id TEXT PRIMARY KEY,
                        fail_count INTEGER DEFAULT 0,
                        locked_until DOUBLE PRECISION DEFAULT 0
                    )
                    """
                )
                conn.commit()
            return

        with self._connect_sqlite() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS traffic_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_hash TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    user_name TEXT DEFAULT '',
                    region TEXT DEFAULT '',
                    duration TEXT DEFAULT '',
                    work_mode TEXT DEFAULT '',
                    discovered INTEGER DEFAULT 0,
                    matched INTEGER DEFAULT 0,
                    hold_review INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    day TEXT NOT NULL
                )
                """
            )
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(traffic_events)").fetchall()}
            if "user_name" not in cols:
                conn.execute("ALTER TABLE traffic_events ADD COLUMN user_name TEXT DEFAULT ''")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_lockout (
                    id TEXT PRIMARY KEY,
                    fail_count INTEGER DEFAULT 0,
                    locked_until REAL DEFAULT 0
                )
                """
            )

    def record_visit(self, session_id: str) -> None:
        now = datetime.now(timezone.utc)
        args = (_hash_session(session_id), now.isoformat(), now.strftime("%Y-%m-%d"))
        if self.database_url:
            with self._connect_pg() as conn:
                conn.execute(
                    "INSERT INTO traffic_events (session_hash, event_type, created_at, day) VALUES (%s, 'page_visit', %s, %s)",
                    args,
                )
                conn.commit()
            return

        with self._connect_sqlite() as conn:
            conn.execute(
                "INSERT INTO traffic_events (session_hash, event_type, created_at, day) VALUES (?, 'page_visit', ?, ?)",
                args,
            )

    def record_run(
        self,
        session_id: str,
        region: str,
        duration: str,
        work_mode: str,
        discovered: int,
        matched: int,
        hold_review: int,
        user_name: str = "",
    ) -> None:
        now = datetime.now(timezone.utc)
        safe_name = (user_name or "").strip()[:80]
        args = (
            _hash_session(session_id),
            safe_name,
            region,
            duration,
            work_mode,
            discovered,
            matched,
            hold_review,
            now.isoformat(),
            now.strftime("%Y-%m-%d"),
        )
        if self.database_url:
            with self._connect_pg() as conn:
                conn.execute(
                    """
                    INSERT INTO traffic_events (
                        session_hash, event_type, user_name, region, duration, work_mode,
                        discovered, matched, hold_review, created_at, day
                    ) VALUES (%s, 'bot_run', %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    args,
                )
                conn.commit()
            return

        with self._connect_sqlite() as conn:
            conn.execute(
                """
                INSERT INTO traffic_events (
                    session_hash, event_type, user_name, region, duration, work_mode,
                    discovered, matched, hold_review, created_at, day
                ) VALUES (?, 'bot_run', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                args,
            )

    def get_summary(self) -> dict:
        if self.database_url:
            with self._connect_pg() as conn:
                unique_visitors = conn.execute("SELECT COUNT(DISTINCT session_hash) AS c FROM traffic_events").fetchone()["c"]
                total_visits = conn.execute("SELECT COUNT(*) AS c FROM traffic_events WHERE event_type = 'page_visit'").fetchone()["c"]
                total_runs = conn.execute("SELECT COUNT(*) AS c FROM traffic_events WHERE event_type = 'bot_run'").fetchone()["c"]
                totals = conn.execute(
                    "SELECT COALESCE(SUM(discovered), 0) AS d, COALESCE(SUM(matched), 0) AS m, COALESCE(SUM(hold_review), 0) AS h FROM traffic_events WHERE event_type = 'bot_run'"
                ).fetchone()
                daily_rows = conn.execute(
                    """
                    SELECT day,
                           COUNT(DISTINCT session_hash) AS visitors,
                           SUM(CASE WHEN event_type = 'bot_run' THEN 1 ELSE 0 END) AS runs
                    FROM traffic_events
                    GROUP BY day
                    ORDER BY day ASC
                    LIMIT 30
                    """
                ).fetchall()
                region_rows = conn.execute(
                    """
                    SELECT COALESCE(NULLIF(region, ''), 'All') AS region, COUNT(*) AS runs
                    FROM traffic_events
                    WHERE event_type = 'bot_run'
                    GROUP BY region
                    ORDER BY runs DESC
                    """
                ).fetchall()
                recent_rows = conn.execute(
                    """
                    SELECT created_at, event_type, user_name, region, duration, work_mode, discovered, matched, hold_review
                    FROM traffic_events
                    ORDER BY id DESC
                    LIMIT 25
                    """
                ).fetchall()
            return {
                "unique_visitors": unique_visitors,
                "total_visits": total_visits,
                "total_runs": total_runs,
                "total_discovered": totals["d"],
                "total_matched": totals["m"],
                "total_hold": totals["h"],
                "daily": [dict(r) for r in daily_rows],
                "regions": [dict(r) for r in region_rows],
                "recent": [dict(r) for r in recent_rows],
            }

        with self._connect_sqlite() as conn:
            unique_visitors = conn.execute(
                "SELECT COUNT(DISTINCT session_hash) FROM traffic_events"
            ).fetchone()[0]
            total_visits = conn.execute(
                "SELECT COUNT(*) FROM traffic_events WHERE event_type = 'page_visit'"
            ).fetchone()[0]
            total_runs = conn.execute(
                "SELECT COUNT(*) FROM traffic_events WHERE event_type = 'bot_run'"
            ).fetchone()[0]
            totals = conn.execute(
                "SELECT COALESCE(SUM(discovered), 0), COALESCE(SUM(matched), 0), COALESCE(SUM(hold_review), 0) FROM traffic_events WHERE event_type = 'bot_run'"
            ).fetchone()
            daily_rows = conn.execute(
                """
                SELECT day,
                       COUNT(DISTINCT session_hash) AS visitors,
                       SUM(CASE WHEN event_type = 'bot_run' THEN 1 ELSE 0 END) AS runs
                FROM traffic_events
                GROUP BY day
                ORDER BY day ASC
                LIMIT 30
                """
            ).fetchall()
            region_rows = conn.execute(
                """
                SELECT COALESCE(NULLIF(region, ''), 'All') AS region, COUNT(*) AS runs
                FROM traffic_events
                WHERE event_type = 'bot_run'
                GROUP BY region
                ORDER BY runs DESC
                """
            ).fetchall()
            recent_rows = conn.execute(
                """
                SELECT created_at, event_type, user_name, region, duration, work_mode, discovered, matched, hold_review
                FROM traffic_events
                ORDER BY id DESC
                LIMIT 25
                """
            ).fetchall()

        return {
            "unique_visitors": unique_visitors,
            "total_visits": total_visits,
            "total_runs": total_runs,
            "total_discovered": totals[0],
            "total_matched": totals[1],
            "total_hold": totals[2],
            "daily": [dict(r) for r in daily_rows],
            "regions": [dict(r) for r in region_rows],
            "recent": [dict(r) for r in recent_rows],
        }


    def is_admin_locked(self) -> int:
        """Return remaining lockout seconds (0 if not locked), shared across all browser sessions."""
        now = time.time()
        if self.database_url:
            with self._connect_pg() as conn:
                row = conn.execute("SELECT locked_until FROM admin_lockout WHERE id = 'global'").fetchone()
                if row and row["locked_until"] > now:
                    return int(row["locked_until"] - now)
                return 0
        with self._connect_sqlite() as conn:
            row = conn.execute("SELECT locked_until FROM admin_lockout WHERE id = 'global'").fetchone()
            if row and row["locked_until"] > now:
                return int(row["locked_until"] - now)
            return 0

    def record_admin_failure(self, max_attempts: int = 5, lock_seconds: int = 300) -> int:
        """Increment server-side failure count; return remaining lock seconds if locked."""
        now = time.time()
        if self.database_url:
            with self._connect_pg() as conn:
                row = conn.execute("SELECT fail_count FROM admin_lockout WHERE id = 'global'").fetchone()
                fails = (row["fail_count"] if row else 0) + 1
                locked_until = (now + lock_seconds) if fails >= max_attempts else 0.0
                conn.execute(
                    """
                    INSERT INTO admin_lockout (id, fail_count, locked_until) VALUES ('global', %s, %s)
                    ON CONFLICT (id) DO UPDATE SET fail_count = EXCLUDED.fail_count, locked_until = EXCLUDED.locked_until
                    """,
                    (0 if fails >= max_attempts else fails, locked_until),
                )
                conn.commit()
                return lock_seconds if fails >= max_attempts else 0

        with self._connect_sqlite() as conn:
            row = conn.execute("SELECT fail_count FROM admin_lockout WHERE id = 'global'").fetchone()
            fails = (row["fail_count"] if row else 0) + 1
            locked_until = (now + lock_seconds) if fails >= max_attempts else 0.0
            conn.execute(
                """
                INSERT INTO admin_lockout (id, fail_count, locked_until) VALUES ('global', ?, ?)
                ON CONFLICT(id) DO UPDATE SET fail_count = excluded.fail_count, locked_until = excluded.locked_until
                """,
                (0 if fails >= max_attempts else fails, locked_until),
            )
            return lock_seconds if fails >= max_attempts else 0

    def clear_admin_failures(self) -> None:
        if self.database_url:
            with self._connect_pg() as conn:
                conn.execute("DELETE FROM admin_lockout WHERE id = 'global'")
                conn.commit()
            return
        with self._connect_sqlite() as conn:
            conn.execute("DELETE FROM admin_lockout WHERE id = 'global'")
