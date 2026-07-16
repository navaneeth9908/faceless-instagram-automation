"""Durable state for Telegram video approval jobs.

The same SQLite database used for carousel history also stores pending video
previews and the Telegram update offset. Keeping the approved media as a
Telegram ``file_id`` means a Railway restart does not require the rendered MP4
to remain on ephemeral disk.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import config


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(db_path or config.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_video_jobs(db_path: Path | str | None = None) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS video_jobs (
                job_id               TEXT PRIMARY KEY,
                source_url           TEXT NOT NULL,
                status               TEXT NOT NULL,
                title                TEXT DEFAULT '',
                caption              TEXT DEFAULT '',
                hashtags             TEXT DEFAULT '',
                telegram_file_id     TEXT DEFAULT '',
                telegram_message_id  INTEGER,
                selection_json       TEXT DEFAULT '',
                publish_result_json  TEXT DEFAULT '',
                error_message        TEXT DEFAULT '',
                created_at           TEXT NOT NULL,
                updated_at           TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bot_state (
                key        TEXT PRIMARY KEY,
                value      TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def create_video_job(
    db_path: Path | str | None,
    *,
    job_id: str,
    source_url: str,
    status: str = "processing",
) -> None:
    init_video_jobs(db_path)
    now = _now()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO video_jobs (job_id, source_url, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (job_id, source_url, status, now, now),
        )
        conn.commit()


def update_video_job(
    db_path: Path | str | None,
    job_id: str,
    **fields: Any,
) -> None:
    allowed = {
        "source_url",
        "status",
        "title",
        "caption",
        "hashtags",
        "telegram_file_id",
        "telegram_message_id",
        "selection_json",
        "publish_result_json",
        "error_message",
    }
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"Unsupported video job fields: {sorted(unknown)}")
    if not fields:
        return
    fields["updated_at"] = _now()
    assignments = ", ".join(f"{name} = ?" for name in fields)
    values = list(fields.values()) + [job_id]
    with _connect(db_path) as conn:
        cursor = conn.execute(
            f"UPDATE video_jobs SET {assignments} WHERE job_id = ?", values
        )
        if cursor.rowcount != 1:
            raise KeyError(f"Unknown video job: {job_id}")
        conn.commit()


def get_video_job(
    db_path: Path | str | None,
    job_id: str,
) -> dict[str, Any] | None:
    init_video_jobs(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM video_jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
    return dict(row) if row else None


def get_bot_offset(db_path: Path | str | None = None) -> int:
    init_video_jobs(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT value FROM bot_state WHERE key = 'telegram_update_offset'"
        ).fetchone()
    try:
        return int(row["value"]) if row else 0
    except (TypeError, ValueError):
        return 0


def set_bot_offset(db_path: Path | str | None, offset: int) -> None:
    init_video_jobs(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO bot_state (key, value, updated_at)
            VALUES ('telegram_update_offset', ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at
            """,
            (str(int(offset)), _now()),
        )
        conn.commit()
