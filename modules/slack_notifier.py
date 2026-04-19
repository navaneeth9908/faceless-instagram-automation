"""
Smart Content Hub – Slack Notifier
Sends a rich Slack notification after every Instagram post.
"""

import logging
from datetime import datetime

import requests as http_requests

import config

log = logging.getLogger(__name__)

SLACK_API = "https://slack.com/api/chat.postMessage"


def send_post_notification(story: dict, post_url: str, slide_count: int = 5):
    """
    Send a Slack notification with details of the published post.
    """
    if not config.SLACK_BOT_TOKEN or config.SLACK_BOT_TOKEN.startswith("xoxb-your"):
        log.warning("Slack token not configured — skipping notification")
        return

    topic_emoji = config.get_theme(story["topic"]).get("emoji", "📰")
    now_str = datetime.now().strftime("%B %d, %Y at %I:%M %p")
    trending = story.get("trending_keyword", "")
    traffic  = story.get("trending_traffic", "")

    # Build rich Slack Block Kit message
    blocks = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"{topic_emoji} Smart Content Hub — New Post Published!",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*{story['title'][:120]}*",
            },
        },
        {"type": "divider"},
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Topic:*\n{story['topic'].title()}"},
                {"type": "mrkdwn", "text": f"*Source:*\n{story['source']}"},
                {"type": "mrkdwn", "text": f"*Slides:*\n{slide_count} carousel images"},
                {
                    "type": "mrkdwn",
                    "text": (
                        f"*Trending:*\n{trending} (~{traffic} searches)"
                        if trending else "*Trending:*\nN/A"
                    ),
                },
                {"type": "mrkdwn", "text": f"*Posted At:*\n{now_str}"},
                {"type": "mrkdwn", "text": f"*Status:*\n✅ Live on Instagram"},
            ],
        },
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "View Instagram Post", "emoji": True},
                    "url": post_url,
                    "style": "primary",
                    "action_id": "view_post",
                },
            ],
        },
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"Smart Content Hub Bot  |  {config.CHANNEL_HANDLE}",
                }
            ],
        },
    ]

    try:
        resp = http_requests.post(
            SLACK_API,
            headers={
                "Authorization": f"Bearer {config.SLACK_BOT_TOKEN}",
                "Content-Type": "application/json",
            },
            json={
                "channel": config.SLACK_CHANNEL,
                "text": f"New post: {story['title'][:80]}",   # Fallback text
                "blocks": blocks,
            },
            timeout=10,
        )
        data = resp.json()
        if data.get("ok"):
            log.info("Slack notification sent to %s", config.SLACK_CHANNEL)
        else:
            log.error("Slack API error: %s", data.get("error", "unknown"))
    except Exception as exc:
        log.error("Slack notification failed: %s", exc)


def send_error_notification(error_msg: str, story: dict = None):
    """
    Send a Slack alert when a post cycle fails.
    """
    if not config.SLACK_BOT_TOKEN or config.SLACK_BOT_TOKEN.startswith("xoxb-your"):
        return

    headline = story["title"][:80] if story else "Unknown story"

    try:
        http_requests.post(
            SLACK_API,
            headers={
                "Authorization": f"Bearer {config.SLACK_BOT_TOKEN}",
                "Content-Type": "application/json",
            },
            json={
                "channel": config.SLACK_CHANNEL,
                "text": f":x: Smart Content Hub — Post FAILED\n*Story:* {headline}\n*Error:* {error_msg[:300]}",
            },
            timeout=10,
        )
    except Exception:
        pass  # Don't crash if Slack notification itself fails
