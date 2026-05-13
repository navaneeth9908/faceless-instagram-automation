"""
Smart Content Hub – Viral News Fetcher

Priority order:
  1. OpenAI Responses API + web_search_preview  — GPT-4o browses the live web
  2. Reddit hot posts (r/worldnews, r/technology, etc.) — real viral signal via upvotes
  3. Google News RSS — reliable fallback
  4. NewsAPI — final fallback
"""

import json
import logging
import random
import re
from datetime import datetime, timedelta
from typing import List, Optional

import feedparser
import requests

import config
from modules.logger import is_headline_used, mark_headline_used, is_topic_on_cooldown, mark_topic_used, get_recent_topics

log = logging.getLogger(__name__)

VIRAL_SUBREDDITS = [
    # World & politics
    ("worldnews",           "geopolitics"),
    ("news",                "viral story"),
    # Tech & companies
    ("technology",          "technology"),
    ("tech",                "technology"),
    ("apple",               "big tech"),
    ("google",              "big tech"),
    ("microsoft",           "big tech"),
    ("Amazon",              "big tech"),
    ("spacex",              "big tech"),
    ("teslamotors",         "big tech"),
    ("nvidia",              "big tech"),
    ("meta",                "big tech"),
    ("netflix",             "big tech"),
    ("OpenAI",              "artificial intelligence"),
    # AI
    ("singularity",         "artificial intelligence"),
    ("artificial",          "artificial intelligence"),
    ("MachineLearning",     "artificial intelligence"),
    ("Futurology",          "artificial intelligence"),
    # Science & space
    ("science",             "science breakthrough"),
    ("space",               "science breakthrough"),
    ("SpaceXLounge",        "big tech"),
    # Viral & curiosity
    ("Unexpected",          "viral story"),
    ("interestingasfuck",   "viral story"),
    ("todayilearned",       "history and facts"),
    ("History",             "history and facts"),
    # Money & wealth
    ("economics",           "wealth and money"),
    ("investing",           "investments"),
    ("wallstreetbets",      "investments"),
    ("stocks",              "investments"),
    ("venturecapital",      "investments"),
    # India tech & startups
    ("india",               "Indian startups"),
    ("IndiaInvestments",    "investments"),
    ("startups",            "Indian startups"),
    ("indiaspeaks",         "Indian AI"),
    # Nature
    ("NatureIsFuckingLit",  "nature and environment"),
]

# Company-specific RSS search terms
_COMPANY_TERMS = (
    "SpaceX OR Meta OR Microsoft OR Amazon OR Google OR Apple OR Tesla OR Nvidia "
    "OR OpenAI OR Anthropic OR Netflix OR Uber OR Samsung OR Twitter OR xAI"
)

RSS_QUERIES = {
    "artificial intelligence": "artificial intelligence AI ChatGPT OpenAI Claude Gemini Anthropic",
    "technology":              f"technology innovation {_COMPANY_TERMS}",
    "big tech":                _COMPANY_TERMS,
    "geopolitics":             "geopolitics world news crisis sanctions war election",
    "science breakthrough":    "science discovery research breakthrough NASA space quantum",
    "wealth and money":        "billion dollar deal merger acquisition luxury wealth IPO",
    "investments":             "startup funding Series A B C venture capital investment IPO angel round",
    "Indian startups":         "India startup funding Bangalore Mumbai Delhi unicorn tech entrepreneurship",
    "Indian AI":               "India artificial intelligence AI startup Bengaluru IIT machine learning",
    "viral story":             "viral shocking record breaking first ever historic",
    "history and facts":       "history historical fact discovery origin ancient",
    "nature and environment":  "wildlife nature discovery environment ocean conservation",
}

_COMPANY_NEWSAPI = (
    "SpaceX OR Meta OR Microsoft OR Amazon OR Google OR Apple OR Tesla OR Nvidia "
    "OR OpenAI OR Anthropic OR Netflix OR Uber OR Samsung OR Elon Musk OR Mark Zuckerberg "
    "OR Sundar Pichai OR Satya Nadella OR Jeff Bezos OR Jensen Huang"
)

NEWSAPI_QUERIES = {
    "artificial intelligence": "artificial intelligence OR ChatGPT OR LLM OR OpenAI OR Claude OR Gemini OR Anthropic",
    "technology":              f"technology OR startup OR innovation OR {_COMPANY_NEWSAPI}",
    "big tech":                _COMPANY_NEWSAPI,
    "geopolitics":             "geopolitics OR international OR war OR sanctions OR diplomacy OR election",
    "science breakthrough":    "science breakthrough OR discovery OR research OR NASA OR quantum OR space",
    "wealth and money":        "billion OR acquisition OR merger OR IPO OR luxury OR wealth OR investment",
    "investments":             "startup funding OR Series A OR Series B OR venture capital OR angel investment OR IPO OR unicorn",
    "Indian startups":         "India startup OR Indian unicorn OR Bangalore tech OR Mumbai startup OR Indian entrepreneur",
    "Indian AI":               "India AI OR Indian artificial intelligence OR IIT AI OR Bengaluru AI startup OR India machine learning",
    "viral story":             "viral OR shocking OR record OR historic OR first ever",
    "history and facts":       "history OR historical OR century OR origin OR founded OR ancient",
    "nature and environment":  "wildlife OR nature OR environment OR ocean OR conservation OR climate",
}


# ── Strategy 1: OpenAI web search ──────────────────────────────────────────

def _openai_viral_hunt() -> List[dict]:
    """GPT-4o browses the live web for today's most viral stories."""
    if not config.OPENAI_API_KEY:
        return []
    try:
        from openai import OpenAI
        client = OpenAI(api_key=config.OPENAI_API_KEY)

        recent = get_recent_topics(days=3)
        avoid_clause = (
            f" AVOID topics already covered recently: {', '.join(recent)}." if recent else ""
        )

        prompt = (
            "Search the web right now and find the 5 most viral, shocking, and widely-discussed "
            "news stories happening TODAY. Pick stories from DIVERSE topic categories — do NOT "
            "cluster them all around AI or Indian startups. Mix across: tech company news, "
            "geopolitics, science discoveries, wealth/business, viral human interest, "
            "space, health, environment, and AI breakthroughs."
            + avoid_clause +
            " Return ONLY a JSON array (no markdown, no fences) with these fields:\n"
            '[{"title":"exact headline","summary":"2-3 sentences with specific facts numbers names",'
            '"source":"outlet name","url":"article URL",'
            '"topic":"artificial intelligence|technology|geopolitics|science breakthrough|investments|Indian startups|Indian AI|wealth and money|viral story|history and facts|nature and environment|big tech"}]'
        )

        resp = client.responses.create(
            model="gpt-4o",
            tools=[{"type": "web_search_preview"}],
            input=prompt,
        )

        # Extract text from Responses API output
        text = getattr(resp, "output_text", "") or ""
        if not text:
            for item in getattr(resp, "output", []):
                for c in getattr(item, "content", []):
                    text += getattr(c, "text", "")

        m = re.search(r'\[[\s\S]*?\]', text)
        if not m:
            log.warning("OpenAI web search: no JSON array in response")
            return []

        stories = json.loads(m.group())
        result = []
        for s in stories:
            title = (s.get("title") or "").strip()
            if title and not is_headline_used(title):
                result.append({
                    "title":   title,
                    "summary": (s.get("summary") or title)[:600],
                    "source":  s.get("source") or "OpenAI Web Search",
                    "url":     s.get("url") or "",
                    "topic":   s.get("topic") or "technology",
                })
        log.info("OpenAI web search: %d viral stories found", len(result))
        return result

    except Exception as exc:
        log.warning("OpenAI web search failed (%s) — trying Reddit", exc)
        return []


# ── Strategy 2: Reddit hot posts ───────────────────────────────────────────

def _reddit_viral() -> List[dict]:
    """Hot Reddit posts with score > 3000 = genuinely viral content."""
    headers  = {"User-Agent": "SmartContentHub/1.0"}
    stories  = []

    for sub, topic in VIRAL_SUBREDDITS:
        try:
            resp = requests.get(
                f"https://www.reddit.com/r/{sub}/hot.json",
                headers=headers,
                params={"limit": 20},
                timeout=10,
            )
            resp.raise_for_status()
            for child in resp.json()["data"]["children"]:
                d     = child["data"]
                title = (d.get("title") or "").strip()
                score = d.get("score", 0)
                if not title or d.get("stickied") or score < 3000:
                    continue
                if is_headline_used(title):
                    continue
                stories.append({
                    "title":   title,
                    "summary": (d.get("selftext") or title)[:400],
                    "source":  f"r/{sub}",
                    "url":     d.get("url") or "",
                    "topic":   topic,
                    "_score":  score,
                })
        except Exception as exc:
            log.warning("Reddit r/%s failed (%s)", sub, exc)

    stories.sort(key=lambda x: x["_score"], reverse=True)
    for s in stories:
        s.pop("_score", None)

    log.info("Reddit viral: %d stories (score≥3000)", len(stories))
    return stories


def _enrich_reddit(story: dict) -> dict:
    """Search Google News RSS to get a proper summary for a Reddit-sourced title."""
    enriched = _from_rss(story["topic"], keyword=story["title"][:80])
    if enriched:
        enriched["source"] = f"Reddit → {enriched['source']}"
        return enriched
    return story


# ── Strategy 3: Google News RSS ────────────────────────────────────────────

def _from_rss(topic: str, keyword: str = "") -> Optional[dict]:
    query = keyword if keyword else RSS_QUERIES.get(topic, topic)
    url   = (
        "https://news.google.com/rss/search"
        f"?q={requests.utils.quote(query)}"
        "&hl=en-US&gl=US&ceid=US:en"
    )
    try:
        feed    = feedparser.parse(url)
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


# ── Strategy 4: NewsAPI ────────────────────────────────────────────────────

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
                "sortBy":   "popularity",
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


# ── Public API ─────────────────────────────────────────────────────────────

def _viral_topic_order() -> list:
    """
    Return topics ordered by: (1) our own engagement data, (2) competitor intel, (3) config.
    """
    # Highest priority: our own analytics (what topics our audience actually engages with)
    try:
        from modules.analytics import get_top_performing_topics
        analytics_topics = get_top_performing_topics(5)
        if analytics_topics:
            ordered = analytics_topics[:]
            for t in config.TOPICS:
                if t not in ordered:
                    ordered.append(t)
            log.info("Topic order biased by analytics: %s", analytics_topics)
            return ordered
    except Exception:
        pass

    try:
        from modules.viral_scraper import load_intel
        intel = load_intel()
        viral_topics = intel.get("top_topics", [])
        if viral_topics:
            # Map viral topic labels → config topic keys
            label_map = {
                "AI tools":     "artificial intelligence",
                "automation":   "artificial intelligence",
                "AI agents":    "artificial intelligence",
                "tech news":    "big tech",
                "science":      "science breakthrough",
                "geopolitics":  "geopolitics",
                "wealth/money": "investments",
                "viral story":  "viral story",
                "history":      "history and facts",
                "nature":       "nature and environment",
            }
            ordered = []
            for vt in viral_topics:
                mapped = label_map.get(vt)
                if mapped and mapped not in ordered:
                    ordered.append(mapped)
            # Append any config topics not already in list
            for t in config.TOPICS:
                if t not in ordered:
                    ordered.append(t)
            return ordered
    except Exception as exc:
        log.debug("Could not load viral intel for topic order: %s", exc)
    return config.TOPICS


def pick_trending_story() -> Optional[dict]:
    """
    Find the most viral story available right now.
    Tries: OpenAI web search → Reddit hot → Google News RSS → NewsAPI.
    Topic selection is biased toward what's currently viral on competitor accounts.
    """
    # 1. OpenAI web search (live web browsing) — skip stories on cooldown topics
    stories = _openai_viral_hunt()
    for story in stories:
        topic = story.get("topic", "technology")
        if is_topic_on_cooldown(topic):
            log.info("Skipping OpenAI story (topic '%s' on cooldown): %s", topic, story["title"][:60])
            continue
        mark_headline_used(story["title"])
        mark_topic_used(topic)
        log.info("VIRAL (OpenAI web search): %s", story["title"][:80])
        return story

    # 2. Reddit viral posts
    stories = _reddit_viral()
    for story in stories:
        topic = story.get("topic", "viral story")
        if is_topic_on_cooldown(topic):
            continue
        story = _enrich_reddit(story)
        mark_headline_used(story["title"])
        mark_topic_used(topic)
        log.info("VIRAL (Reddit): %s", story["title"][:80])
        return story

    # 3. Google News RSS → NewsAPI biased toward viral topics
    log.info("Falling back to viral-biased topic rotation")
    counter_file = config.BASE_DIR / "data" / "post_counter.txt"
    try:
        idx = int(counter_file.read_text().strip())
    except Exception:
        idx = 0
    topic_order = _viral_topic_order()
    # Skip topics on cooldown
    for i in range(len(topic_order)):
        topic = topic_order[(idx + i) % len(topic_order)]
        if not is_topic_on_cooldown(topic):
            break
    else:
        topic = topic_order[idx % len(topic_order)]  # all on cooldown, just use next
    log.info("Topic selected (viral-biased): %s", topic)
    story = _from_rss(topic) or _from_newsapi(topic)
    if story:
        mark_headline_used(story["title"])
        mark_topic_used(topic)
    return story


def fetch_story(topic: str, trending_keyword: str = "") -> Optional[dict]:
    story = _from_rss(topic, trending_keyword) or _from_newsapi(topic, trending_keyword)
    if story:
        mark_headline_used(story["title"])
        mark_topic_used(topic)
    return story


def pick_topic(post_index: int) -> str:
    return config.TOPICS[post_index % len(config.TOPICS)]


# ── Helpers ────────────────────────────────────────────────────────────────

def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _is_recent(pub_str: str, max_hours: int = 72) -> bool:
    if not pub_str:
        return True
    for fmt in [
        "%a, %d %b %Y %H:%M:%S %Z",
        "%a, %d %b %Y %H:%M:%S %z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S%z",
    ]:
        try:
            dt = datetime.strptime(pub_str[:32], fmt).replace(tzinfo=None)
            return (datetime.utcnow() - dt) <= timedelta(hours=max_hours)
        except ValueError:
            continue
    return True
