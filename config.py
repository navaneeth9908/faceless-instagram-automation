"""
Smart Content Hub – Central Configuration
All tuneable settings live here.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ── Paths ──────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
ASSETS_DIR = BASE_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
OUTPUT_DIR = BASE_DIR / "output"
DB_PATH = BASE_DIR / "data" / "posts.db"

for d in [ASSETS_DIR, FONTS_DIR, OUTPUT_DIR, DB_PATH.parent]:
    d.mkdir(parents=True, exist_ok=True)

# ── OpenAI (content generation + text) ────────────────────────────────────
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_TEXT_MODEL = os.getenv("OPENAI_TEXT_MODEL", "gpt-4o")

# ── Replicate (FLUX 1.1 Pro image generation) ──────────────────────────────
REPLICATE_API_TOKEN = os.getenv("REPLICATE_API_TOKEN", "")

# ── News APIs ──────────────────────────────────────────────────────────────
NEWS_API_KEY = os.getenv("NEWS_API_KEY", "")

# ── Pexels (FREE real photos — primary) ────────────────────────────────────
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "")

# ── Unsplash (FREE real photos — secondary) ─────────────────────────────────
UNSPLASH_ACCESS_KEY = os.getenv("UNSPLASH_ACCESS_KEY", "")

# ── Instagram Graph API ────────────────────────────────────────────────────
IG_ACCOUNT_ID = os.getenv("IG_ACCOUNT_ID", "")
IG_ACCESS_TOKEN = os.getenv("IG_ACCESS_TOKEN", "")
GRAPH_API_VER = "v20.0"
GRAPH_API_BASE = f"https://graph.facebook.com/{GRAPH_API_VER}"

# ── imgbb (free public image hosting — Blotato needs public URLs) ─────────
IMGBB_API_KEY = os.getenv("IMGBB_API_KEY", "")

# ── Apify (viral competitor scraping) ─────────────────────────────────────
APIFY_API_KEY = os.getenv("APIFY_API_KEY", "") or os.getenv("Apify_API_Key", "")
COMPETITOR_ACCOUNTS = [
    # Original high-performers
    "wealth",
    "technology",
    "uncover.ai",
    "futuretech",
    "techcrunch",
    "wired",
    "theverge",
    "nasa",
    "therundownai",
    "theincomet",
    # AI/tech additions
    "techinsider",
    "openai",
    "entrepreneur",
    "businessinsider",
    "aivalley.ai",
    "ai.magazine",
    "theneuralnerd",
    "daily.tech.news",
    "garyvee",
    "elonmusk",
    "marketingmaverick.in",
]

# ── Blotato (multi-platform posting: Instagram + TikTok + Facebook) ────────
BLOTATO_API_KEY = os.getenv("BLOTATO_API_KEY", "")
BLOTATO_IG_ACCOUNT_ID = os.getenv("BLOTATO_IG_ACCOUNT_ID", "")
BLOTATO_TT_ACCOUNT_ID = os.getenv("BLOTATO_TT_ACCOUNT_ID", "")
BLOTATO_FB_ACCOUNT_ID = os.getenv("BLOTATO_FB_ACCOUNT_ID", "")
BLOTATO_FB_PAGE_ID = os.getenv("BLOTATO_FB_PAGE_ID", "")

# ── Slack Notifications ────────────────────────────────────────────────────
SLACK_BOT_TOKEN = os.getenv("SLACK_BOT_TOKEN", "")
SLACK_CHANNEL = os.getenv("SLACK_CHANNEL", "#smart-content-hub")

# ── Telegram Bot ───────────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID", "")

# ── Schedule ───────────────────────────────────────────────────────────────
MORNING_POST_TIME = os.getenv("MORNING_POST_TIME", "08:00")
MIDDAY_POST_TIME  = os.getenv("MIDDAY_POST_TIME",  "12:00")
EVENING_POST_TIME = os.getenv("EVENING_POST_TIME", "19:00")

# ── Channel Branding ───────────────────────────────────────────────────────
CHANNEL_NAME = "Smart Content Hub"
CHANNEL_HANDLE = "@smart.contenthub"
SLIDES_PER_POST = 7

# ── Topic Rotation ─────────────────────────────────────────────────────────
TOPICS = [
    "artificial intelligence",
    "big tech",
    "technology",
    "wealth and money",
    "investments",
    "geopolitics",
    "science breakthrough",
    "viral story",
    "big tech",
    "artificial intelligence",
    "Indian AI",
    "history and facts",
    "nature and environment",
    "big tech",
    "Indian startups",
    "Apple",
    "Google",
    "Microsoft",
    "Tesla",
    "Amazon",
    "Meta",
    "Netflix",
    "Spotify",
    "Uber",
    "USA",
    "Trump",
    "government",
    "india",
    "china",
    "space",
    "claude",
    "chatgpt",
    "perplexity",
    "investments",
    "Indian startups",
    "Indian AI",
]

RSS_LANGUAGE = "en-US"

# ── Image Settings ─────────────────────────────────────────────────────────
IMAGE_SIZE = (1080, 1080)

TOPIC_THEMES = {
    "artificial intelligence": {
        "bg_top": (4, 4, 30),
        "bg_bottom": (10, 2, 45),
        "accent": (0, 200, 255),
        "badge_bg": (0, 120, 230),
        "badge_text": "AI",
        "emoji": "🤖",
    },
    "technology": {
        "bg_top": (3, 15, 25),
        "bg_bottom": (0, 8, 20),
        "accent": (0, 220, 180),
        "badge_bg": (0, 100, 190),
        "badge_text": "TECHNOLOGY",
        "emoji": "💻",
    },
    "geopolitics": {
        "bg_top": (20, 8, 5),
        "bg_bottom": (10, 3, 0),
        "accent": (255, 180, 0),
        "badge_bg": (180, 60, 0),
        "badge_text": "WORLD NEWS",
        "emoji": "🌍",
    },
    "science": {
        "bg_top": (4, 20, 14),
        "bg_bottom": (0, 10, 8),
        "accent": (0, 255, 140),
        "badge_bg": (0, 140, 70),
        "badge_text": "SCIENCE",
        "emoji": "🔬",
    },
    "wealth": {
        "bg_top": (20, 16, 0),
        "bg_bottom": (10, 8, 0),
        "accent": (255, 215, 0),
        "badge_bg": (160, 120, 0),
        "badge_text": "WEALTH",
        "emoji": "💰",
    },
    "history": {
        "bg_top": (18, 8, 4),
        "bg_bottom": (8, 3, 0),
        "accent": (210, 140, 60),
        "badge_bg": (130, 70, 20),
        "badge_text": "HISTORY",
        "emoji": "📜",
    },
    "nature": {
        "bg_top": (4, 18, 8),
        "bg_bottom": (0, 8, 4),
        "accent": (80, 220, 80),
        "badge_bg": (20, 130, 40),
        "badge_text": "NATURE",
        "emoji": "🌿",
    },
    "big tech": {
        "bg_top": (5, 5, 18),
        "bg_bottom": (0, 2, 10),
        "accent": (255, 255, 0),
        "badge_bg": (30, 30, 180),
        "badge_text": "BIG TECH",
        "emoji": "🏢",
    },
    "default": {
        "bg_top": (10, 10, 20),
        "bg_bottom": (4, 4, 12),
        "accent": (180, 0, 255),
        "badge_bg": (100, 0, 200),
        "badge_text": "TRENDING",
        "emoji": "🔥",
    },
}


def get_theme(topic: str) -> dict:
    topic_lower = topic.lower()
    for key, theme in TOPIC_THEMES.items():
        if key in topic_lower:
            return theme
    # Broader fallback matches for new topic names
    if "big tech" in topic_lower or "tech" in topic_lower:
        return TOPIC_THEMES["big tech"]
    if "wealth" in topic_lower or "money" in topic_lower:
        return TOPIC_THEMES["wealth"]
    if "history" in topic_lower or "facts" in topic_lower:
        return TOPIC_THEMES["history"]
    if (
        "nature" in topic_lower
        or "environment" in topic_lower
        or "wildlife" in topic_lower
    ):
        return TOPIC_THEMES["nature"]
    if "viral" in topic_lower:
        return TOPIC_THEMES["default"]
    return TOPIC_THEMES["default"]


# ── Flags ──────────────────────────────────────────────────────────────────
DRY_RUN = os.getenv("DRY_RUN", "false").lower() == "true"
