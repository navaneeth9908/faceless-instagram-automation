"""
Smart Content Hub – Instagram Poster (Meta Graph API)

Official Instagram Content Publishing API flow:
  1. Upload each slide PNG to imgbb.com (free public hosting)
     → imgbb gives us a public URL the Graph API can reach
  2. POST /{ig_account_id}/media  for each image (carousel items)
     → returns container IDs
  3. POST /{ig_account_id}/media  with media_type=CAROUSEL + children IDs
     → returns carousel container ID
  4. POST /{ig_account_id}/media_publish  with creation_id
     → publishes the post, returns media_id
  5. GET /{media_id}?fields=permalink
     → returns the public Instagram post URL

imgbb API: https://api.imgbb.com  (free forever, 32MB per image)
Graph API version: v20.0
"""

import base64
import logging
import time
from pathlib import Path
from typing import List

import requests

import config

log = logging.getLogger(__name__)

GRAPH = config.GRAPH_API_BASE


# ── Image Hosting (imgbb) ──────────────────────────────────────────────────

def _upload_to_imgbb(image_path: Path, expiration_seconds: int = 600) -> str:
    """
    Upload a local image to imgbb and return its public URL.
    Images expire after expiration_seconds (default 10 min — enough for IG upload).
    """
    log.info("Uploading %s to imgbb...", image_path.name)

    with open(image_path, "rb") as f:
        image_b64 = base64.b64encode(f.read()).decode("utf-8")

    resp = requests.post(
        "https://api.imgbb.com/1/upload",
        data={
            "key":        config.IMGBB_API_KEY,
            "image":      image_b64,
            "expiration": expiration_seconds,
        },
        timeout=30,
    )
    resp.raise_for_status()
    result = resp.json()

    if not result.get("success"):
        raise RuntimeError(f"imgbb upload failed: {result}")

    url = result["data"]["url"]
    log.info("  Hosted at: %s", url[:80])
    return url


# ── Graph API Helpers ──────────────────────────────────────────────────────

def _create_carousel_item(image_url: str) -> str:
    """Create a single carousel item media container. Returns container ID."""
    resp = requests.post(
        f"{GRAPH}/{config.IG_ACCOUNT_ID}/media",
        data={
            "image_url":        image_url,
            "is_carousel_item": "true",
            "access_token":     config.IG_ACCESS_TOKEN,
        },
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Graph API error (media item): {data['error']}")
    container_id = data["id"]
    log.info("  Container created: %s", container_id)
    return container_id


def _create_carousel_container(children_ids: List[str], caption: str) -> str:
    """Create the parent carousel container. Returns container ID."""
    resp = requests.post(
        f"{GRAPH}/{config.IG_ACCOUNT_ID}/media",
        data={
            "media_type":   "CAROUSEL",
            "children":     ",".join(children_ids),
            "caption":      caption[:2200],
            "access_token": config.IG_ACCESS_TOKEN,
        },
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Graph API error (carousel): {data['error']}")
    return data["id"]


def _wait_for_status(container_id: str, max_wait: int = 60) -> bool:
    """Poll container status until FINISHED or timeout."""
    for _ in range(max_wait // 5):
        resp = requests.get(
            f"{GRAPH}/{container_id}",
            params={
                "fields":       "status_code,status",
                "access_token": config.IG_ACCESS_TOKEN,
            },
            timeout=15,
        )
        data = resp.json()
        status = data.get("status_code", "")
        log.debug("Container %s status: %s", container_id, status)
        if status == "FINISHED":
            return True
        if status == "ERROR":
            raise RuntimeError(f"Container processing error: {data}")
        time.sleep(5)
    return False  # Timed out — try publishing anyway


def _publish(carousel_container_id: str) -> str:
    """Publish the carousel. Returns the media ID."""
    resp = requests.post(
        f"{GRAPH}/{config.IG_ACCOUNT_ID}/media_publish",
        data={
            "creation_id":  carousel_container_id,
            "access_token": config.IG_ACCESS_TOKEN,
        },
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Graph API error (publish): {data['error']}")
    return data["id"]


def _get_permalink(media_id: str) -> str:
    """Fetch the public post URL."""
    resp = requests.get(
        f"{GRAPH}/{media_id}",
        params={
            "fields":       "permalink,shortcode",
            "access_token": config.IG_ACCESS_TOKEN,
        },
        timeout=15,
    )
    data = resp.json()
    if "permalink" in data:
        return data["permalink"]
    if "shortcode" in data:
        return f"https://www.instagram.com/p/{data['shortcode']}/"
    return f"https://www.instagram.com/"


# ── Public API ─────────────────────────────────────────────────────────────

def post_carousel(image_paths: List[Path], caption: str, hashtags: str) -> str:
    """
    Full posting flow:
      upload → create containers → create carousel → publish → return URL
    """
    full_caption = f"{caption}\n\n{hashtags}"[:2200]
    log.info("Starting Instagram Graph API post (%d slides)...", len(image_paths))

    # Step 1: Upload all images and create carousel item containers
    children_ids = []
    for i, img_path in enumerate(image_paths):
        public_url   = _upload_to_imgbb(img_path)
        container_id = _create_carousel_item(public_url)
        children_ids.append(container_id)
        time.sleep(1)   # Avoid rate limits

    # Step 2: Create carousel container
    log.info("Creating carousel container with %d items...", len(children_ids))
    carousel_id = _create_carousel_container(children_ids, full_caption)

    # Step 3: Wait for processing
    log.info("Waiting for IG to process carousel (up to 60s)...")
    _wait_for_status(carousel_id, max_wait=60)

    # Step 4: Publish
    log.info("Publishing...")
    media_id = _publish(carousel_id)
    log.info("Published! Media ID: %s", media_id)

    # Step 5: Get permalink
    time.sleep(2)
    post_url = _get_permalink(media_id)
    log.info("Post live at: %s", post_url)
    return post_url
