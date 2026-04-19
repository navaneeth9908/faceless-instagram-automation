"""
Smart Content Hub – News Fetcher (UPGRADED)
Pulls TRENDING topics from Google Trends RSS first,
then fetches full articles from Google News RSS + NewsAPI.
"""

import logging
import random
import re
from datetime import datetime, timedelta
from typing import Optional, List

import feedparser
import requests

import config
from modules.logger import is_headline_used, mark_headline_used

log = logging.getLogger(__name__)

# ── Google Trends (find what's HOT right now) ──────────────────────────────
GOOGLE_TRENDS_RSS = "https://trends.google.com/trends/trendingsearches/daily/rss?geo=US"

# Our allowed categories — filter trends that match these
CATEGORY_KEYWORDS = {
    "artificial intelligence": [
        "ai", "chatgpt", "openai", "gemini", "llm", "gpt", "claude", "machine learning",
        "deepmind", "anthropic", "nvidia", "robot", "automation", "artificial intelligence",
    ],
    "technology": [
        "tech", "apple", "google", "microsoft", "amazon", "meta", "tesla", "startup",
        "software", "app", "iphone", "android", "chip", "semiconductor", "cloud", "cyber",
        "hack", "quantum", "space", "satellite", "electric",
    ],
    "geopolitics": [
        "war", "conflict", "sanction", "trade", "tariff", "nato", "china", "russia",
        "ukraine", "israel", "iran", "election", "president", "government", "military",
        "economy", "inflation", "recession", "climate", "summit", "deal", "alliance",
    ],
    "science": [
        "science", "discovery", "research", "nasa", "spacex", "cancer", "vaccine",
        "gene", "crispr", "physics", "climate", "ocean", "species", "fossil", "planet",
    ],
}

# RSS queries for full article search
RSS_QUERIES = {
    "artificial intelligence": "artificial intelligence AI ChatGPT",
    "technology":              "technology innovation future",
    "geopolitics":             "geopolitics world news global politics",
    "science":                 "science breakthrough discovery research",
}

NEWSAPI_QUERIES = {
    "artificial intelligence": "artificial intelligence OR ChatGPT OR LLM",
    "technology":              "technology OR startup OR innovation",
    "geopolitics":             "geopolitics OR international relations OR war OR diplomacy",
    "science":                 "science breakthrough OR research discovery",
}


# ── Public API ─────────────────────────────────────────────────────────────

def fetch_trending_topics() -> List[dict]:
    """
    Fetch today's top trending searches from Google Trends.
    Returns list of {keyword, traffic, category} dicts.
    """
    try:
        feed = feedparser.parse(GOOGLE_TRENDS_RSS)
        trends = []
        for entry in feed.entries[:25]:
            title   = entry.get("title", "").strip()
            traffic = entry.get("ht_approx_traffic", "")
            if not title:
                continue
            category = _categorise(title)
            if category:
                trends.append({
                    "keyword":  title,
                    "traffic":  traffic,
                    "category": category,
                })
        log.info("📈 Google Trends: %d relevant topics found", len(trends))
        return trends
    except Exception as exc:
        log.warning("Google Trends fetch failed (%s) — falling back to topic rotation", exc)
        return []


def fetch_story(topic: str, trending_keyword: str = "") -> Optional[dict]:
    """
    Fetch a full news article for the given topic.
    If trending_keyword is provided, searches for that specifically.
    """
    story = _from_rss(topic, trending_keyword) or _from_newsapi(topic, trending_keyword)
    if story:
        mark_headline_used(story["title"])
        log.info("✅ Fetched story: %s", story["title"][:80])
    else:
        log.warning("No fresh story found for topic: %s | keyword: %s", topic, trending_keyword)
    return story


def pick_topic(post_index: int) -> str:
    """Rotate through topics so consecutive posts differ."""
    return config.TOPICS[post_index % len(config.TOPICS)]


def pick_trending_story() -> Optional[dict]:
    """
    Master function: find today's hottest trending topic in our categories,
    then fetch a full article about it.
    Returns story dict or None.
    """
    trends = fetch_trending_topics()

    if trends:
        # Prioritise highest-traffic trends
        for trend in trends:
            story = fetch_story(trend["category"], trending_keyword=trend["keyword"])
            if story:
                story["trending_keyword"] = trend["keyword"]
                story["trending_traffic"] = trend.get("traffic", "")
                log.info(
                    "🔥 Trending: '%s' (~%s searches) → %s",
                    trend["keyword"], trend.get("traffic", "?"), story["title"][:60],
                )
                return story

    # Fallback: use topic rotation
    log.info("Using topic rotation fallback")
    import modules.logger as db
    counter_file = config.BASE_DIR / "data" / "post_counter.txt"
    try:
        idx = int(counter_file.read_text().strip())
    except Exception:
        idx = 0
    topic = pick_topic(idx)
    return fetch_story(topic)


# ── Google News RSS ────────────────────────────────────────────────────────

def _from_rss(topic: str, keyword: str = "") -> Optional[dict]:
    base_query = keyword if keyword else RSS_QUERIES.get(topic, topic)
    url = (
        "https://news.google.com/rss/search"
        f"?q={requests.utils.quote(base_query)}"
        f"&hl={config.RSS_LANGUAGE}&gl=US&ceid=US:en"
    )
    try:
        feed = feedparser.parse(url)
        entries = list(feed.entries or [])
        random.shuffle(entries)
        for entry in entries[:20]:
            title   = _clean(entry.get("title", ""))
            summary = _clean(entry.get("summary", "") or entry.get("description", ""))
            source  = entry.get("source", {}).get("title", "Google News")
            link    = entry.get("link", "")
            pub     = entry.get("published", "")
            if not title or is_headline_used(title):
                continue
            if not _is_recent(pub):
                continue
            return {
                "title":   title,
                "summary": summary[:600],
                "source":  source,
                "url":     link,
                "topic":   topic,
            }
    except Exception as exc:
        log.error("RSS fetch error: %s", exc)
    return None


# ── NewsAPI ────────────────────────────────────────────────────────────────

def _from_newsapi(topic: str, keyword: str = "") -> Optional[dict]:
    if not config.NEWS_API_KEY:
        return None
    query = keyword if keyword else NEWSAPI_QUERIES.get(topic, topic)
    try:
        resp = requests.get(
            "https://newsapi.org/v2/everything",
            params={
                "q":        query,
                "language": "en",
                "sortBy":   "publishedAt",
                "pageSize": 20,
                "from":     (datetime.utcnow() - timedelta(days=2)).strftime("%Y-%m-%d"),
                "apiKey":   config.NEWS_API_KEY,
            },
            timeout=10,
        )
        resp.raise_for_status()
        articles = resp.json().get("articles", [])
        random.shuffle(articles)
        for art in articles:
            title   = _clean(art.get("title", ""))
            summary = _clean(art.get("description", "") or "")
            source  = art.get("source", {}).get("name", "NewsAPI")
            link    = art.get("url", "")
            pub     = art.get("publishedAt", "")
            if not title or "[Removed]" in title:
                continue
            if is_headline_used(title):
                continue
            return {
                "title":   title,
                "summary": summary[:600],
                "source":  source,
                "url":     link,
                "topic":   topic,
            }
    except Exception as exc:
        log.error("NewsAPI fetch error: %s", exc)
    return None


# ── Helpers ────────────────────────────────────────────────────────────────

def _categorise(keyword: str) -> Optional[str]:
    """Return which category a trending keyword belongs to, or None if irrelevant."""
    kw_lower = keyword.lower()
    for category, words in CATEGORY_KEYWORDS.items():
        if any(w in kw_lower for w in words):
            return category
    return None


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _is_recent(pub_str: str, max_hours: int = 72) -> bool:
    if not pub_str:
        return True
    fmts = [
        "%a, %d %b %Y %H:%M:%S %Z",
        "%a, %d %b %Y %H:%M:%S %z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S%z",
    ]
    for fmt in fmts:
        try:
            pub_dt = datetime.strptime(pub_str[:32], fmt).replace(tzinfo=None)
            return (datetime.utcnow() - pub_dt) <= timedelta(hours=max_hours)
        except ValueError:
            continue
    return True
