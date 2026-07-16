"""Telegram routing tests for video links and approval callbacks."""

from modules.telegram_bot import (
    _classify_message,
    _discard_stale_updates,
    _parse_approval_callback,
)


def test_telegram_routes_video_sources_before_article_pipeline():
    assert _classify_message("https://youtu.be/abc123") == (
        "video_url",
        "https://youtu.be/abc123",
    )
    assert _classify_message("https://www.instagram.com/reel/ABC123/") == (
        "video_url",
        "https://www.instagram.com/reel/ABC123/",
    )
    assert _classify_message("https://cdn.example.com/clip.mp4") == (
        "video_url",
        "https://cdn.example.com/clip.mp4",
    )
    assert _classify_message("https://example.com/article") == (
        "news_url",
        "https://example.com/article",
    )


def test_approval_callback_parser_accepts_only_known_actions():
    assert _parse_approval_callback("video:approve:job123") == ("approve", "job123")
    assert _parse_approval_callback("video:reject:job123") == ("reject", "job123")
    assert _parse_approval_callback("video:regenerate:job123") == ("regenerate", "job123")
    assert _parse_approval_callback("bad:approve:job123") is None
    assert _parse_approval_callback("video:delete:job123") is None


def test_forced_video_command_handles_generic_pages():
    assert _classify_message("video https://example.com/watch/123") == (
        "video_url",
        "https://example.com/watch/123",
    )


def test_instagram_posts_remain_carousels_unless_video_is_forced():
    url = "https://www.instagram.com/p/ABC123/"
    assert _classify_message(url) == ("ig_post", url)
    assert _classify_message(f"video {url}") == ("video_url", url)


def test_first_deployment_discards_every_page_of_stale_updates(monkeypatch):
    pages = [
        [{"update_id": item} for item in range(1, 101)],
        [{"update_id": 101}, {"update_id": 102}],
        [],
    ]
    offsets = []

    def fake_get_updates(offset, timeout=30, *, raise_errors=False):
        offsets.append((offset, timeout, raise_errors))
        return pages.pop(0)

    monkeypatch.setattr("modules.telegram_bot._get_updates", fake_get_updates)
    offset, discarded = _discard_stale_updates()

    assert offset == 103
    assert discarded == 102
    assert offsets == [(0, 0, True), (101, 0, True), (103, 0, True)]
