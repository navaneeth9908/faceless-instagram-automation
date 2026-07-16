"""Payload tests for verified video publishing."""

from modules.video_publisher import build_post_body


def test_video_post_payload_marks_reels_and_platform_controls():
    instagram = build_post_body(
        account_id="ig-1",
        platform="instagram",
        media_url="https://cdn.example/video.mp4",
        caption="Useful caption",
    )
    assert instagram["post"]["target"] == {
        "targetType": "instagram",
        "isReel": True,
    }

    facebook = build_post_body(
        account_id="fb-1",
        platform="facebook",
        media_url="https://cdn.example/video.mp4",
        caption="Useful caption",
        facebook_page_id="page-1",
    )
    assert facebook["post"]["target"]["isReel"] is True
    assert facebook["post"]["target"]["pageId"] == "page-1"

    tiktok = build_post_body(
        account_id="tt-1",
        platform="tiktok",
        media_url="https://cdn.example/video.mp4",
        caption="Useful caption",
        ai_generated=False,
    )
    assert tiktok["post"]["target"]["privacyLevel"] == "PUBLIC_TO_EVERYONE"
    assert tiktok["post"]["target"]["isAiGenerated"] is False
