"""
Smart Content Hub – URL Content Extractor
Extracts a story dict from a news article URL or Instagram post/reel URL.
- Instagram: uses Apify scraper to get real caption, then GPT-4o classifies topic
- News URL: uses OpenAI web_search_preview to fetch and parse article
"""

import json
import logging
import re
import time

import requests

import config

log = logging.getLogger(__name__)

VALID_TOPICS = (
    "artificial intelligence|technology|big tech|geopolitics|science breakthrough"
    "|investments|wealth and money|viral story|history and facts"
    "|nature and environment|Indian startups|Indian AI"
)

_STORY_FIELDS = {"title", "summary", "source", "url", "topic"}

APIFY_BASE  = "https://api.apify.com/v2"
APIFY_ACTOR = "apify~instagram-scraper"


# ── OpenAI helpers ─────────────────────────────────────────────────────────

def _get_client():
    from openai import OpenAI
    return OpenAI(api_key=config.OPENAI_API_KEY)


def _call_openai_web(prompt: str) -> str:
    try:
        client = _get_client()
        resp = client.responses.create(
            model="gpt-4o",
            tools=[{"type": "web_search_preview"}],
            input=prompt,
        )
        text = getattr(resp, "output_text", "") or ""
        if not text:
            for item in getattr(resp, "output", []):
                for c in getattr(item, "content", []):
                    text += getattr(c, "text", "")
        return text
    except Exception as exc:
        log.warning("OpenAI web call failed: %s", exc)
        return ""


def _call_openai_text(prompt: str) -> str:
    try:
        client = _get_client()
        resp = client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
        return resp.choices[0].message.content or ""
    except Exception as exc:
        log.warning("OpenAI text call failed: %s", exc)
        return ""


def _parse_story_json(text: str, fallback_url: str) -> dict | None:
    m = re.search(r'\{[\s\S]*?\}', text)
    if not m:
        return None
    try:
        data = json.loads(m.group())
    except Exception:
        return None
    if not data.get("title") or not data.get("topic"):
        return None
    data.setdefault("url", fallback_url)
    data.setdefault("source", "Web")
    data.setdefault("summary", data["title"])
    return {k: str(data.get(k, "")).strip() for k in _STORY_FIELDS}


# ── Apify Instagram scraper ─────────────────────────────────────────────────

def _apify_scrape_ig_post(ig_url: str) -> dict | None:
    """Use Apify to fetch real caption + metadata from an Instagram post/reel."""
    api_key = config.APIFY_API_KEY
    if not api_key:
        log.warning("APIFY_API_KEY not set — cannot scrape Instagram post")
        return None

    try:
        resp = requests.post(
            f"{APIFY_BASE}/acts/{APIFY_ACTOR}/runs",
            params={"token": api_key},
            json={
                "directUrls": [ig_url],
                "resultsType": "posts",
                "resultsLimit": 1,
                "proxy": {"useApifyProxy": True},
            },
            timeout=30,
        )
        resp.raise_for_status()
        run_id = resp.json()["data"]["id"]
        log.info("Apify IG post run started: %s", run_id)

        # Poll until done (max 2 min)
        status_data = {}
        for _ in range(24):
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
                log.error("Apify IG run %s failed: %s", run_id, status)
                return None

        dataset_id = status_data.get("defaultDatasetId", "")
        if not dataset_id:
            return None

        items = requests.get(
            f"{APIFY_BASE}/datasets/{dataset_id}/items",
            params={"token": api_key, "limit": 1},
            timeout=10,
        )
        items.raise_for_status()
        posts = items.json()
        if not posts:
            log.warning("Apify returned no items for %s", ig_url)
            return None

        post = posts[0]
        caption = (post.get("caption") or "").strip()
        owner   = post.get("ownerUsername", "Instagram")
        log.info("Apify got caption (%d chars) from @%s", len(caption), owner)
        return {"caption": caption, "owner": owner}

    except Exception as exc:
        log.error("Apify IG scrape failed: %s", exc)
        return None


def _story_from_caption(caption: str, owner: str, ig_url: str) -> dict | None:
    """Ask GPT-4o to turn a real IG caption into a story dict (no web search needed)."""
    prompt = (
        f"This is the caption from an Instagram post by @{owner}:\n\n"
        f'"""{caption[:1000]}"""\n\n'
        f"Based on this caption, return ONLY a JSON object (no markdown, no fences):\n"
        f'{{"title":"engaging news headline about this topic",'
        f'"summary":"2-3 sentences summarising the key facts from the caption",'
        f'"source":"{owner}",'
        f'"url":"{ig_url}",'
        f'"topic":"one of: {VALID_TOPICS}"}}'
    )
    text = _call_openai_text(prompt)
    return _parse_story_json(text, fallback_url=ig_url)


# ── Public API ──────────────────────────────────────────────────────────────

def extract_story_from_url(url: str) -> dict | None:
    """Extract a story dict from a news article URL."""
    prompt = (
        f'Fetch the article at this URL and extract its content: {url}\n'
        f'Return ONLY a JSON object (no markdown, no fences):\n'
        f'{{"title":"exact article headline","summary":"2-3 sentences with specific facts and numbers",'
        f'"source":"publication name","url":"{url}",'
        f'"topic":"one of: {VALID_TOPICS}"}}'
    )
    text = _call_openai_web(prompt)
    story = _parse_story_json(text, fallback_url=url)
    if not story:
        log.warning("Could not extract story from URL: %s", url)
    return story


def extract_story_from_instagram(ig_url: str) -> dict | None:
    """
    Extract a story dict from an Instagram post or reel URL.
    Strategy: Apify scrapes real caption → GPT classifies topic.
    Falls back to OpenAI web guess only if Apify fails.
    """
    # Primary: Apify real scrape
    post_data = _apify_scrape_ig_post(ig_url)
    if post_data and post_data.get("caption"):
        story = _story_from_caption(post_data["caption"], post_data["owner"], ig_url)
        if story:
            log.info("IG story extracted via Apify: %s", story["title"][:60])
            return story
        log.warning("GPT failed to parse caption into story — trying web fallback")

    # Fallback: OpenAI web search (less reliable for IG)
    log.warning("Falling back to OpenAI web search for IG post: %s", ig_url)
    prompt = (
        f'Visit this Instagram post and identify its topic and content: {ig_url}\n'
        f'Then find the latest news about that same topic from other sources.\n'
        f'Return ONLY a JSON object (no markdown, no fences) for a FRESH story on the same topic:\n'
        f'{{"title":"engaging news headline about this topic","summary":"2-3 sentences with specific facts from recent news",'
        f'"source":"Instagram","url":"{ig_url}",'
        f'"topic":"one of: {VALID_TOPICS}"}}'
    )
    text = _call_openai_web(prompt)
    story = _parse_story_json(text, fallback_url=ig_url)
    if not story:
        log.warning("Could not extract story from Instagram URL: %s", ig_url)
    return story
