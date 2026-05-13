"""
Smart Content Hub – Telegram Bot
Polls Telegram for messages and triggers the full post pipeline immediately.

Supported inputs:
  - Plain text topic  → fetch news on that topic
  - News article URL  → extract article, generate carousel
  - Instagram post/reel URL → scrape topic, generate fresh carousel
"""

import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path

import requests

import config

log = logging.getLogger(__name__)

TELEGRAM_API = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}"
IG_REEL_RE   = re.compile(r'instagram\.com/reel/[\w-]+', re.IGNORECASE)
IG_POST_RE   = re.compile(r'instagram\.com/p/[\w-]+', re.IGNORECASE)
URL_RE        = re.compile(r'https?://\S+', re.IGNORECASE)


# ── Telegram API helpers ───────────────────────────────────────────────────

def send_message(chat_id: int, text: str) -> None:
    try:
        requests.post(
            f"{TELEGRAM_API}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=10,
        )
    except Exception as exc:
        log.warning("Telegram send_message failed: %s", exc)


def _get_updates(offset: int, timeout: int = 30) -> list:
    try:
        resp = requests.get(
            f"{TELEGRAM_API}/getUpdates",
            params={"offset": offset, "timeout": timeout},
            timeout=timeout + 5,
        )
        return resp.json().get("result", [])
    except Exception as exc:
        log.warning("Telegram getUpdates failed: %s", exc)
        return []


# ── Message classification ─────────────────────────────────────────────────

def _classify_message(text: str) -> tuple:
    """Returns (kind, value). Priority: ig_reel > ig_post > news_url > topic."""
    url_match = URL_RE.search(text)
    if url_match:
        url = url_match.group()
        if IG_REEL_RE.search(url):
            return ("ig_reel", url)
        if IG_POST_RE.search(url):
            return ("ig_post", url)
        return ("news_url", url)
    stripped = text.strip()
    if stripped:
        return ("topic", stripped)
    return ("unknown", "")


# ── Story building ─────────────────────────────────────────────────────────

def _build_story_from_message(text: str, chat_id: int) -> dict | None:
    from modules.news_fetcher import fetch_story, pick_trending_story
    from modules import url_extractor

    kind, value = _classify_message(text)

    if kind == "unknown":
        send_message(chat_id, "Send a topic, news URL, or Instagram post/reel link to trigger a post.")
        return None

    if kind == "topic":
        send_message(chat_id, f"Fetching news on: {value[:60]}...")
        story = fetch_story(topic=value)
        if not story:
            send_message(chat_id, f"No news found on '{value}' — using today's trending story instead.")
            story = pick_trending_story()
        if not story:
            send_message(chat_id, "No story found right now. Try again later.")
            return None
        return story

    if kind == "news_url":
        send_message(chat_id, "Extracting article from URL...")
        story = url_extractor.extract_story_from_url(value)
        if not story:
            send_message(chat_id, "Could not extract content from that URL. Try a different link or send a topic instead.")
            return None
        return story

    if kind in ("ig_post", "ig_reel"):
        send_message(chat_id, "Scraping Instagram post...")
        story = url_extractor.extract_story_from_instagram(value)
        if not story:
            send_message(chat_id, "Could not read that Instagram post — it may be private or deleted. Try sending a topic instead.")
            return None
        return story

    return None


# ── Pipeline runner (worker thread) ───────────────────────────────────────

def _run_pipeline_with_updates(story: dict, chat_id: int) -> None:
    import modules.logger as db
    import modules.image_renderer as pil_renderer
    from modules.content_generator import generate_post
    from modules.blotato_poster import post_all_platforms
    from modules.slack_notifier import send_post_notification

    db.init_db()

    # Generate content
    send_message(chat_id, f"Generating carousel content for: {story['title'][:60]}...")
    try:
        post_data = generate_post(story)
    except Exception as exc:
        log.error("Telegram pipeline: content generation failed: %s", exc)
        send_message(chat_id, f"Content generation failed: {exc}")
        return

    post_id = db.log_post(
        topic=story["topic"],
        headline=story["title"],
        news_url=story.get("url", ""),
        caption=post_data["caption"],
    )

    # Render slides
    send_message(chat_id, "Rendering slides...")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    slide_dir = config.OUTPUT_DIR / ts
    try:
        image_paths = pil_renderer.render_carousel(post_data, story, slide_dir)
    except Exception as exc:
        log.error("Telegram pipeline: rendering failed: %s", exc)
        db.update_post_status(post_id, "render_failed", error_msg=str(exc))
        send_message(chat_id, f"Slide rendering failed: {exc}")
        return

    # Post to all platforms
    send_message(chat_id, "Posting to Instagram, TikTok, Facebook...")
    try:
        platform_results = post_all_platforms(
            image_paths, post_data["caption"], post_data["hashtags"]
        )
        platforms = ", ".join(platform_results.keys())
        post_url = f"Posted to {platforms}"
        db.update_post_status(post_id, "posted", post_url=post_url)
    except Exception as exc:
        log.error("Telegram pipeline: posting failed: %s", exc)
        db.update_post_status(post_id, "post_failed", error_msg=str(exc))
        send_message(chat_id, f"Posting failed: {exc}")
        return

    send_message(chat_id, f"Done! Post is live on {platforms}.")
    send_post_notification(story, post_url, slide_count=len(image_paths))


# ── Message handler ────────────────────────────────────────────────────────

def _handle_message(message: dict) -> None:
    chat_id = message.get("chat", {}).get("id")
    text = message.get("text", "").strip()

    if not chat_id:
        return

    # Security gate — only authorized chat can trigger the pipeline
    if str(chat_id) != str(config.TELEGRAM_CHAT_ID):
        log.warning("Telegram: unauthorized message from chat_id=%s", chat_id)
        return

    if not text:
        send_message(chat_id, "Send a topic, news URL, or Instagram post/reel link.")
        return

    send_message(chat_id, "Got it! Processing your request...")
    log.info("Telegram: received message from chat %s: %s", chat_id, text[:80])

    story = _build_story_from_message(text, chat_id)
    if story is None:
        return

    t = threading.Thread(
        target=_run_pipeline_with_updates,
        args=(story, chat_id),
        daemon=True,
        name=f"tg-pipeline-{int(time.time())}",
    )
    t.start()


# ── Main polling loop ──────────────────────────────────────────────────────

def run_bot() -> None:
    """Long-poll Telegram for messages. Runs as a background daemon thread."""
    if not config.TELEGRAM_BOT_TOKEN:
        log.error("TELEGRAM_BOT_TOKEN not set — bot cannot start")
        return

    log.info("Telegram bot polling started")

    # Drain stale queue — don't replay messages sent while the bot was offline
    stale = _get_updates(offset=0, timeout=0)
    offset = max(u["update_id"] for u in stale) + 1 if stale else 0
    if stale:
        log.info("Telegram: drained %d stale update(s)", len(stale))

    while True:
        try:
            updates = _get_updates(offset)
            for update in updates:
                offset = update["update_id"] + 1
                if "message" in update:
                    _handle_message(update["message"])
        except KeyboardInterrupt:
            log.info("Telegram bot stopped")
            return
        except Exception as exc:
            log.warning("Telegram polling error: %s", exc)
            time.sleep(5)
