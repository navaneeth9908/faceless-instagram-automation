"""
Post existing slides from an output folder without regenerating content.
Usage:
  python post_existing.py                  # posts most recent output folder
  python post_existing.py output/20260428_115831
"""
import sys
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import logging
import re
import sqlite3
from pathlib import Path

import config
import modules.logger as db
from modules.blotato_poster import post_all_platforms

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(config.BASE_DIR / "data" / "run.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)


def _latest_folder() -> Path:
    folders = sorted(
        [d for d in config.OUTPUT_DIR.iterdir() if d.is_dir()],
        key=lambda d: d.name,
    )
    return folders[-1] if folders else None


def _get_caption(folder: Path) -> tuple:
    """Find caption from DB: best match is the dry_run post closest to folder timestamp."""
    from datetime import datetime, timezone, timedelta

    # folder name is local time; DB is UTC. EDT = UTC-4
    try:
        folder_local = datetime.strptime(folder.name, "%Y%m%d_%H%M%S")
    except ValueError:
        folder_local = None

    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, caption, created_at, status, topic FROM posts ORDER BY created_at DESC"
    ).fetchall()
    conn.close()

    if not rows:
        return None, None, None

    if folder_local:
        best, best_diff = None, float("inf")
        for row in rows:
            db_utc = datetime.fromisoformat(row["created_at"])
            # Convert UTC to EDT (UTC-4) for comparison with folder local time
            db_local = db_utc - timedelta(hours=4)
            diff = abs((folder_local - db_local).total_seconds())
            if diff < best_diff:
                best_diff = diff
                best = row
        if best and best_diff < 7200:  # within 2 hours
            caption = best["caption"] or ""
            tags = " ".join(re.findall(r"#\w+", caption))
            return caption, tags, best["id"]

    # fallback: most recent dry_run or just most recent
    for row in rows:
        if row["status"] == "dry_run":
            caption = row["caption"] or ""
            tags = " ".join(re.findall(r"#\w+", caption))
            return caption, tags, row["id"]

    caption = rows[0]["caption"] or ""
    tags = " ".join(re.findall(r"#\w+", caption))
    return caption, tags, rows[0]["id"]


def main():
    db.init_db()

    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else _latest_folder()
    if not folder or not folder.exists():
        log.error("No output folder found — pass a path or ensure output/ has folders")
        sys.exit(1)

    image_paths = sorted(folder.glob("slide_*.jpg"))
    if not image_paths:
        log.error("No slide_*.jpg files in %s", folder)
        sys.exit(1)

    log.info("Folder  : %s (%d slides)", folder.name, len(image_paths))

    caption, hashtags, post_id = _get_caption(folder)
    if not caption:
        log.warning("No caption in DB — using generic")
        caption = "Follow @smart.contenthub for daily stories worth sharing."
        hashtags = "#ai #technology #trending"

    log.info("Caption : %s...", caption[:120])
    log.info("Hashtags: %s", hashtags[:80])

    try:
        results = post_all_platforms(image_paths, caption, hashtags)
        platforms = ", ".join(results.keys())
        log.info("Posted to: %s", platforms)

        if post_id:
            db.update_post_status(post_id, "posted", post_url=str(results))
    except Exception as exc:
        log.error("Posting failed: %s", exc, exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
