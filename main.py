"""
Smart Content Hub – Main Orchestrator
Run manually:   python main.py
Dry run:        python main.py --dry-run
"""

import argparse
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

# Force UTF-8 on Windows so emoji in logs don't crash
# reconfigure() fails when stdout is a pipe (e.g. Task Scheduler, APScheduler import)
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import config
import modules.logger as db
from modules.news_fetcher import pick_trending_story
from modules.content_generator import generate_post
from modules.logger import is_headline_used, is_url_used, mark_headline_used, mark_topic_used
import modules.image_renderer as pil_renderer
from modules.blotato_poster import post_all_platforms
from modules.slack_notifier import send_post_notification, send_error_notification

# ── Logging ────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(config.BASE_DIR / "data" / "run.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)

_counter_file = config.BASE_DIR / "data" / "post_counter.txt"
_analytics_marker = config.BASE_DIR / "data" / "last_analytics_pull.txt"


def _load_counter() -> int:
    try:
        return int(_counter_file.read_text().strip())
    except Exception:
        return 0


def _save_counter(n: int):
    _counter_file.write_text(str(n))


def _should_pull_analytics() -> bool:
    try:
        last = datetime.fromisoformat(_analytics_marker.read_text().strip())
        return (datetime.utcnow() - last).days >= 7
    except Exception:
        return True


def _run_analytics_pull():
    try:
        from modules.analytics import pull_ig_insights
        pull_ig_insights()
        _analytics_marker.write_text(datetime.utcnow().isoformat())
    except Exception as exc:
        log.warning("Analytics pull failed: %s", exc)


# ── Pipeline ───────────────────────────────────────────────────────────────

def run(dry_run: bool = False, story: dict = None):
    """Execute one full post cycle.

    story: optional pre-built story dict (e.g. from Telegram bot).
           If None, auto-research picks the trending story.
    """
    start   = time.time()
    dry_run = dry_run or config.DRY_RUN
    tag     = "[DRY RUN] " if dry_run else ""

    log.info("=" * 60)
    log.info("%sSmart Content Hub — Post Cycle", tag)
    log.info("Time: %s", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    log.info("=" * 60)

    db.init_db()

    # 0. Weekly analytics pull (reads back IG engagement → biases topic selection)
    if _should_pull_analytics():
        _run_analytics_pull()

    # 1. Find today's hottest trending story ────────────────────────────────
    if story is not None:
        log.info("Using injected story: %s", story.get("title", "")[:60])
        # Dedup check for injected stories (Telegram bot path)
        title = story.get("title", "")
        url   = story.get("url", "")
        if is_headline_used(title):
            msg = f"Duplicate headline — already posted: {title[:60]}"
            log.warning(msg)
            return False
        if is_url_used(url):
            msg = f"Duplicate URL — already posted: {url[:80]}"
            log.warning(msg)
            return False
    else:
        log.info("Searching Google Trends for hottest topic...")
        story = pick_trending_story()
        if not story:
            msg = "No usable story found — aborting cycle"
            log.error(msg)
            send_error_notification(msg)
            return False

    log.info("Topic   : %s | Source: %s", story["topic"], story["source"])
    log.info("Headline: %s", story["title"][:80])
    if story.get("trending_keyword"):
        log.info("Trending: '%s' (~%s searches)",
                 story["trending_keyword"], story.get("trending_traffic", "?"))

    # 2. Generate AI content (Gemini) ───────────────────────────────────────
    try:
        post_data = generate_post(story)
    except Exception as exc:
        log.error("Content generation failed: %s", exc)
        send_error_notification(f"Content generation failed: {exc}", story)
        return False

    # 3. Log pending post ───────────────────────────────────────────────────
    post_id = db.log_post(
        topic=story["topic"],
        headline=story["title"],
        news_url=story["url"],
        caption=post_data["caption"],
    )

    # 4. Render carousel slides ─────────────────────────────────────────────
    ts        = datetime.now().strftime("%Y%m%d_%H%M%S")
    slide_dir = config.OUTPUT_DIR / ts
    try:
        competitor_images = []
        try:
            from modules.viral_scraper import get_competitor_images
            competitor_images = get_competitor_images(max_images=12)
            if competitor_images:
                log.info("Loaded %d competitor images for backgrounds", len(competitor_images))
        except Exception:
            pass

        log.info("Rendering slides via PIL renderer...")
        image_paths = pil_renderer.render_carousel(post_data, story, slide_dir,
                                                   competitor_images=competitor_images)

        # Save full post record alongside slides
        _save_post_record(slide_dir, story, post_data, ts)
    except Exception as exc:
        log.error("Image rendering failed: %s", exc)
        db.update_post_status(post_id, "render_failed", error_msg=str(exc))
        send_error_notification(f"Image rendering failed: {exc}", story)
        return False

    # 5. DRY RUN — show preview and stop ────────────────────────────────────
    if dry_run:
        log.info("DRY RUN — skipping Instagram upload")
        log.info("Slides saved to: %s", slide_dir)
        db.update_post_status(post_id, "dry_run")
        mark_headline_used(story["title"])
        mark_topic_used(story["topic"])
        _save_counter(_load_counter() + 1)
        _print_preview(post_data, story)
        return True

    # 6. Post to all platforms via Blotato ─────────────────────────────────
    try:
        platform_results = post_all_platforms(
            image_paths, post_data["caption"], post_data["hashtags"]
        )
        platforms_posted = list(platform_results.keys())
        log.info("Posted to: %s", ", ".join(platforms_posted))
        post_url = f"Posted to {', '.join(platforms_posted)}"
        db.update_post_status(post_id, "posted", post_url=post_url)
    except Exception as exc:
        log.error("Blotato posting failed: %s", exc)
        db.update_post_status(post_id, "post_failed", error_msg=str(exc))
        send_error_notification(f"Blotato posting failed: {exc}", story)
        return False

    # 7. Mark story as used (ensures injected stories are tracked too) ────────
    mark_headline_used(story["title"])
    mark_topic_used(story["topic"])

    # 8. Slack notification ─────────────────────────────────────────────────
    send_post_notification(story, post_url, slide_count=len(image_paths))

    _save_counter(_load_counter() + 1)
    log.info("Cycle complete in %.1fs", time.time() - start)
    return True


def _save_post_record(slide_dir: Path, story: dict, post_data: dict, ts: str):
    """Save full post info to post_info.json inside the slide output folder."""
    record = {
        "timestamp":  ts,
        "story": {
            "title":   story.get("title", ""),
            "summary": story.get("summary", ""),
            "source":  story.get("source", ""),
            "url":     story.get("url", ""),
            "topic":   story.get("topic", ""),
        },
        "hook":     post_data.get("hook", ""),
        "caption":  post_data.get("caption", ""),
        "hashtags": post_data.get("hashtags", ""),
        "slides": [
            {
                "slide":               i + 1,
                "headline":            s.get("headline", ""),
                "body":                s.get("body", ""),
                "image_search_query":  s.get("image_search_query", ""),
            }
            for i, s in enumerate(post_data.get("slides", []))
        ],
    }
    out = slide_dir / "post_info.json"
    out.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("Post record saved → %s", out)


def _print_preview(post_data: dict, story: dict):
    sep = "-" * 62
    print(f"\n{sep}")
    print(f"  STORY    : {story['title'][:70]}")
    print(f"  SOURCE   : {story['source']}")
    if story.get("trending_keyword"):
        print(f"  TRENDING : '{story['trending_keyword']}' ({story.get('trending_traffic','?')} searches)")
    print(sep)
    for i, slide in enumerate(post_data["slides"], 1):
        print(f"\n  SLIDE {i}: {slide['headline']}")
        print(f"    Text   : {slide['body'][:100]}...")
        print(f"    Unsplash: '{slide.get('image_search_query', 'N/A')}'")
    print(f"\n{sep}")
    print(f"  CAPTION  : {post_data['caption'][:250]}...")
    print(f"  HASHTAGS : {post_data['hashtags'][:100]}...")
    print(sep + "\n")


# ── Entry point ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Smart Content Hub — run one post cycle")
    parser.add_argument("--dry-run", action="store_true", help="Skip Instagram upload")
    args    = parser.parse_args()
    success = run(dry_run=args.dry_run)
    sys.exit(0 if success else 1)
