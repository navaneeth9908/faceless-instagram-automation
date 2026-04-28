"""
Smart Content Hub – SQLite Logger
Tracks every post and stores used headlines for deduplication.
"""

import sqlite3
import logging
from datetime import datetime
from pathlib import Path

import config

log = logging.getLogger(__name__)


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create tables on first run."""
    with _get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS posts (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at  TEXT    NOT NULL,
                topic       TEXT    NOT NULL,
                headline    TEXT    NOT NULL,
                news_url    TEXT,
                caption     TEXT,
                post_url    TEXT,
                status      TEXT    NOT NULL DEFAULT 'pending',
                error_msg   TEXT,
                likes       INTEGER DEFAULT 0,
                comments    INTEGER DEFAULT 0
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS used_headlines (
                headline_hash TEXT PRIMARY KEY,
                added_at      TEXT NOT NULL
            )
        """)
        # Migration: add columns that may not exist in older DB versions
        for col, defn in [
            ("likes",    "INTEGER DEFAULT 0"),
            ("comments", "INTEGER DEFAULT 0"),
        ]:
            try:
                conn.execute(f"ALTER TABLE posts ADD COLUMN {col} {defn}")
            except Exception:
                pass  # column already exists
        conn.commit()
    log.debug("Database initialised at %s", config.DB_PATH)


def is_headline_used(headline: str) -> bool:
    """Return True if we've already posted this headline."""
    h = _hash(headline)
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT 1 FROM used_headlines WHERE headline_hash = ?", (h,)
        ).fetchone()
    return row is not None


def mark_headline_used(headline: str):
    h = _hash(headline)
    with _get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO used_headlines (headline_hash, added_at) VALUES (?, ?)",
            (h, _now()),
        )
        conn.commit()


def log_post(topic: str, headline: str, news_url: str, caption: str) -> int:
    """Insert a pending post record and return its ID."""
    with _get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO posts (created_at, topic, headline, news_url, caption, status)
               VALUES (?, ?, ?, ?, ?, 'pending')""",
            (_now(), topic, headline, news_url, caption),
        )
        conn.commit()
        return cur.lastrowid


def update_post_status(post_id: int, status: str, post_url: str = "", error_msg: str = ""):
    with _get_conn() as conn:
        conn.execute(
            "UPDATE posts SET status=?, post_url=?, error_msg=? WHERE id=?",
            (status, post_url, error_msg, post_id),
        )
        conn.commit()
    log.info("Post #%d → %s", post_id, status)


def get_recent_posts(limit: int = 10) -> list:
    with _get_conn() as conn:
        return conn.execute(
            "SELECT * FROM posts ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()


# ── Helpers ───────────────────────────────────────────────────────────────

def _hash(text: str) -> str:
    import hashlib
    return hashlib.md5(text.lower().strip().encode()).hexdigest()


def _now() -> str:
    return datetime.utcnow().isoformat()
