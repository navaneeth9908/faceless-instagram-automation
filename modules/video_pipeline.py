"""Approval-first video ingestion, clipping, captioning, and vertical rendering.

The pipeline accepts YouTube, Instagram, TikTok, and direct video URLs; obtains a
timestamped transcript; asks GPT-4o to select a coherent, niche-relevant set of
complete passages; stitches those passages; and renders a Telegram-previewable
9:16 MP4. Publishing is deliberately handled elsewhere and only after approval.
"""

from __future__ import annotations

import base64
import html
import ipaddress
import json
import logging
import os
import re
import socket
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

import requests
from openai import OpenAI

import config

log = logging.getLogger(__name__)

MAX_CLIP_SECONDS = 75.0
MIN_CLIP_SECONDS = 12.0
MAX_SOURCE_SECONDS = 60 * 60
CTA_SECONDS = 1.5
# Telegram's Bot API can send larger videos than it can reliably download back
# through getFile. Keep approval previews below 20 MB so the approved file can
# be retrieved after a Railway restart.
TELEGRAM_MAX_BYTES = 19 * 1024 * 1024


@dataclass(frozen=True)
class TranscriptSegment:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class ClipRange:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass(frozen=True)
class ClipPlan:
    title: str
    caption: str
    hashtags: list[str]
    segments: list[ClipRange]
    rationale: str = ""

    @property
    def total_duration(self) -> float:
        return sum(item.duration for item in self.segments)


@dataclass(frozen=True)
class VideoPackage:
    video_path: Path
    title: str
    caption: str
    hashtags: list[str]
    plan: ClipPlan
    source_metadata: dict
    contact_sheet_path: Path | None = None

    @property
    def post_text(self) -> str:
        tags = " ".join(self.hashtags)
        return f"{self.caption.strip()}\n\n{tags}".strip()


def validate_public_source_url(url: str) -> None:
    """Reject non-HTTP and private-network targets before yt-dlp fetches them."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Video source must be a public HTTP or HTTPS URL")
    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local and private-network video URLs are not allowed")

    try:
        addresses = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addresses = {
                ipaddress.ip_address(sockaddr[0])
                for *_prefix, sockaddr in socket.getaddrinfo(
                    host,
                    parsed.port or (443 if parsed.scheme == "https" else 80),
                    type=socket.SOCK_STREAM,
                )
            }
        except (OSError, ValueError) as exc:
            raise ValueError("Video source hostname could not be resolved") from exc
    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("Local and private-network video URLs are not allowed")


def classify_source_url(url: str) -> str:
    parsed = urlparse(url.strip())
    host = parsed.netloc.lower().split(":")[0]
    path = parsed.path.lower()
    if host in {"youtu.be", "youtube.com", "www.youtube.com", "m.youtube.com"}:
        return "youtube"
    if host.endswith("instagram.com") and re.search(r"/(reel|reels|tv)/", path):
        return "instagram"
    if host.endswith("tiktok.com") or host in {"vm.tiktok.com", "vt.tiktok.com"}:
        return "tiktok"
    if host.endswith("vimeo.com") or host in {"x.com", "twitter.com", "www.x.com"}:
        return "video_page"
    if re.search(r"\.(mp4|mov|m4v|webm)(?:$|[?#])", url, flags=re.IGNORECASE):
        return "direct_video"
    return "web_page"


def _clean_title(value: object) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip().upper()
    return text[:90] or "THE PART THAT CHANGES EVERYTHING"


def sanitize_caption(caption: str, hashtags: Iterable[str]) -> tuple[str, list[str]]:
    text = str(caption or "").strip()
    # Remove only sentences containing explicit keyword/comment bait. Keeping the
    # surrounding factual and save/share sentences is important when the model
    # puts an entire caption on one line.
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    bait = re.compile(
        r"\bcomment\s+(?:[\"']?[A-Z0-9_-]+[\"']?|below)|"
        r"\breply\s+with\s+(?:the\s+)?keyword",
        flags=re.IGNORECASE,
    )
    text = " ".join(part.strip() for part in parts if part.strip() and not bait.search(part))
    text = re.sub(r"\s{2,}", " ", text).strip()

    cleaned: list[str] = []
    for raw in hashtags:
        tag = str(raw or "").strip()
        if not tag:
            continue
        if not tag.startswith("#"):
            tag = "#" + tag
        tag = "#" + re.sub(r"[^A-Za-z0-9_]", "", tag[1:])
        if len(tag) <= 1 or tag.lower() in {t.lower() for t in cleaned}:
            continue
        cleaned.append(tag)
        if len(cleaned) == 5:
            break
    return text, cleaned


def validate_and_normalize_plan(payload: dict, source_duration: float) -> ClipPlan:
    if source_duration <= 0:
        raise ValueError("Source duration must be positive")
    raw_segments = payload.get("segments")
    if not isinstance(raw_segments, list) or not raw_segments:
        raise ValueError("Clip plan must contain at least one segment")
    if len(raw_segments) > 6:
        raise ValueError("Clip plan contains too many segments")

    segments: list[ClipRange] = []
    for item in raw_segments:
        try:
            start = max(0.0, float(item["start"]))
            end = min(float(source_duration), float(item["end"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Invalid clip segment: {item!r}") from exc
        if end - start < 1.0:
            raise ValueError("Every clip segment must be at least one second")
        segments.append(ClipRange(round(start, 3), round(end, 3)))

    segments.sort(key=lambda item: item.start)
    for previous, current in zip(segments, segments[1:]):
        if current.start < previous.end:
            raise ValueError("Clip segments overlap")

    total = sum(item.duration for item in segments)
    if total > MAX_CLIP_SECONDS:
        raise ValueError(f"Clip exceeds {MAX_CLIP_SECONDS:.0f} seconds")
    if total < MIN_CLIP_SECONDS and source_duration >= MIN_CLIP_SECONDS:
        raise ValueError(f"Clip is shorter than {MIN_CLIP_SECONDS:.0f} seconds")

    caption, hashtags = sanitize_caption(
        str(payload.get("caption") or ""), payload.get("hashtags") or []
    )
    if not caption:
        caption = "A concise breakdown of the most important moment in this story."
    if not hashtags:
        hashtags = ["#Technology", "#Explained", "#SmartContentHub"]

    return ClipPlan(
        title=_clean_title(payload.get("title")),
        caption=caption,
        hashtags=hashtags,
        segments=segments,
        rationale=str(payload.get("rationale") or "").strip(),
    )


def snap_plan_to_transcript_boundaries(
    payload: dict,
    transcript: Iterable[TranscriptSegment],
) -> dict:
    """Snap AI-selected cuts to speech-cue boundaries.

    Models occasionally return a timestamp a few tenths inside a cue. Snapping
    starts to cue starts and ends to cue ends prevents the renderer from cutting
    off the first or final words of a sentence.
    """
    cues = list(transcript)
    raw_ranges = payload.get("segments")
    if not cues or not isinstance(raw_ranges, list):
        return payload
    snapped_ranges: list[dict[str, float]] = []
    for item in raw_ranges:
        try:
            requested_start = float(item["start"])
            requested_end = float(item["end"])
        except (KeyError, TypeError, ValueError):
            snapped_ranges.append(item)
            continue
        start = min((cue.start for cue in cues), key=lambda value: abs(value - requested_start))
        end = min((cue.end for cue in cues), key=lambda value: abs(value - requested_end))
        snapped_ranges.append({"start": round(start, 3), "end": round(end, 3)})
    return {**payload, "segments": snapped_ranges}


def build_clip_transcript(
    transcript: Iterable[TranscriptSegment],
    ranges: Iterable[ClipRange],
) -> list[TranscriptSegment]:
    source_segments = sorted(transcript, key=lambda item: item.start)
    result: list[TranscriptSegment] = []
    cursor = 0.0
    for clip_range in ranges:
        for segment in source_segments:
            if segment.end <= clip_range.start or segment.start >= clip_range.end:
                continue
            start = cursor + max(segment.start, clip_range.start) - clip_range.start
            end = cursor + min(segment.end, clip_range.end) - clip_range.start
            text = re.sub(r"\s+", " ", segment.text).strip()
            if text and end - start >= 0.2:
                result.append(
                    TranscriptSegment(round(start, 3), round(end, 3), text)
                )
        cursor += clip_range.duration

    # Rolling captions often overlap. End each cue before the next begins.
    normalized: list[TranscriptSegment] = []
    for index, item in enumerate(result):
        next_start = result[index + 1].start if index + 1 < len(result) else item.end
        end = min(item.end, next_start) if next_start > item.start else item.end
        if end - item.start >= 0.2:
            normalized.append(TranscriptSegment(item.start, round(end, 3), item.text))
    return normalized


def _ass_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    whole = int(seconds % 60)
    centiseconds = int(round((seconds - int(seconds)) * 100))
    if centiseconds == 100:
        whole += 1
        centiseconds = 0
    return f"{hours}:{minutes:02d}:{whole:02d}.{centiseconds:02d}"


def _ass_escape(text: str) -> str:
    text = html.unescape(str(text or ""))
    text = text.replace("\\", r"\\").replace("{", "(").replace("}", ")")
    return re.sub(r"\s+", " ", text).strip()


def _wrap_title(title: str, max_chars: int = 23, max_lines: int = 3) -> str:
    words = _clean_title(title).split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and len(candidate) > max_chars and len(lines) < max_lines - 1:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return r"\N".join(lines[:max_lines])


def build_social_ass(
    output_path: Path,
    *,
    title: str,
    transcript: Iterable[TranscriptSegment],
    clip_duration: float,
    include_captions: bool,
    include_title: bool = True,
) -> None:
    final_duration = clip_duration + CTA_SECONDS
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Brand,DejaVu Sans,30,&H00FFFFFF,&H000000FF,&H00101010,&H90000000,1,0,0,0,100,100,1,0,3,2,0,8,40,40,190,1",
        "Style: Hook,DejaVu Sans,70,&H00FFFFFF,&H000000FF,&H00000000,&H98000000,1,0,0,0,100,100,0,0,3,4,1,8,55,55,260,1",
        "Style: Caption,DejaVu Sans,58,&H00FFFFFF,&H000000FF,&H00000000,&HA0000000,1,0,0,0,100,100,0,0,3,4,1,2,70,70,290,1",
        "Style: CTA,DejaVu Sans,62,&H00FFFFFF,&H000000FF,&H00000000,&HC0000000,1,0,0,0,100,100,0,0,3,4,1,5,80,80,300,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        f"Dialogue: 0,{_ass_time(0)},{_ass_time(final_duration)},Brand,,0,0,0,,SMART CONTENT HUB  •  @smart.contenthub",
    ]
    if include_title:
        lines.append(
            f"Dialogue: 1,{_ass_time(0)},{_ass_time(min(4.2, clip_duration))},Hook,,0,0,0,,{_wrap_title(title)}"
        )

    if include_captions:
        for item in transcript:
            if item.start >= clip_duration:
                continue
            text = _ass_escape(item.text)
            if text:
                lines.append(
                    f"Dialogue: 2,{_ass_time(item.start)},{_ass_time(min(item.end, clip_duration))},Caption,,0,0,0,,{text}"
                )

    cta_start = max(0.0, clip_duration)
    lines.append(
        f"Dialogue: 3,{_ass_time(cta_start)},{_ass_time(final_duration)},CTA,,0,0,0,,Follow @smart.contenthub\\NAI • TECH\\NSTARTUPS • SCIENCE"
    )
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


def _run(command: list[str], *, cwd: Path | None = None, timeout: int = 900) -> str:
    log.debug("Running: %s", " ".join(command))
    result = subprocess.run(
        command,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Command failed ({result.returncode}): {' '.join(command[:4])}\n"
            f"{result.stderr[-3000:]}"
        )
    return result.stdout


def probe_media(video_path: Path) -> dict:
    raw = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=index,codec_name,codec_type,width,height,pix_fmt",
            "-of",
            "json",
            str(video_path),
        ],
        timeout=60,
    )
    payload = json.loads(raw)
    payload["duration"] = float(payload.get("format", {}).get("duration") or 0)
    payload["has_audio"] = any(
        item.get("codec_type") == "audio" for item in payload.get("streams", [])
    )
    video_stream = next(
        (item for item in payload.get("streams", []) if item.get("codec_type") == "video"),
        {},
    )
    payload["width"] = int(video_stream.get("width") or 0)
    payload["height"] = int(video_stream.get("height") or 0)
    return payload


def _download_instagram_via_apify(source_url: str, work_dir: Path) -> tuple[Path, dict]:
    token = (
        os.getenv("APIFY_API_KEY", "").strip()
        or os.getenv("Apify_API_Key", "").strip()
        or getattr(config, "APIFY_API_KEY", "")
    )
    if not token:
        raise RuntimeError("Instagram download failed and APIFY_API_KEY is unavailable")
    response = requests.post(
        "https://api.apify.com/v2/acts/apify~instagram-scraper/run-sync-get-dataset-items",
        params={"token": token, "timeout": 180},
        json={
            "directUrls": [source_url],
            "resultsType": "posts",
            "resultsLimit": 1,
            "proxy": {"useApifyProxy": True},
        },
        timeout=210,
    )
    response.raise_for_status()
    items = response.json()
    item = next((row for row in items if row.get("videoUrl")), None)
    if not item:
        raise RuntimeError("Apify could not retrieve a public video from that Instagram URL")
    destination = work_dir / "source.mp4"
    with requests.get(item["videoUrl"], stream=True, timeout=(30, 300)) as media:
        media.raise_for_status()
        with destination.open("wb") as handle:
            for chunk in media.iter_content(1024 * 1024):
                if chunk:
                    handle.write(chunk)
    return destination, {
        "title": (item.get("caption") or "Instagram video")[:160],
        "duration": item.get("videoDuration") or 0,
        "uploader": item.get("ownerUsername") or "Instagram",
        "webpage_url": source_url,
        "source_type": "instagram",
    }


def download_source(source_url: str, work_dir: Path) -> tuple[Path, dict]:
    validate_public_source_url(source_url)
    work_dir.mkdir(parents=True, exist_ok=True)
    source_type = classify_source_url(source_url)
    try:
        from yt_dlp import YoutubeDL

        options = {
            "outtmpl": str(work_dir / "source.%(ext)s"),
            "format": (
                "bv*[height<=720]+ba/b[height<=720]/best"
                if source_type in {"youtube", "vimeo", "web_page"}
                else "bv*[height<=1080]+ba/b[height<=1080]/best"
            ),
            "merge_output_format": "mp4",
            "noplaylist": True,
            "max_filesize": 750 * 1024 * 1024,
            "quiet": True,
            "no_warnings": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["en", "en-US", "en-orig"],
            "subtitlesformat": "json3",
        }
        with YoutubeDL(options) as downloader:
            info = downloader.extract_info(source_url, download=True)
        candidates = [
            path
            for path in work_dir.glob("source.*")
            if path.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}
        ]
        if not candidates:
            raise RuntimeError("yt-dlp completed without producing a video file")
        video_path = max(candidates, key=lambda path: path.stat().st_size)
        metadata = {
            "title": info.get("title") or "Source video",
            "duration": info.get("duration") or 0,
            "uploader": info.get("uploader") or info.get("channel") or "",
            "webpage_url": info.get("webpage_url") or source_url,
            "source_type": source_type,
        }
        return video_path, metadata
    except Exception as exc:
        if classify_source_url(source_url) == "instagram":
            log.warning("yt-dlp Instagram download failed; trying Apify: %s", exc)
            return _download_instagram_via_apify(source_url, work_dir)
        raise RuntimeError(f"Could not download source video: {exc}") from exc


def _parse_json3(path: Path) -> list[TranscriptSegment]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    result: list[TranscriptSegment] = []
    for event in payload.get("events", []):
        start = float(event.get("tStartMs") or 0) / 1000
        duration = float(event.get("dDurationMs") or 0) / 1000
        text = "".join(
            segment.get("utf8", "") for segment in event.get("segs", [])
        )
        text = re.sub(r"\s+", " ", html.unescape(text)).strip()
        if text and text not in {"[Music]", "♪"} and duration > 0:
            result.append(TranscriptSegment(start, start + duration, text))
    return result


def _transcribe_with_openai(video_path: Path, work_dir: Path) -> list[TranscriptSegment]:
    if not config.OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is required when source subtitles are unavailable")
    audio_path = work_dir / "transcription.mp3"
    _run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-b:a",
            "64k",
            str(audio_path),
        ]
    )
    if audio_path.stat().st_size > 24 * 1024 * 1024:
        raise RuntimeError("Source audio is too long for transcription; send a shorter video")

    client = OpenAI(api_key=config.OPENAI_API_KEY)
    with audio_path.open("rb") as handle:
        response = client.audio.transcriptions.create(
            model="whisper-1",
            file=handle,
            response_format="verbose_json",
            timestamp_granularities=["segment"],
        )
    raw_segments = getattr(response, "segments", None) or []
    result: list[TranscriptSegment] = []
    for item in raw_segments:
        start = float(getattr(item, "start", 0) if not isinstance(item, dict) else item.get("start", 0))
        end = float(getattr(item, "end", 0) if not isinstance(item, dict) else item.get("end", 0))
        text = str(getattr(item, "text", "") if not isinstance(item, dict) else item.get("text", "")).strip()
        if text and end > start:
            result.append(TranscriptSegment(start, end, text))
    if not result:
        raise RuntimeError("Transcription returned no timestamped speech")
    return result


def obtain_transcript(video_path: Path, work_dir: Path) -> list[TranscriptSegment]:
    subtitle_paths = sorted(work_dir.glob("source*.json3"))
    for path in subtitle_paths:
        try:
            result = _parse_json3(path)
            if result:
                return result
        except Exception as exc:
            log.warning("Could not parse subtitle file %s: %s", path.name, exc)
    return _transcribe_with_openai(video_path, work_dir)


def _fallback_plan(
    transcript: list[TranscriptSegment], source_duration: float, metadata: dict
) -> ClipPlan:
    if transcript:
        start_index = next(
            (
                index
                for index, item in enumerate(transcript)
                if re.search(r"\d|AI|rocket|technology|startup|science|because|why", item.text, re.I)
            ),
            0,
        )
        chosen: list[TranscriptSegment] = []
        for item in transcript[start_index:]:
            if chosen and item.end - chosen[0].start > 48:
                break
            chosen.append(item)
        if not chosen:
            chosen = transcript[:1]
        start = chosen[0].start
        end = min(source_duration, chosen[-1].end)
    else:
        start, end = 0.0, min(source_duration, 45.0)
    payload = {
        "title": metadata.get("title") or "THE MOST IMPORTANT MOMENT",
        "caption": "A concise breakdown of the key moment and why it matters. Save and share this explainer.",
        "hashtags": ["#Technology", "#Explained", "#SmartContentHub"],
        "segments": [{"start": start, "end": end}],
        "rationale": "Deterministic fallback selection",
    }
    return validate_and_normalize_plan(payload, source_duration)


def select_clip_plan(
    transcript: list[TranscriptSegment],
    source_duration: float,
    metadata: dict,
    *,
    variation: int = 0,
) -> ClipPlan:
    if not transcript or not config.OPENAI_API_KEY:
        return _fallback_plan(transcript, source_duration, metadata)

    transcript_lines = "\n".join(
        f"[{item.start:.2f}-{item.end:.2f}] {item.text}" for item in transcript
    )
    transcript_lines = transcript_lines[:100_000]
    prompt = f"""
You are the senior short-form editor for Smart Content Hub, an Instagram brand about AI,
big tech, startups, engineering, space, and future science. Select a self-contained Reel
from the timestamped transcript below.

SOURCE TITLE: {metadata.get('title', '')}
SOURCE CREATOR: {metadata.get('uploader', '')}
SOURCE DURATION: {source_duration:.1f} seconds
VARIATION: {variation}

Editing requirements:
- Return 1-5 chronological source ranges totaling 25-60 seconds (never over 75).
- Start on a complete, instantly understandable claim; no greetings or slow setup.
- End on a complete payoff sentence. NEVER cut off mid-sentence.
- Discontinuous ranges may be stitched only when the meaning remains truthful and coherent.
- Prioritize specific numbers, mechanisms, consequences, or surprising explanations.
- Stay within AI, technology, startups, engineering, space, or science. If the source is
  outside that niche, select the closest educational mechanism and say so in rationale.
- Title: 4-8 words, accurate, concrete, scroll-stopping, no clickbait.
- Caption: searchable factual hook + 2-4 short useful sentences + a natural save/share line
  + Follow @smart.contenthub. Never ask for comments, keywords, replies, or DMs.
- Hashtags: exactly 3-5 highly relevant tags.
- Use timestamps that appear in the transcript and preserve chronological order.

Return only JSON:
{{
  "title": "...",
  "caption": "...",
  "hashtags": ["#..."],
  "segments": [{{"start": 0.0, "end": 0.0}}],
  "rationale": "..."
}}

TRANSCRIPT:
{transcript_lines}
""".strip()
    try:
        response = OpenAI(api_key=config.OPENAI_API_KEY).chat.completions.create(
            model=config.OPENAI_TEXT_MODEL,
            response_format={"type": "json_object"},
            temperature=0.65,
            messages=[{"role": "user", "content": prompt}],
        )
        payload = json.loads(response.choices[0].message.content or "{}")
        payload = snap_plan_to_transcript_boundaries(payload, transcript)
        return validate_and_normalize_plan(payload, source_duration)
    except Exception as exc:
        log.warning("AI clip selection failed; using fallback: %s", exc)
        return _fallback_plan(transcript, source_duration, metadata)


def detect_existing_text_overlays(
    video_path: Path, work_dir: Path, duration: float
) -> dict[str, object]:
    default = {"has_burned_captions": False, "has_large_title": False, "reason": ""}
    if not config.OPENAI_API_KEY or duration <= 0:
        return default
    frames: list[Path] = []
    for index, fraction in enumerate((0.2, 0.5, 0.8)):
        frame = work_dir / f"overlay_probe_{index}.jpg"
        try:
            _run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-ss",
                    f"{duration * fraction:.3f}",
                    "-i",
                    str(video_path),
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale=480:-2",
                    str(frame),
                ],
                timeout=60,
            )
            if frame.exists():
                frames.append(frame)
        except Exception:
            pass
    if not frames:
        return default

    content: list[dict] = [
        {
            "type": "text",
            "text": (
                "Inspect these frames from one social video. Return JSON with booleans "
                "has_burned_captions (repeated spoken subtitles already embedded near the lower "
                "area), has_large_title (persistent/editorial headline already embedded), and "
                "a short reason. Do not count logos or incidental signs."
            ),
        }
    ]
    for frame in frames:
        encoded = base64.b64encode(frame.read_bytes()).decode("ascii")
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{encoded}", "detail": "low"},
            }
        )
    try:
        response = OpenAI(api_key=config.OPENAI_API_KEY).chat.completions.create(
            model=config.OPENAI_TEXT_MODEL,
            response_format={"type": "json_object"},
            temperature=0,
            messages=[{"role": "user", "content": content}],
        )
        payload = json.loads(response.choices[0].message.content or "{}")
        return {
            "has_burned_captions": bool(payload.get("has_burned_captions")),
            "has_large_title": bool(payload.get("has_large_title")),
            "reason": str(payload.get("reason") or ""),
        }
    except Exception as exc:
        log.warning("Existing-caption detection failed: %s", exc)
        return default


def _ffmpeg_filter(
    plan: ClipPlan,
    has_audio: bool,
    ass_filename: str,
    portrait_source: bool = False,
) -> str:
    parts: list[str] = []
    concat_inputs: list[str] = []
    audio_input = "0:a" if has_audio else "1:a"
    for index, clip_range in enumerate(plan.segments):
        parts.append(
            f"[0:v]trim=start={clip_range.start}:end={clip_range.end},"
            f"setpts=PTS-STARTPTS[v{index}]"
        )
        parts.append(
            f"[{audio_input}]atrim=start={clip_range.start}:end={clip_range.end},"
            f"asetpts=PTS-STARTPTS[a{index}]"
        )
        concat_inputs.append(f"[v{index}][a{index}]")
    parts.append(
        "".join(concat_inputs)
        + f"concat=n={len(plan.segments)}:v=1:a=1[cv][ca]"
    )
    if portrait_source:
        parts.append(
            "[cv]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920[portrait]"
        )
    else:
        parts.extend(
            [
                "[cv]split=2[bg][fg]",
                "[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920,gblur=sigma=24,eq=brightness=-0.20:saturation=0.82[bg2]",
                "[fg]scale=1080:1500:force_original_aspect_ratio=decrease[fg2]",
                "[bg2][fg2]overlay=(W-w)/2:(H-h)/2[portrait]",
            ]
        )
    parts.extend(
        [
            f"[portrait]tpad=stop_mode=clone:stop_duration={CTA_SECONDS},"
            f"drawbox=x=0:y=0:w=iw:h=ih:color=black@0.62:t=fill:enable='gte(t,{plan.total_duration})',"
            f"ass='{ass_filename}'[vout]",
            f"[ca]loudnorm=I=-16:TP=-1.5:LRA=11,apad=pad_dur={CTA_SECONDS},"
            f"atrim=duration={plan.total_duration + CTA_SECONDS}[aout]",
        ]
    )
    return ";".join(parts)


def render_vertical_clip(
    source_path: Path,
    plan: ClipPlan,
    transcript: list[TranscriptSegment],
    output_path: Path,
    *,
    include_captions: bool,
    include_title: bool = True,
) -> dict:
    source_path = source_path.resolve()
    output_path = output_path.resolve()
    work_dir = output_path.parent
    work_dir.mkdir(parents=True, exist_ok=True)
    info = probe_media(source_path)
    mapped = build_clip_transcript(transcript, plan.segments)
    ass_path = work_dir / "captions.ass"
    build_social_ass(
        ass_path,
        title=plan.title,
        transcript=mapped,
        clip_duration=plan.total_duration,
        include_captions=include_captions,
        include_title=include_title,
    )
    command = ["ffmpeg", "-y", "-v", "error", "-i", str(source_path)]
    if not info["has_audio"]:
        command.extend(
            [
                "-f",
                "lavfi",
                "-t",
                f"{info['duration']:.3f}",
                "-i",
                "anullsrc=channel_layout=stereo:sample_rate=44100",
            ]
        )
    command.extend(
        [
            "-filter_complex",
            _ffmpeg_filter(
                plan,
                info["has_audio"],
                ass_path.name,
                portrait_source=bool(
                    info["width"] and info["height"] / info["width"] >= 1.45
                ),
            ),
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "23",
            "-maxrate",
            "5M",
            "-bufsize",
            "10M",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )
    _run(command, cwd=work_dir, timeout=1200)
    result = probe_media(output_path)
    expected = plan.total_duration + CTA_SECONDS
    if result["width"] != 1080 or result["height"] != 1920:
        raise RuntimeError(f"Rendered video is not 1080x1920: {result}")
    if abs(result["duration"] - expected) > 1.0:
        raise RuntimeError(
            f"Rendered duration {result['duration']:.2f}s does not match expected {expected:.2f}s"
        )
    if output_path.stat().st_size > TELEGRAM_MAX_BYTES:
        compressed = work_dir / "final_telegram.mp4"
        _run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(output_path),
                "-vf",
                "scale=720:1280",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "26",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "96k",
                "-movflags",
                "+faststart",
                str(compressed),
            ],
            timeout=1200,
        )
        compressed.replace(output_path)
        result = probe_media(output_path)
        if output_path.stat().st_size > TELEGRAM_MAX_BYTES:
            raise RuntimeError(
                "Rendered preview is still above Telegram's reliable 20 MB approval limit"
            )
    return result


def make_contact_sheet(video_path: Path, output_path: Path) -> Path:
    _run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(video_path),
            "-vf",
            "fps=1/8,scale=270:480,tile=3x3:padding=4:margin=4",
            "-frames:v",
            "1",
            str(output_path),
        ],
        timeout=120,
    )
    return output_path


def process_video_url(
    source_url: str,
    work_dir: Path,
    *,
    variation: int = 0,
) -> VideoPackage:
    work_dir.mkdir(parents=True, exist_ok=True)
    source_path, metadata = download_source(source_url, work_dir)
    source_info = probe_media(source_path)
    if source_info["duration"] <= 0:
        raise RuntimeError("Downloaded source has no measurable video duration")
    if source_info["duration"] > MAX_SOURCE_SECONDS:
        raise RuntimeError(
            "Source is longer than the current 60-minute processing limit; send a shorter source or timestamped excerpt"
        )
    metadata.update(
        {
            "duration": source_info["duration"],
            "width": source_info["width"],
            "height": source_info["height"],
            "source_type": classify_source_url(source_url),
        }
    )
    transcript = obtain_transcript(source_path, work_dir)
    plan = select_clip_plan(
        transcript, source_info["duration"], metadata, variation=variation
    )
    overlay_info = detect_existing_text_overlays(
        source_path, work_dir, source_info["duration"]
    )
    metadata["overlay_detection"] = overlay_info

    final_path = work_dir / "final_preview.mp4"
    render_info = render_vertical_clip(
        source_path,
        plan,
        transcript,
        final_path,
        include_captions=not bool(overlay_info.get("has_burned_captions")),
        include_title=not bool(overlay_info.get("has_large_title")),
    )
    metadata["render"] = render_info
    contact_sheet = make_contact_sheet(final_path, work_dir / "contact_sheet.jpg")
    (work_dir / "video_package.json").write_text(
        json.dumps(
            {
                "source": metadata,
                "plan": {
                    **asdict(plan),
                    "total_duration": plan.total_duration,
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return VideoPackage(
        video_path=final_path,
        title=plan.title,
        caption=plan.caption,
        hashtags=plan.hashtags,
        plan=plan,
        source_metadata=metadata,
        contact_sheet_path=contact_sheet,
    )
