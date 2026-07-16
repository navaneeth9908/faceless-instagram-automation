"""Smart Content Hub Telegram bot.

Supported inputs:
  - Plain text topic -> fetch news and publish the existing carousel workflow.
  - News article URL -> extract the article and publish a carousel.
  - Instagram post URL -> derive a fresh carousel.
  - YouTube, Instagram Reel, TikTok, Vimeo, X, or direct video URL -> build an
    edited 9:16 preview, send it to Telegram, and wait for explicit approval.
  - ``video <url>`` -> force any yt-dlp-compatible page through video processing.

Video previews are never published automatically. The authorized Telegram user
must tap Approve before Blotato receives the media.
"""

from __future__ import annotations

import json
import logging
import re
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import requests

import config
from modules.video_jobs import (
    create_video_job,
    get_bot_offset,
    get_video_job,
    init_video_jobs,
    set_bot_offset,
    update_video_job,
)
from modules.video_pipeline import classify_source_url

log = logging.getLogger(__name__)

TELEGRAM_API = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}"
IG_POST_RE = re.compile(r"instagram\.com/p/[\w-]+", re.IGNORECASE)
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
VIDEO_FORCE_RE = re.compile(r"^\s*(?:/video|video)\s+", re.IGNORECASE)
VIDEO_WORKERS = threading.Semaphore(1)


# -- Telegram API helpers ----------------------------------------------------


def _telegram_post(method: str, **kwargs) -> dict:
    response = requests.post(
        f"{TELEGRAM_API}/{method}",
        timeout=kwargs.pop("timeout", 30),
        **kwargs,
    )
    try:
        payload = response.json()
    except Exception as exc:
        raise RuntimeError(
            f"Telegram {method} returned invalid JSON ({response.status_code})"
        ) from exc
    if not response.ok or not payload.get("ok"):
        raise RuntimeError(
            f"Telegram {method} failed ({response.status_code}): {payload.get('description', response.text[:300])}"
        )
    return payload


def send_message(chat_id: int, text: str, *, reply_markup: dict | None = None) -> dict | None:
    body: dict = {"chat_id": chat_id, "text": text[:4096]}
    if reply_markup:
        body["reply_markup"] = reply_markup
    try:
        return _telegram_post("sendMessage", json=body, timeout=20).get("result")
    except Exception as exc:
        log.warning("Telegram send_message failed: %s", exc)
        return None


def _approval_keyboard(job_id: str) -> dict:
    return {
        "inline_keyboard": [
            [
                {
                    "text": "Approve + confirm rights",
                    "callback_data": f"video:approve:{job_id}",
                },
                {
                    "text": "Reject",
                    "callback_data": f"video:reject:{job_id}",
                },
            ],
            [
                {
                    "text": "Make a different cut",
                    "callback_data": f"video:regenerate:{job_id}",
                }
            ],
        ]
    }


def send_video_preview(
    chat_id: int,
    video_path: Path,
    *,
    job_id: str,
    title: str,
    caption: str,
    hashtags: list[str],
    source_url: str,
    duration: float,
) -> dict:
    preview_caption = (
        "PREVIEW — NOT PUBLISHED\n\n"
        f"{title}\n\n"
        f"Proposed caption:\n{caption[:560]}\n\n"
        f"{' '.join(hashtags)}\n"
        f"Edited length: {duration:.1f}s\n\n"
        "Approve only if you own the footage or have permission to reuse it."
    )[:1024]
    with video_path.open("rb") as handle:
        payload = _telegram_post(
            "sendVideo",
            data={
                "chat_id": str(chat_id),
                "caption": preview_caption,
                "supports_streaming": "true",
                "reply_markup": json.dumps(_approval_keyboard(job_id)),
            },
            files={"video": (video_path.name, handle, "video/mp4")},
            timeout=180,
        )
    return payload["result"]


def _answer_callback(callback_id: str, text: str) -> None:
    try:
        _telegram_post(
            "answerCallbackQuery",
            json={"callback_query_id": callback_id, "text": text[:200]},
            timeout=15,
        )
    except Exception as exc:
        log.warning("Telegram answerCallbackQuery failed: %s", exc)


def _remove_approval_buttons(chat_id: int, message_id: int) -> None:
    try:
        _telegram_post(
            "editMessageReplyMarkup",
            json={
                "chat_id": chat_id,
                "message_id": message_id,
                "reply_markup": {"inline_keyboard": []},
            },
            timeout=15,
        )
    except Exception as exc:
        log.warning("Could not remove Telegram approval buttons: %s", exc)


def _get_updates(
    offset: int,
    timeout: int = 30,
    *,
    raise_errors: bool = False,
) -> list:
    try:
        response = requests.get(
            f"{TELEGRAM_API}/getUpdates",
            params={"offset": offset, "timeout": timeout, "limit": 100},
            timeout=timeout + 5,
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get("ok"):
            raise RuntimeError(payload.get("description") or "Telegram getUpdates failed")
        return payload.get("result", [])
    except Exception as exc:
        if raise_errors:
            raise
        log.warning("Telegram getUpdates failed: %s", exc)
        return []


def _discard_stale_updates() -> tuple[int, int]:
    """Drain every pending Telegram page before the first deployment starts."""
    offset = 0
    discarded = 0
    while True:
        batch = _get_updates(offset, timeout=0, raise_errors=True)
        if not batch:
            return offset, discarded
        next_offset = max(int(item["update_id"]) for item in batch) + 1
        if next_offset <= offset:
            raise RuntimeError("Telegram returned a non-advancing update page")
        offset = next_offset
        discarded += len(batch)


def _download_telegram_video(file_id: str, destination: Path) -> Path:
    payload = _telegram_post("getFile", json={"file_id": file_id}, timeout=30)
    file_path = payload.get("result", {}).get("file_path")
    if not file_path:
        raise RuntimeError("Telegram did not return a path for the approved video")
    response = requests.get(
        f"https://api.telegram.org/file/bot{config.TELEGRAM_BOT_TOKEN}/{file_path}",
        stream=True,
        timeout=(30, 300),
    )
    response.raise_for_status()
    with destination.open("wb") as handle:
        for chunk in response.iter_content(1024 * 1024):
            if chunk:
                handle.write(chunk)
    return destination


# -- Message classification --------------------------------------------------


def _classify_message(text: str) -> tuple[str, str]:
    """Return (kind, value), routing video sources before article extraction."""
    url_match = URL_RE.search(text)
    if url_match:
        url = url_match.group().rstrip(").,]}")
        if VIDEO_FORCE_RE.search(text):
            return ("video_url", url)
        # Preserve the established carousel behavior for /p/ posts. A video
        # published under /p/ can still be forced through clipping with
        # ``video <url>``.
        if IG_POST_RE.search(url):
            return ("ig_post", url)
        if classify_source_url(url) != "web_page":
            return ("video_url", url)
        return ("news_url", url)
    stripped = text.strip()
    if stripped:
        return ("topic", stripped)
    return ("unknown", "")


def _parse_approval_callback(data: str) -> tuple[str, str] | None:
    match = re.fullmatch(r"video:(approve|reject|regenerate):([A-Za-z0-9_-]{4,40})", data or "")
    return (match.group(1), match.group(2)) if match else None


# -- Carousel story building -------------------------------------------------


def _build_story_from_message(text: str, chat_id: int) -> dict | None:
    from modules import url_extractor
    from modules.news_fetcher import fetch_story, pick_trending_story

    kind, value = _classify_message(text)
    if kind == "unknown":
        send_message(chat_id, "Send a topic, news URL, Instagram post, or video URL.")
        return None
    if kind == "video_url":
        return None
    if kind == "topic":
        send_message(chat_id, f"Fetching news on: {value[:60]}...")
        story = fetch_story(topic=value)
        if not story:
            send_message(
                chat_id,
                f"No news found on '{value}' — using today's trending story instead.",
            )
            story = pick_trending_story()
        if not story:
            send_message(chat_id, "No story found right now. Try again later.")
            return None
        return story
    if kind == "news_url":
        send_message(chat_id, "Extracting article from URL...")
        story = url_extractor.extract_story_from_url(value)
        if not story:
            send_message(
                chat_id,
                "Could not extract that article. Try a different link or send a topic.",
            )
            return None
        return story
    if kind == "ig_post":
        send_message(chat_id, "Reading that Instagram post for a fresh carousel...")
        story = url_extractor.extract_story_from_instagram(value)
        if not story:
            send_message(
                chat_id,
                "Could not read that Instagram post. It may be private or deleted.",
            )
            return None
        return story
    return None


# -- Carousel runner ---------------------------------------------------------


def _run_pipeline_with_updates(story: dict, chat_id: int) -> None:
    import modules.image_renderer as pil_renderer
    import modules.logger as db
    from modules.blotato_poster import post_all_platforms
    from modules.content_generator import generate_post
    from modules.slack_notifier import send_post_notification

    db.init_db()
    send_message(chat_id, f"Generating carousel for: {story['title'][:60]}...")
    try:
        post_data = generate_post(story)
    except Exception as exc:
        log.error("Telegram carousel generation failed: %s", exc)
        send_message(chat_id, f"Content generation failed: {exc}")
        return

    post_id = db.log_post(
        topic=story["topic"],
        headline=story["title"],
        news_url=story.get("url", ""),
        caption=post_data["caption"],
    )
    send_message(chat_id, "Rendering slides...")
    slide_dir = config.OUTPUT_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
    try:
        image_paths = pil_renderer.render_carousel(post_data, story, slide_dir)
    except Exception as exc:
        db.update_post_status(post_id, "render_failed", error_msg=str(exc))
        send_message(chat_id, f"Slide rendering failed: {exc}")
        return

    send_message(chat_id, "Posting carousel to Instagram, TikTok, and Facebook...")
    try:
        results = post_all_platforms(
            image_paths, post_data["caption"], post_data["hashtags"]
        )
        platforms = ", ".join(results.keys())
        post_url = f"Posted to {platforms}"
        db.update_post_status(post_id, "posted", post_url=post_url)
    except Exception as exc:
        db.update_post_status(post_id, "post_failed", error_msg=str(exc))
        send_message(chat_id, f"Carousel posting failed: {exc}")
        return

    send_message(chat_id, f"Done. Carousel submitted to {platforms}.")
    send_post_notification(story, post_url, slide_count=len(image_paths))


# -- Video processing and approval ------------------------------------------


def _selection_record(package, variation: int) -> str:
    from dataclasses import asdict

    return json.dumps(
        {
            "variation": variation,
            "plan": asdict(package.plan),
            "source": package.source_metadata,
        }
    )


def _process_video_job(
    source_url: str,
    chat_id: int,
    job_id: str,
    *,
    variation: int = 0,
) -> None:
    from modules.video_pipeline import process_video_url

    with VIDEO_WORKERS:
        send_message(
            chat_id,
            "Analyzing the source, selecting complete high-retention moments, and editing a 9:16 preview...",
        )
        try:
            with tempfile.TemporaryDirectory(prefix=f"smart-content-video-{job_id}-") as temp:
                package = process_video_url(source_url, Path(temp), variation=variation)
                update_video_job(
                    config.DB_PATH,
                    job_id,
                    status="uploading_preview",
                    title=package.title,
                    caption=package.caption,
                    hashtags=" ".join(package.hashtags),
                    selection_json=_selection_record(package, variation),
                )
                result = send_video_preview(
                    chat_id,
                    package.video_path,
                    job_id=job_id,
                    title=package.title,
                    caption=package.caption,
                    hashtags=package.hashtags,
                    source_url=source_url,
                    duration=package.plan.total_duration + 1.5,
                )
                video = result.get("video") or {}
                file_id = video.get("file_id")
                if not file_id:
                    raise RuntimeError("Telegram preview response did not include video.file_id")
                update_video_job(
                    config.DB_PATH,
                    job_id,
                    status="pending_approval",
                    telegram_file_id=file_id,
                    telegram_message_id=result.get("message_id"),
                )
        except Exception as exc:
            log.exception("Video job %s failed", job_id)
            update_video_job(
                config.DB_PATH,
                job_id,
                status="processing_failed",
                error_message=str(exc),
            )
            send_message(
                chat_id,
                f"Video processing failed for job {job_id}:\n{str(exc)[:1200]}",
            )


def _queue_video(source_url: str, chat_id: int, *, variation: int = 0) -> str:
    job_id = uuid.uuid4().hex[:10]
    create_video_job(
        config.DB_PATH,
        job_id=job_id,
        source_url=source_url,
        status="processing",
    )
    thread = threading.Thread(
        target=_process_video_job,
        args=(source_url, chat_id, job_id),
        kwargs={"variation": variation},
        daemon=True,
        name=f"tg-video-{job_id}",
    )
    thread.start()
    return job_id


def _publish_approved_video(job_id: str, chat_id: int) -> None:
    from modules.video_publisher import publish_video_to_all, report_is_fully_published

    job = get_video_job(config.DB_PATH, job_id)
    if not job:
        send_message(chat_id, f"Approval job {job_id} no longer exists.")
        return
    try:
        with tempfile.TemporaryDirectory(prefix=f"smart-content-publish-{job_id}-") as temp:
            approved_video = _download_telegram_video(
                job["telegram_file_id"], Path(temp) / "approved.mp4"
            )
            post_text = f"{job['caption'].strip()}\n\n{job['hashtags'].strip()}".strip()
            report = publish_video_to_all(approved_video, post_text, ai_generated=False)
        is_complete = report_is_fully_published(report)
        update_video_job(
            config.DB_PATH,
            job_id,
            status="published" if is_complete else "publish_incomplete",
            publish_result_json=json.dumps(report),
            error_message="" if is_complete else "Not all platforms reached verified published state",
        )
        lines = ["Publishing complete." if is_complete else "Publishing needs attention."]
        for platform, payload in report.get("platforms", {}).items():
            status = payload.get("status", "unknown")
            url = payload.get("publicUrl") or "No public URL returned"
            lines.append(f"{platform}: {status}\n{url}")
        for platform, error in report.get("submissionErrors", {}).items():
            lines.append(f"{platform}: submission error — {error}")
        send_message(chat_id, "\n\n".join(lines))
    except Exception as exc:
        log.exception("Approved video publish failed for %s", job_id)
        update_video_job(
            config.DB_PATH,
            job_id,
            status="publish_failed",
            error_message=str(exc),
        )
        send_message(chat_id, f"Publishing failed for job {job_id}:\n{str(exc)[:1200]}")


def _handle_callback(callback: dict) -> None:
    callback_id = callback.get("id", "")
    parsed = _parse_approval_callback(callback.get("data", ""))
    message = callback.get("message") or {}
    chat_id = message.get("chat", {}).get("id")
    message_id = message.get("message_id")
    if not parsed or not chat_id:
        _answer_callback(callback_id, "Unknown approval action")
        return
    if str(chat_id) != str(config.TELEGRAM_CHAT_ID):
        log.warning("Unauthorized Telegram callback from chat_id=%s", chat_id)
        _answer_callback(callback_id, "Not authorized")
        return

    action, job_id = parsed
    job = get_video_job(config.DB_PATH, job_id)
    if not job:
        _answer_callback(callback_id, "This approval job has expired")
        return
    if job["status"] != "pending_approval":
        _answer_callback(callback_id, f"Job is already {job['status']}")
        return

    if action == "reject":
        update_video_job(config.DB_PATH, job_id, status="rejected")
        if message_id:
            _remove_approval_buttons(chat_id, message_id)
        _answer_callback(callback_id, "Rejected — nothing was published")
        send_message(chat_id, f"Video job {job_id} rejected. Nothing was published.")
        return

    if action == "regenerate":
        try:
            record = json.loads(job.get("selection_json") or "{}")
            variation = int(record.get("variation") or 0) + 1
        except Exception:
            variation = 1
        update_video_job(config.DB_PATH, job_id, status="superseded")
        if message_id:
            _remove_approval_buttons(chat_id, message_id)
        new_job_id = _queue_video(job["source_url"], chat_id, variation=variation)
        _answer_callback(callback_id, "Creating a different cut")
        send_message(chat_id, f"Creating a new cut as job {new_job_id}.")
        return

    update_video_job(config.DB_PATH, job_id, status="publishing")
    if message_id:
        _remove_approval_buttons(chat_id, message_id)
    _answer_callback(callback_id, "Approved — publishing now")
    send_message(
        chat_id,
        "Approved. This also confirms you have the right to reuse the footage. Publishing to all configured platforms...",
    )
    thread = threading.Thread(
        target=_publish_approved_video,
        args=(job_id, chat_id),
        daemon=True,
        name=f"tg-publish-{job_id}",
    )
    thread.start()


# -- Message handler and polling loop ----------------------------------------


def _handle_message(message: dict) -> None:
    chat_id = message.get("chat", {}).get("id")
    text = message.get("text", "").strip()
    if not chat_id:
        return
    if str(chat_id) != str(config.TELEGRAM_CHAT_ID):
        log.warning("Unauthorized Telegram message from chat_id=%s", chat_id)
        return
    if not text:
        send_message(chat_id, "Send a topic, article URL, Instagram post, or video URL.")
        return

    kind, value = _classify_message(text)
    log.info("Telegram request kind=%s from chat=%s: %s", kind, chat_id, text[:100])
    if kind == "video_url":
        job_id = _queue_video(value, chat_id)
        send_message(
            chat_id,
            f"Video job {job_id} queued. I will send the edited final preview here before anything is published.",
        )
        return

    send_message(chat_id, "Got it. Processing your carousel request...")
    story = _build_story_from_message(text, chat_id)
    if story is None:
        return
    thread = threading.Thread(
        target=_run_pipeline_with_updates,
        args=(story, chat_id),
        daemon=True,
        name=f"tg-carousel-{int(time.time())}",
    )
    thread.start()


def run_bot() -> None:
    """Long-poll Telegram and persist offsets so approvals survive restarts."""
    if not config.TELEGRAM_BOT_TOKEN:
        log.error("TELEGRAM_BOT_TOKEN not set — bot cannot start")
        return
    init_video_jobs(config.DB_PATH)
    offset = get_bot_offset(config.DB_PATH)
    if offset == 0:
        # First deployment only: drain all pending pages so historical commands
        # cannot be replayed into fresh carousel or video posts.
        offset, discarded = _discard_stale_updates()
        set_bot_offset(config.DB_PATH, offset)
        if discarded:
            log.info("Telegram: skipped %d pre-deployment update(s)", discarded)

    log.info("Telegram bot polling started at offset %d", offset)
    while True:
        try:
            updates = _get_updates(offset)
            for update in updates:
                offset = int(update["update_id"]) + 1
                set_bot_offset(config.DB_PATH, offset)
                if "callback_query" in update:
                    _handle_callback(update["callback_query"])
                elif "message" in update:
                    _handle_message(update["message"])
        except KeyboardInterrupt:
            log.info("Telegram bot stopped")
            return
        except Exception as exc:
            log.warning("Telegram polling error: %s", exc)
            time.sleep(5)
