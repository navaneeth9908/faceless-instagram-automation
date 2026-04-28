"""
Smart Content Hub – Instagram Analytics Feedback
Weekly pull of post engagement from Instagram Graph API.
Updates posts.db with likes/comments and exposes top-performing topics.
"""

import logging
import sqlite3
from datetime import datetime, timedelta

import requests

import config

log = logging.getLogger(__name__)

DB_PATH = config.DB_PATH


def pull_ig_insights():
    """
    Fetch recent IG post metrics via Graph API.
    Matches to posts.db by timestamp (within 2 hours) and updates likes/comments.
    Requires IG_ACCESS_TOKEN and IG_ACCOUNT_ID in .env.
    """
    if not config.IG_ACCESS_TOKEN or not config.IG_ACCOUNT_ID:
        log.info("Analytics pull skipped — IG_ACCESS_TOKEN or IG_ACCOUNT_ID not set")
        return

    try:
        resp = requests.get(
            f"{config.GRAPH_API_BASE}/{config.IG_ACCOUNT_ID}/media",
            params={
                "fields": "id,like_count,comments_count,timestamp,caption",
                "limit": 30,
                "access_token": config.IG_ACCESS_TOKEN,
            },
            timeout=15,
        )
        resp.raise_for_status()
        ig_posts = resp.json().get("data", [])
        log.info("Analytics: fetched %d posts from IG Graph API", len(ig_posts))
    except Exception as exc:
        log.warning("Analytics: IG Graph API failed (%s)", exc)
        return

    updated = 0
    conn = sqlite3.connect(DB_PATH)
    for ig_post in ig_posts:
        ts_str = ig_post.get("timestamp", "")
        likes = ig_post.get("like_count", 0) or 0
        comments = ig_post.get("comments_count", 0) or 0
        if not ts_str:
            continue
        try:
            ig_dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00")).replace(tzinfo=None)
        except Exception:
            continue
        # Match DB post by created_at within ±2 hours of IG timestamp
        window_start = (ig_dt - timedelta(hours=2)).isoformat()
        window_end   = (ig_dt + timedelta(hours=2)).isoformat()
        cursor = conn.execute(
            "UPDATE posts SET likes=?, comments=? "
            "WHERE created_at BETWEEN ? AND ? AND status IN ('posted', 'dry_run')",
            (likes, comments, window_start, window_end),
        )
        updated += cursor.rowcount
    conn.commit()
    conn.close()
    log.info("Analytics: updated %d post records with engagement data", updated)


def get_top_performing_topics(n: int = 5) -> list:
    """
    Return top n topics ranked by avg engagement score (likes + comments*3).
    Only considers posts with actual engagement data (likes > 0 or comments > 0).
    """
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            """
            SELECT topic, AVG(likes + comments * 3) AS score, COUNT(*) AS cnt
            FROM posts
            WHERE status = 'posted' AND (likes > 0 OR comments > 0)
            GROUP BY topic
            HAVING cnt >= 1
            ORDER BY score DESC
            LIMIT ?
            """,
            (n,),
        ).fetchall()
        conn.close()
        return [row[0] for row in rows]
    except Exception as exc:
        log.debug("get_top_performing_topics failed: %s", exc)
        return []
