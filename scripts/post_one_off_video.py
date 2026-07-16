"""Publish one video to Instagram, TikTok, and Facebook through Blotato.

Designed for a manual GitHub Actions workflow. Downloads a source MP4, copies it
into Blotato's media storage, submits one post per platform, and polls each
submission until Blotato reports published or failed.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

BASE_URL = "https://backend.blotato.com/v2"
POLL_INTERVAL_SECONDS = 15
POLL_TIMEOUT_SECONDS = 12 * 60


def required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def api_headers(api_key: str) -> dict[str, str]:
    return {"Content-Type": "application/json", "blotato-api-key": api_key}


def download_video(source_url: str, destination: Path) -> None:
    session = requests.Session()
    url = source_url
    for attempt in range(2):
        with session.get(url, stream=True, timeout=(30, 300)) as response:
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            if "video" in content_type or "octet-stream" in content_type:
                with destination.open("wb") as handle:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            handle.write(chunk)
                break

            if "html" in content_type and attempt == 0:
                page = response.text
                match = re.search(
                    r'<a[^>]+class=["\']download["\'][^>]+href=["\']([^"\']+)',
                    page,
                    flags=re.IGNORECASE,
                )
                if not match:
                    raise RuntimeError("HTML source page did not contain a download link")
                url = urljoin(response.url, html.unescape(match.group(1)))
                print("Resolved source page to its direct video download")
                continue

            raise RuntimeError(
                f"Source URL did not return video content: {content_type!r}"
            )
    else:
        raise RuntimeError("Could not resolve the source video URL")

    if not destination.exists() or destination.stat().st_size < 100_000:
        raise RuntimeError("Downloaded video is unexpectedly small")
    print(f"Downloaded source video ({destination.stat().st_size} bytes)")


def upload_to_blotato(api_key: str, video_path: Path) -> str:
    response = requests.post(
        f"{BASE_URL}/media/uploads",
        headers=api_headers(api_key),
        json={"filename": video_path.name},
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    presigned_url = payload["presignedUrl"]
    public_url = payload["publicUrl"]

    with video_path.open("rb") as handle:
        upload = requests.put(
            presigned_url,
            headers={"Content-Type": "video/mp4"},
            data=handle,
            timeout=(30, 300),
        )
    upload.raise_for_status()
    print("Uploaded video to Blotato media storage")
    return public_url


def submit_post(
    api_key: str,
    account_id: str,
    platform: str,
    media_url: str,
    caption: str,
    facebook_page_id: str | None = None,
) -> str:
    target: dict[str, object] = {"targetType": platform}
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
                "isAiGenerated": False,
            }
        )
    elif platform == "facebook":
        if not facebook_page_id:
            raise RuntimeError("Facebook page ID is required")
        target["pageId"] = facebook_page_id
        target["isReel"] = True

    body = {
        "post": {
            "accountId": account_id,
            "content": {
                "text": caption,
                "mediaUrls": [media_url],
                "platform": platform,
            },
            "target": target,
        }
    }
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
    print(f"{platform}: submitted as {submission_id}")
    return submission_id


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
        print(f"{platform}: {status or 'unknown'}")
        if status in {"published", "failed"}:
            return last_payload
        time.sleep(POLL_INTERVAL_SECONDS)
    return {
        "postSubmissionId": submission_id,
        "status": "poll-timeout",
        "lastResponse": last_payload,
    }


def main() -> int:
    api_key = required("BLOTATO_API_KEY")
    source_url = required("VIDEO_SOURCE_URL")
    caption = required("POST_CAPTION")
    accounts = {
        "instagram": required("BLOTATO_IG_ACCOUNT_ID"),
        "tiktok": required("BLOTATO_TT_ACCOUNT_ID"),
        "facebook": required("BLOTATO_FB_ACCOUNT_ID"),
    }
    facebook_page_id = required("BLOTATO_FB_PAGE_ID")

    source_name = Path(urlparse(source_url).path).name or "social-video.mp4"
    if not source_name.lower().endswith(".mp4"):
        source_name += ".mp4"

    with tempfile.TemporaryDirectory() as temp_dir:
        video_path = Path(temp_dir) / source_name
        download_video(source_url, video_path)
        media_url = upload_to_blotato(api_key, video_path)

    submissions: dict[str, str] = {}
    submission_errors: dict[str, str] = {}
    for platform, account_id in accounts.items():
        try:
            submissions[platform] = submit_post(
                api_key,
                account_id,
                platform,
                media_url,
                caption,
                facebook_page_id if platform == "facebook" else None,
            )
        except Exception as exc:  # continue so one platform cannot hide the others
            submission_errors[platform] = str(exc)
            print(f"{platform}: submission error: {exc}", file=sys.stderr)

    final: dict[str, dict] = {}
    for platform, submission_id in submissions.items():
        try:
            final[platform] = poll_submission(api_key, platform, submission_id)
        except Exception as exc:
            final[platform] = {
                "postSubmissionId": submission_id,
                "status": "poll-error",
                "errorMessage": str(exc),
            }

    report = {
        "mediaUrl": media_url,
        "submissionErrors": submission_errors,
        "platforms": final,
    }
    Path("one_off_post_result.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print("FINAL_RESULT=" + json.dumps(report, separators=(",", ":")))

    expected = set(accounts)
    published = {
        platform
        for platform, payload in final.items()
        if str(payload.get("status", "")).lower() == "published"
    }
    if published != expected:
        print(
            f"Not all platforms published. Published={sorted(published)} expected={sorted(expected)}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
