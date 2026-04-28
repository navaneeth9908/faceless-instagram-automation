"""
Smart Content Hub – Blotato Multi-Platform Poster
Posts carousels to Instagram, TikTok, and Facebook simultaneously.

API: POST https://backend.blotato.com/v2/posts
Docs: https://help.blotato.com/api/publish-post

To find your accountIds:
  GET https://backend.blotato.com/v2/users/me/accounts
  Headers: blotato-api-key: YOUR_KEY
"""

import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Optional

import requests

import config
from modules.instagram_poster import _upload_to_imgbb

log = logging.getLogger(__name__)

BLOTATO_BASE = "https://backend.blotato.com/v2"


def _headers() -> dict:
    return {
        "Content-Type": "application/json",
        "blotato-api-key": config.BLOTATO_API_KEY,
    }


def _upload_all(image_paths: List[Path]) -> List[str]:
    """Upload all slides to imgbb in parallel, preserving order."""
    results = {}
    def upload_one(idx_path):
        idx, path = idx_path
        return idx, _upload_to_imgbb(path, expiration_seconds=0)  # 0 = permanent; prevents URL expiry before Blotato processes

    with ThreadPoolExecutor(max_workers=len(image_paths)) as ex:
        futures = {ex.submit(upload_one, (i, p)): i for i, p in enumerate(image_paths)}
        for f in as_completed(futures):
            idx, url = f.result()
            results[idx] = url

    return [results[i] for i in range(len(image_paths))]


def _post(account_id: str, platform: str, media_urls: List[str],
          caption: str, extra_target: Optional[dict] = None) -> Optional[str]:
    """Submit one platform post. Returns postSubmissionId or None on failure."""
    target = {"targetType": platform}
    if extra_target:
        target.update(extra_target)

    body = {
        "post": {
            "accountId": account_id,
            "content": {
                "text": caption,
                "mediaUrls": media_urls,
                "platform": platform,
            },
            "target": target,
        }
    }

    resp = requests.post(
        f"{BLOTATO_BASE}/posts",
        json=body,
        headers=_headers(),
        timeout=30,
    )
    if not resp.ok:
        log.error("Blotato %s error %s: %s", platform.upper(), resp.status_code, resp.text)
    resp.raise_for_status()
    sid = resp.json().get("postSubmissionId")
    log.info("  Blotato %s → submission %s", platform.upper(), sid)
    return sid


def post_all_platforms(image_paths: List[Path], caption: str, hashtags: str) -> dict:
    """
    Upload slides and post to all configured platforms.
    Returns {platform: postSubmissionId} for each successful post.
    Skips any platform whose account ID env var is not set.
    """
    if not config.BLOTATO_API_KEY:
        raise RuntimeError("BLOTATO_API_KEY not set")

    # Instagram via Blotato: max 5 hashtags across entire post text
    all_tags   = re.findall(r'#\w+', caption + " " + hashtags)
    top5_tags  = " ".join(list(dict.fromkeys(all_tags))[:5])     # dedup, preserve order
    clean_cap  = re.sub(r'#\w+', '', caption).strip()
    ig_caption = f"{clean_cap}\n\n{top5_tags}"[:2200]
    full_caption = f"{caption}\n\n{hashtags}"[:2200]
    results: dict = {}

    log.info("Uploading %d slides to imgbb for Blotato...", len(image_paths))
    media_urls = _upload_all(image_paths)
    log.info("All slides uploaded — posting to platforms...")

    # ── Instagram ─────────────────────────────────────────────────────────
    if config.BLOTATO_IG_ACCOUNT_ID:
        try:
            sid = _post(
                config.BLOTATO_IG_ACCOUNT_ID,
                "instagram",
                media_urls,
                ig_caption,
            )
            results["instagram"] = sid
            # Auto-post cover slide as Story teaser
            if media_urls:
                try:
                    from modules.stories_poster import post_story_teaser
                    post_story_teaser(media_urls[0])
                except Exception as story_exc:
                    log.warning("Story teaser skipped: %s", story_exc)
        except Exception as exc:
            log.error("Instagram (Blotato) failed: %s", exc)
    else:
        log.warning("BLOTATO_IG_ACCOUNT_ID not set — skipping Instagram")

    # ── TikTok ────────────────────────────────────────────────────────────
    if config.BLOTATO_TT_ACCOUNT_ID:
        try:
            sid = _post(
                config.BLOTATO_TT_ACCOUNT_ID,
                "tiktok",
                media_urls,
                full_caption,
                extra_target={
                    "privacyLevel":     "PUBLIC_TO_EVERYONE",
                    "disabledComments": False,
                    "disabledDuet":     False,
                    "disabledStitch":   False,
                    "isBrandedContent": False,
                    "isYourBrand":      False,
                    "isAiGenerated":    True,
                },
            )
            results["tiktok"] = sid
        except Exception as exc:
            log.error("TikTok (Blotato) failed: %s", exc)
    else:
        log.warning("BLOTATO_TT_ACCOUNT_ID not set — skipping TikTok")

    # ── Facebook ──────────────────────────────────────────────────────────
    if config.BLOTATO_FB_ACCOUNT_ID and config.BLOTATO_FB_PAGE_ID:
        try:
            sid = _post(
                config.BLOTATO_FB_ACCOUNT_ID,
                "facebook",
                media_urls,
                full_caption,
                extra_target={"pageId": config.BLOTATO_FB_PAGE_ID},
            )
            results["facebook"] = sid
        except Exception as exc:
            log.error("Facebook (Blotato) failed: %s", exc)
    else:
        log.warning("BLOTATO_FB_ACCOUNT_ID / BLOTATO_FB_PAGE_ID not set — skipping Facebook")

    if not results:
        raise RuntimeError("All platform posts failed — check Blotato account IDs and API key")

    return results


def get_account_ids() -> list:
    """Helper: print all connected Blotato account IDs. Run once to find your IDs."""
    resp = requests.get(
        f"{BLOTATO_BASE}/users/me/accounts",
        headers=_headers(),
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()
