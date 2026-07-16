"""Reusable Blotato video publisher with terminal-state verification."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import requests

BASE_URL = "https://backend.blotato.com/v2"
POLL_INTERVAL_SECONDS = 15
POLL_TIMEOUT_SECONDS = 12 * 60


def required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def api_headers(api_key: str) -> dict[str, str]:
    return {"Content-Type": "application/json", "blotato-api-key": api_key}


def upload_video(api_key: str, video_path: Path) -> str:
    response = requests.post(
        f"{BASE_URL}/media/uploads",
        headers=api_headers(api_key),
        json={"filename": video_path.name},
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    with video_path.open("rb") as handle:
        upload = requests.put(
            payload["presignedUrl"],
            headers={"Content-Type": "video/mp4"},
            data=handle,
            timeout=(30, 300),
        )
    upload.raise_for_status()
    return str(payload["publicUrl"])


def build_post_body(
    *,
    account_id: str,
    platform: str,
    media_url: str,
    caption: str,
    facebook_page_id: str | None = None,
    ai_generated: bool = False,
) -> dict[str, Any]:
    target: dict[str, Any] = {"targetType": platform}
    if platform == "instagram":
        target["isReel"] = True
    elif platform == "tiktok":
        target.update(
            {
                "privacyLevel": "PUBLIC_TO_EVERYONE",
                "disabledComments": False,
                "disabledDuet": False,
                "disabledStitch": False,
                "isBrandedContent": False,
                "isYourBrand": False,
                "isAiGenerated": bool(ai_generated),
            }
        )
    elif platform == "facebook":
        if not facebook_page_id:
            raise RuntimeError("Facebook page ID is required")
        target.update({"pageId": facebook_page_id, "isReel": True})
    else:
        raise ValueError(f"Unsupported platform: {platform}")

    return {
        "post": {
            "accountId": account_id,
            "content": {
                "text": caption[:2200],
                "mediaUrls": [media_url],
                "platform": platform,
            },
            "target": target,
        }
    }


def submit_post(
    api_key: str,
    *,
    account_id: str,
    platform: str,
    media_url: str,
    caption: str,
    facebook_page_id: str | None = None,
    ai_generated: bool = False,
) -> str:
    body = build_post_body(
        account_id=account_id,
        platform=platform,
        media_url=media_url,
        caption=caption,
        facebook_page_id=facebook_page_id,
        ai_generated=ai_generated,
    )
    response = requests.post(
        f"{BASE_URL}/posts",
        headers=api_headers(api_key),
        json=body,
        timeout=60,
    )
    if not response.ok:
        raise RuntimeError(
            f"{platform} submission failed ({response.status_code}): {response.text[:500]}"
        )
    submission_id = response.json().get("postSubmissionId")
    if not submission_id:
        raise RuntimeError(f"{platform} response did not include postSubmissionId")
    return str(submission_id)


def poll_submission(api_key: str, platform: str, submission_id: str) -> dict:
    deadline = time.monotonic() + POLL_TIMEOUT_SECONDS
    last_payload: dict = {}
    while time.monotonic() < deadline:
        response = requests.get(
            f"{BASE_URL}/posts/{submission_id}",
            headers=api_headers(api_key),
            timeout=30,
        )
        response.raise_for_status()
        last_payload = response.json()
        status = str(last_payload.get("status", "")).lower()
        if status in {"published", "failed"}:
            return last_payload
        time.sleep(POLL_INTERVAL_SECONDS)
    return {
        "postSubmissionId": submission_id,
        "status": "poll-timeout",
        "lastResponse": last_payload,
    }


def verify_public_url(url: str) -> dict[str, Any]:
    if not url:
        return {"ok": False, "statusCode": None, "resolvedUrl": ""}
    try:
        response = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=30,
            allow_redirects=True,
            stream=True,
        )
        return {
            "ok": response.status_code < 400,
            "statusCode": response.status_code,
            "resolvedUrl": response.url,
        }
    except Exception as exc:
        return {"ok": False, "statusCode": None, "resolvedUrl": "", "error": str(exc)}


def publish_video_to_all(
    video_path: Path,
    caption: str,
    *,
    ai_generated: bool = False,
) -> dict:
    api_key = required_env("BLOTATO_API_KEY")
    accounts = {
        "instagram": required_env("BLOTATO_IG_ACCOUNT_ID"),
        "tiktok": required_env("BLOTATO_TT_ACCOUNT_ID"),
        "facebook": required_env("BLOTATO_FB_ACCOUNT_ID"),
    }
    facebook_page_id = required_env("BLOTATO_FB_PAGE_ID")
    media_url = upload_video(api_key, video_path)

    submissions: dict[str, str] = {}
    errors: dict[str, str] = {}
    for platform, account_id in accounts.items():
        try:
            submissions[platform] = submit_post(
                api_key,
                account_id=account_id,
                platform=platform,
                media_url=media_url,
                caption=caption,
                facebook_page_id=(
                    facebook_page_id if platform == "facebook" else None
                ),
                ai_generated=ai_generated,
            )
        except Exception as exc:
            errors[platform] = str(exc)

    final: dict[str, dict] = {}
    for platform, submission_id in submissions.items():
        try:
            payload = poll_submission(api_key, platform, submission_id)
        except Exception as exc:
            payload = {
                "postSubmissionId": submission_id,
                "status": "poll-error",
                "errorMessage": str(exc),
            }
        public_url = str(payload.get("publicUrl") or "")
        payload["urlVerification"] = verify_public_url(public_url)
        final[platform] = payload

    return {
        "mediaUrl": media_url,
        "submissionErrors": errors,
        "platforms": final,
    }


def report_is_fully_published(report: dict) -> bool:
    expected = {"instagram", "tiktok", "facebook"}
    published = {
        platform
        for platform, payload in report.get("platforms", {}).items()
        if str(payload.get("status", "")).lower() == "published"
        and bool(payload.get("urlVerification", {}).get("ok"))
    }
    return published == expected


def save_publish_report(report: dict, output_path: Path) -> None:
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
