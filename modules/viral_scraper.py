"""
Viral Intelligence Scraper
Apify Instagram scraper for competitor accounts.
Runs every 3 days; caches results to data/viral_intel.json.
"""

import json
import logging
import re
import time
from datetime import datetime, timedelta

import requests

import config

log = logging.getLogger(__name__)

INTEL_FILE   = config.BASE_DIR / "data" / "viral_intel.json"
IMAGES_DIR   = config.BASE_DIR / "data" / "competitor_images"
APIFY_ACTOR  = "apify~instagram-scraper"
APIFY_BASE   = "https://api.apify.com/v2"
POSTS_PER_ACCOUNT = 20
CACHE_HOURS  = 72   # refresh every 3 days

TIKTOK_ACTOR    = "clockworks~free-tiktok-scraper"
TIKTOK_ACCOUNTS = [
    "https://www.tiktok.com/@ai_explained_official",
    "https://www.tiktok.com/@techinsider",
    "https://www.tiktok.com/@openai",
    "https://www.tiktok.com/@futurism",
    "https://www.tiktok.com/@therundownai",
]


# ── Cache helpers ──────────────────────────────────────────────────────────

def _is_cache_fresh() -> bool:
    if not INTEL_FILE.exists():
        return False
    try:
        data = json.loads(INTEL_FILE.read_text(encoding="utf-8"))
        scraped_at = datetime.fromisoformat(data.get("scraped_at", "2000-01-01"))
        return (datetime.utcnow() - scraped_at) < timedelta(hours=CACHE_HOURS)
    except Exception:
        return False


def load_intel() -> dict:
    """Load cached viral intel, or return safe defaults."""
    if INTEL_FILE.exists():
        try:
            return json.loads(INTEL_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"top_topics": [], "top_hooks": [], "top_posts": [], "scraped_at": ""}


# ── Apify scrape ───────────────────────────────────────────────────────────

def _run_apify_scrape() -> list:
    api_key = config.APIFY_API_KEY
    if not api_key:
        log.warning("APIFY_API_KEY not set — skipping viral scrape")
        return []

    urls = [f"https://www.instagram.com/{acc}/" for acc in config.COMPETITOR_ACCOUNTS]

    try:
        resp = requests.post(
            f"{APIFY_BASE}/acts/{APIFY_ACTOR}/runs",
            params={"token": api_key},
            json={
                "directUrls": urls,
                "resultsType": "posts",
                "resultsLimit": POSTS_PER_ACCOUNT,
                "proxy": {"useApifyProxy": True},
            },
            timeout=30,
        )
        resp.raise_for_status()
        run_id = resp.json()["data"]["id"]
        log.info("Apify run started: %s", run_id)

        # Poll until done (max 5 min)
        status_data = {}
        for _ in range(60):
            time.sleep(5)
            sr = requests.get(
                f"{APIFY_BASE}/actor-runs/{run_id}",
                params={"token": api_key},
                timeout=10,
            )
            status_data = sr.json()["data"]
            status = status_data.get("status", "")
            if status == "SUCCEEDED":
                break
            if status in ("FAILED", "ABORTED", "TIMED-OUT"):
                log.error("Apify run %s — status: %s", run_id, status)
                return []

        dataset_id = status_data.get("defaultDatasetId", "")
        if not dataset_id:
            log.error("Apify: no dataset ID in run response")
            return []

        items_resp = requests.get(
            f"{APIFY_BASE}/datasets/{dataset_id}/items",
            params={"token": api_key, "limit": POSTS_PER_ACCOUNT * len(config.COMPETITOR_ACCOUNTS)},
            timeout=30,
        )
        items_resp.raise_for_status()
        posts = items_resp.json()
        log.info("Apify scraped %d posts from %d accounts", len(posts), len(config.COMPETITOR_ACCOUNTS))
        return posts

    except Exception as exc:
        log.error("Apify scrape failed: %s", exc)
        return []


# ── Scoring ────────────────────────────────────────────────────────────────

def _score_post(post: dict) -> float:
    likes    = post.get("likesCount", 0) or 0
    comments = post.get("commentsCount", 0) or 0
    views    = post.get("videoViewCount", 0) or 0

    if views > 0:
        er = (likes + comments) / views * 100
    elif likes + comments > 0:
        er = min((likes + comments) / 500 * 10, 20.0)
    else:
        return 0.0

    return likes * 0.4 + comments * 2.5 + (views / 100) * 0.35 + er * 100


# ── Topic + hook extraction ────────────────────────────────────────────────

_TOPIC_KEYWORDS = {
    "AI tools":      ["ai tool", "artificial intelligence", "chatgpt", "claude", "gemini", "gpt", "openai", "anthropic"],
    "automation":    ["automat", "n8n", "zapier", "workflow", "agent", "no-code"],
    "tech news":     ["spacex", "meta", "microsoft", "amazon", "google", "apple", "tesla", "nvidia", "netflix", "uber",
                      "samsung", "zuckerberg", "elon musk", "sundar", "satya nadella", "jeff bezos", "jensen huang",
                      "tech", "technology", "launch", "release", "startup", "iphone", "android", "gaming"],
    "AI agents":     ["ai agent", "autonomous agent", "agentic", "robotics", "humanoid robot"],
    "science":       ["science", "research", "study", "discovery", "breakthrough", "nasa", "space", "biology", "physics", "quantum"],
    "geopolitics":   ["war", "sanction", "election", "president", "crisis", "china", "russia", "us policy", "nato", "ukraine"],
    "wealth/money":  ["money", "billion", "wealth", "invest", "stock", "crypto", "bitcoin", "millionaire", "luxury", "real estate", "acquisition", "deal", "merger", "ipo"],
    "viral story":   ["viral", "incredible", "unbelievable", "jaw-dropping", "shocked", "record", "first ever", "never before", "historic"],
    "history":       ["history", "historical", "decades ago", "years ago", "century", "ancient", "founded", "invented", "origin"],
    "nature":        ["nature", "animal", "wildlife", "environment", "ocean", "forest", "planet", "earth", "climate", "conservation"],
}


def _extract_topics(posts: list) -> list:
    topic_scores = {t: 0.0 for t in _TOPIC_KEYWORDS}
    for post in posts:
        caption = (post.get("caption") or "").lower()
        score   = post.get("_score", 1.0)
        for topic, kws in _TOPIC_KEYWORDS.items():
            if any(kw in caption for kw in kws):
                topic_scores[topic] += score
    return [t for t, s in sorted(topic_scores.items(), key=lambda x: x[1], reverse=True) if s > 0]


def _extract_hooks(posts: list) -> list:
    hooks = []
    for post in posts[:15]:
        caption = (post.get("caption") or "").strip()
        if not caption:
            continue
        first_line = caption.split("\n")[0].strip()
        if 10 < len(first_line) < 160:
            hooks.append(first_line)
    return hooks[:5]


# ── TikTok scraping ────────────────────────────────────────────────────────

def _run_tiktok_scrape() -> list:
    api_key = config.APIFY_API_KEY
    if not api_key:
        log.warning("APIFY_API_KEY not set — skipping TikTok scrape")
        return []
    try:
        resp = requests.post(
            f"{APIFY_BASE}/acts/{TIKTOK_ACTOR}/runs",
            params={"token": api_key},
            json={
                "profiles": TIKTOK_ACCOUNTS,
                "resultsPerPage": 10,
                "shouldDownloadVideos": False,
                "shouldDownloadCovers": False,
            },
            timeout=30,
        )
        resp.raise_for_status()
        run_id = resp.json()["data"]["id"]
        log.info("TikTok Apify run started: %s", run_id)
        status_data = {}
        for _ in range(48):
            time.sleep(5)
            sr = requests.get(
                f"{APIFY_BASE}/actor-runs/{run_id}",
                params={"token": api_key},
                timeout=10,
            )
            status_data = sr.json()["data"]
            status = status_data.get("status", "")
            if status == "SUCCEEDED":
                break
            if status in ("FAILED", "ABORTED", "TIMED-OUT"):
                log.error("TikTok Apify run %s — status: %s", run_id, status)
                return []
        dataset_id = status_data.get("defaultDatasetId", "")
        if not dataset_id:
            log.error("TikTok Apify: no dataset ID")
            return []
        items = requests.get(
            f"{APIFY_BASE}/datasets/{dataset_id}/items",
            params={"token": api_key, "limit": 50},
            timeout=30,
        )
        items.raise_for_status()
        posts = items.json()
        log.info("TikTok scraped %d posts", len(posts))
        return posts
    except Exception as exc:
        log.error("TikTok Apify scrape failed: %s", exc)
        return []


def _score_tiktok_post(post: dict) -> float:
    likes    = post.get("diggCount", 0) or 0
    comments = post.get("commentCount", 0) or 0
    plays    = post.get("playCount", 0) or 0
    shares   = post.get("shareCount", 0) or 0
    er = (likes + comments + shares) / plays * 100 if plays > 0 else 0.0
    return likes * 0.4 + comments * 2.5 + (plays / 100) * 0.3 + shares * 3.0 + er * 80


def _extract_tiktok_hooks(tiktok_posts: list, max_hooks: int = 5) -> list:
    scored = sorted(tiktok_posts, key=_score_tiktok_post, reverse=True)
    hooks = []
    for post in scored[:15]:
        caption = (post.get("text") or "").strip()
        if not caption:
            continue
        first_line = re.sub(r'\s*#\w+', '', caption.split("\n")[0]).strip()
        if 10 < len(first_line) < 160:
            hooks.append(first_line)
        if len(hooks) >= max_hooks:
            break
    return hooks


# ── Public API ─────────────────────────────────────────────────────────────

def scrape_and_cache() -> dict:
    """
    Main entry point.
    Returns fresh or cached viral intel dict:
      { scraped_at, top_topics, top_hooks, top_posts }
    """
    if _is_cache_fresh():
        log.info("Viral intel cache is fresh (< %dh) — skipping scrape", CACHE_HOURS)
        return load_intel()

    log.info("Scraping competitors: %s", ", ".join(config.COMPETITOR_ACCOUNTS))
    raw_posts = _run_apify_scrape()

    if not raw_posts:
        log.warning("Apify returned no posts — using stale cache")
        return load_intel()

    for post in raw_posts:
        post["_score"] = _score_post(post)
    raw_posts.sort(key=lambda p: p["_score"], reverse=True)
    top_posts = raw_posts[:30]

    topics   = _extract_topics(top_posts)
    ig_hooks = _extract_hooks(top_posts)

    log.info("Scraping TikTok AI/tech accounts for viral hooks...")
    tiktok_posts = _run_tiktok_scrape()
    tt_hooks = _extract_tiktok_hooks(tiktok_posts) if tiktok_posts else []

    hooks = ig_hooks + [h for h in tt_hooks if h not in ig_hooks]
    hooks = hooks[:10]
    log.info("Hooks — %d Instagram, %d TikTok", len(ig_hooks), len(tt_hooks))

    intel = {
        "scraped_at": datetime.utcnow().isoformat(),
        "top_topics": topics,
        "top_hooks":  hooks,
        "top_posts": [
            {
                "account":     p.get("ownerUsername", ""),
                "caption":     (p.get("caption") or "")[:300],
                "likes":       p.get("likesCount", 0),
                "comments":    p.get("commentsCount", 0),
                "score":       round(p["_score"], 1),
                "type":        p.get("type", ""),
                "url":         p.get("url", ""),
                "display_url": p.get("displayUrl") or p.get("videoThumbnailUrl") or "",
            }
            for p in top_posts[:10]
        ],
    }

    INTEL_FILE.parent.mkdir(parents=True, exist_ok=True)
    INTEL_FILE.write_text(json.dumps(intel, indent=2), encoding="utf-8")
    log.info("Viral intel saved — %d topics, %d hooks", len(topics), len(hooks))

    # Download competitor images for offline use in carousel backgrounds
    _download_competitor_images(intel["top_posts"])

    return intel


def _download_competitor_images(top_posts: list) -> None:
    """Download and cache competitor post images to data/competitor_images/."""
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    for i, post in enumerate(top_posts):
        display_url = post.get("display_url", "")
        if not display_url:
            continue
        account = post.get("account", "unknown")
        fname = f"{account}_{i:02d}.jpg"
        fpath = IMAGES_DIR / fname
        if fpath.exists():
            continue
        try:
            resp = requests.get(display_url, timeout=15,
                                headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code == 200 and len(resp.content) > 5000:
                fpath.write_bytes(resp.content)
                log.info("Competitor image saved: %s", fname)
        except Exception as exc:
            log.debug("Could not download competitor image %s: %s", fname, exc)


def get_competitor_images(max_images: int = 12) -> list:
    """Return list of local competitor image file paths for use as carousel backgrounds."""
    if not IMAGES_DIR.exists():
        return []
    paths = sorted(IMAGES_DIR.glob("*.jpg"))
    return [str(p) for p in paths[:max_images]]
