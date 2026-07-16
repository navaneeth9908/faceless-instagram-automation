"""Tests for approval-first social video processing helpers."""

from pathlib import Path
from types import SimpleNamespace

import pytest
import modules.video_pipeline as video_pipeline

from modules.video_pipeline import (
    TranscriptSegment,
    build_clip_transcript,
    build_social_ass,
    classify_source_url,
    sanitize_caption,
    snap_plan_to_transcript_boundaries,
    select_clip_plan,
    process_video_url,
    validate_public_source_url,
    validate_and_normalize_plan,
    _ffmpeg_filter,
)


def test_classify_source_url_supports_youtube_instagram_and_direct_video():
    assert classify_source_url("https://youtu.be/abc123") == "youtube"
    assert classify_source_url("https://www.youtube.com/watch?v=abc123") == "youtube"
    assert classify_source_url("https://www.instagram.com/reel/ABC123/") == "instagram"
    assert classify_source_url("https://cdn.example.com/video/demo.mp4") == "direct_video"
    assert classify_source_url("https://example.com/article") == "web_page"


def test_public_source_validation_rejects_local_and_private_networks():
    for url in (
        "http://localhost/video.mp4",
        "http://127.0.0.1/video.mp4",
        "http://10.1.2.3/video.mp4",
        "http://169.254.169.254/latest/meta-data",
        "file:///etc/passwd",
    ):
        with pytest.raises(ValueError):
            validate_public_source_url(url)


def test_plan_normalization_orders_ranges_and_rejects_overlap():
    payload = {
        "title": "WHY ROCKET PADS NEED WATER",
        "caption": "SpaceX uses water to absorb extreme launch energy.",
        "hashtags": ["#SpaceX", "#Starship", "#Engineering"],
        "segments": [
            {"start": 30.0, "end": 42.0},
            {"start": 5.0, "end": 18.0},
        ],
    }

    plan = validate_and_normalize_plan(payload, source_duration=60.0)

    assert [(item.start, item.end) for item in plan.segments] == [(5.0, 18.0), (30.0, 42.0)]
    assert plan.total_duration == pytest.approx(25.0)

    payload["segments"] = [
        {"start": 5.0, "end": 20.0},
        {"start": 18.0, "end": 30.0},
    ]
    with pytest.raises(ValueError, match="overlap"):
        validate_and_normalize_plan(payload, source_duration=60.0)


def test_build_clip_transcript_maps_discontinuous_source_ranges_to_stitched_time():
    transcript = [
        TranscriptSegment(5.0, 9.0, "First useful sentence."),
        TranscriptSegment(9.0, 13.0, "The explanation continues."),
        TranscriptSegment(30.0, 35.0, "Here is the payoff."),
    ]
    payload = {
        "title": "A CLEAR PAYOFF",
        "caption": "Useful explanation.",
        "hashtags": ["#Technology", "#Explained", "#Science"],
        "segments": [
            {"start": 5.0, "end": 13.0},
            {"start": 30.0, "end": 35.0},
        ],
    }
    plan = validate_and_normalize_plan(payload, source_duration=40.0)

    mapped = build_clip_transcript(transcript, plan.segments)

    assert [(s.start, s.end, s.text) for s in mapped] == [
        (0.0, 4.0, "First useful sentence."),
        (4.0, 8.0, "The explanation continues."),
        (8.0, 13.0, "Here is the payoff."),
    ]


def test_ai_plan_is_snapped_to_complete_transcript_cues():
    transcript = [
        TranscriptSegment(5.0, 9.0, "A complete opening sentence."),
        TranscriptSegment(9.0, 13.0, "A complete payoff sentence."),
        TranscriptSegment(20.0, 26.0, "Another complete thought."),
    ]
    payload = {
        "title": "COMPLETE THOUGHTS",
        "caption": "Useful caption.",
        "hashtags": ["#AI", "#Tech", "#Science"],
        "segments": [
            {"start": 5.4, "end": 12.5},
            {"start": 20.4, "end": 25.7},
        ],
    }

    snapped = snap_plan_to_transcript_boundaries(payload, transcript)

    assert snapped["segments"] == [
        {"start": 5.0, "end": 13.0},
        {"start": 20.0, "end": 26.0},
    ]


def test_ai_selection_applies_transcript_boundary_snapping(monkeypatch):
    transcript = [
        TranscriptSegment(5.0, 9.0, "A complete opening sentence."),
        TranscriptSegment(9.0, 13.0, "A complete payoff sentence."),
        TranscriptSegment(20.0, 26.0, "Another complete thought."),
    ]
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=(
                        '{"title":"COMPLETE THOUGHTS","caption":"Save and share this useful explanation.",'
                        '"hashtags":["#AI","#Tech","#Science"],'
                        '"segments":[{"start":5.4,"end":12.5},{"start":20.4,"end":25.7}]}'
                    )
                )
            )
        ]
    )
    fake_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(create=lambda **_kwargs: response)
        )
    )
    monkeypatch.setattr(video_pipeline.config, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(video_pipeline, "OpenAI", lambda **_kwargs: fake_client)

    plan = select_clip_plan(
        transcript,
        source_duration=30.0,
        metadata={"title": "Example", "uploader": "Creator"},
    )

    assert [(item.start, item.end) for item in plan.segments] == [
        (5.0, 13.0),
        (20.0, 26.0),
    ]


def test_processing_rejects_sources_longer_than_one_hour(monkeypatch, tmp_path: Path):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"placeholder")
    monkeypatch.setattr(
        video_pipeline,
        "download_source",
        lambda _url, _work_dir: (source, {"title": "Too long"}),
    )
    monkeypatch.setattr(
        video_pipeline,
        "probe_media",
        lambda _path: {
            "duration": 3600.1,
            "width": 1920,
            "height": 1080,
            "has_audio": True,
        },
    )

    with pytest.raises(RuntimeError, match="60-minute"):
        process_video_url("https://youtu.be/example", tmp_path)


def test_caption_sanitizer_removes_comment_keyword_bait_and_limits_hashtags():
    caption, hashtags = sanitize_caption(
        'A useful AI update. Comment "AI" below for more. Save this post for later.',
        ["#AI", "#Technology", "#OpenAI", "#Innovation", "#FutureTech", "#Extra"],
    )

    assert "comment" not in caption.lower()
    assert "save this post" in caption.lower()
    assert hashtags == ["#AI", "#Technology", "#OpenAI", "#Innovation", "#FutureTech"]


def test_ass_contains_brand_hook_and_readable_stitched_captions(tmp_path: Path):
    output = tmp_path / "captions.ass"
    transcript = [
        TranscriptSegment(0.0, 2.0, "Water absorbs the launch energy."),
        TranscriptSegment(2.0, 4.5, "That protects the steel structure."),
    ]

    build_social_ass(
        output,
        title="WHY SPACEX FLOODS THE PAD",
        transcript=transcript,
        clip_duration=4.5,
        include_captions=True,
    )

    content = output.read_text(encoding="utf-8-sig")
    assert "@smart.contenthub" in content
    assert "WHY SPACEX" in content
    assert "Water absorbs the launch energy" in content
    assert "Follow @smart.contenthub" in content


def test_ass_can_avoid_duplicate_title_when_source_already_has_one(tmp_path: Path):
    output = tmp_path / "captions.ass"
    build_social_ass(
        output,
        title="SOURCE ALREADY HAS THIS TITLE",
        transcript=[],
        clip_duration=15.0,
        include_captions=False,
        include_title=False,
    )

    content = output.read_text(encoding="utf-8-sig")
    assert "SOURCE ALREADY HAS THIS TITLE" not in content
    assert "@smart.contenthub" in content


def test_ffmpeg_filter_keeps_existing_vertical_video_full_frame():
    payload = {
        "title": "VERTICAL SOURCE",
        "caption": "Useful caption.",
        "hashtags": ["#AI", "#Tech", "#Science"],
        "segments": [{"start": 0.0, "end": 20.0}],
    }
    plan = validate_and_normalize_plan(payload, source_duration=30.0)

    filter_graph = _ffmpeg_filter(
        plan,
        has_audio=True,
        ass_filename="captions.ass",
        portrait_source=True,
    )

    assert "scale=1080:1920:force_original_aspect_ratio=increase" in filter_graph
    assert "split=2[bg][fg]" not in filter_graph
    assert "tpad=stop_mode=clone" in filter_graph
    assert filter_graph.index("tpad=stop_mode=clone") < filter_graph.index("ass='captions.ass'")
