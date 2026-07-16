"""Behavior tests for reach-optimized Instagram caption instructions."""

from modules.content_generator import _system_instruction, _user_prompt


def test_caption_prompt_avoids_comment_engagement_bait():
    prompt = _system_instruction([], "technology", "").lower()

    assert "comment cta" not in prompt
    assert "comment \"" not in prompt
    assert "comment below" not in prompt


def test_caption_prompt_uses_save_share_ctas_and_focused_hashtags():
    prompt = _system_instruction([], "technology", "").lower()

    assert "save this post" in prompt
    assert "share this with" in prompt
    assert "3-5 relevant hashtags" in prompt
    assert "15-20 hashtags" not in prompt


def test_story_prompt_requires_save_share_value_cta_without_comment_request():
    prompt = _user_prompt({
        "title": "OpenAI launches a new model",
        "summary": "The company released a faster model for developers.",
        "source": "Example News",
        "topic": "artificial intelligence",
    }).lower()

    assert "save/share value line" in prompt
    assert "do not ask readers to comment" in prompt
    assert "caption question" not in prompt
