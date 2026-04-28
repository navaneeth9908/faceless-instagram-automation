"""
Smart Content Hub – Instagram Stories Teaser Poster
Posts the cover slide as an IG Story after each carousel post.
"""

import logging

import requests

import config

log = logging.getLogger(__name__)

BLOTATO_BASE = "https://backend.blotato.com/v2"


def post_story_teaser(cover_image_url: str) -> bool:
    """Post cover slide as an Instagram Story. cover_image_url = imgbb public URL."""
    if not config.BLOTATO_API_KEY or not config.BLOTATO_IG_ACCOUNT_ID:
        log.warning("Story teaser skipped — Blotato credentials missing")
        return False
    if not cover_image_url:
        log.warning("Story teaser skipped — no cover image URL")
        return False
    try:
        resp = requests.post(
            f"{BLOTATO_BASE}/posts",
            headers={
                "Content-Type": "application/json",
                "blotato-api-key": config.BLOTATO_API_KEY,
            },
            json={
                "post": {
                    "accountId": config.BLOTATO_IG_ACCOUNT_ID,
                    "content": {
                        "text": "",
                        "mediaUrls": [cover_image_url],
                        "platform": "instagram",
                    },
                    "target": {"targetType": "instagram_story"},
                }
            },
            timeout=30,
        )
        if not resp.ok:
            log.warning("Story teaser HTTP %d: %s", resp.status_code, resp.text[:200])
            return False
        log.info("Story teaser posted: %s", resp.json().get("postSubmissionId", ""))
        return True
    except Exception as exc:
        log.warning("Story teaser failed (%s)", exc)
        return False
