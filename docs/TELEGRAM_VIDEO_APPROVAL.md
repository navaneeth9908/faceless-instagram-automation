# Telegram video approval workflow

This workflow is the only supported automated path for URL-sourced video posts. It never publishes a video before Telegram approval.

## Submit a source

Send the configured Smart Content Hub Telegram bot one of the following:

```text
https://youtu.be/...
https://www.youtube.com/watch?v=...
https://www.instagram.com/reel/...
https://www.tiktok.com/@.../video/...
https://cdn.example.com/video.mp4
video https://another-yt-dlp-compatible-page.example/...
```

Use the `video <URL>` prefix when a generic page contains a video but is otherwise classified as an article.

## Processing

The Railway Telegram worker:

1. Downloads a public source of up to 60 minutes with `yt-dlp` (with an Apify fallback for public Instagram Reels).
2. Uses source captions when available; otherwise transcribes speech with OpenAI Whisper.
3. Selects one to five chronological, complete thoughts totaling 25–60 seconds (hard maximum: 75 seconds).
4. Snaps cuts to transcript boundaries so sentences are not cut off.
5. Stitches the selected ranges, normalizes audio, and renders a 9:16 H.264/AAC preview.
6. Detects pre-existing titles/captions to avoid duplicate overlays.
7. Adds safe-zone Smart Content Hub branding and a non-comment follow CTA.
8. Compresses the preview below 19 MB so Telegram can return the approved file after a worker restart.

## Approval buttons

The bot sends the final MP4 with three buttons:

- **Approve + confirm rights** — confirms that the account has permission to republish the source, then publishes to Instagram Reels, TikTok, and Facebook Reels.
- **Make a different cut** — rejects the current preview and creates another selection from the original URL.
- **Reject** — stores the rejection and does not publish.

Approval jobs and Telegram update offsets are stored in `data/posts.db`. The approved MP4 is recovered from its Telegram `file_id`, so it does not depend on temporary rendering files.

For approvals to survive a Railway redeploy, attach a Railway persistent volume at `/app/data`. Without that volume, immediate approval works, but pending job metadata can be lost when Railway replaces the deployment filesystem.

## Publication verification

After approval, the bot:

1. Uploads the approved MP4 to Blotato.
2. Submits it separately to Instagram, TikTok, and Facebook.
3. Polls each submission until `published`, `failed`, or timeout.
4. Verifies each returned public URL.
5. Sends the final platform links or a clear failure report back to Telegram.

## Required Railway variables

```text
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
OPENAI_API_KEY
OPENAI_TEXT_MODEL
APIFY_API_KEY
BLOTATO_API_KEY
BLOTATO_IG_ACCOUNT_ID
BLOTATO_TT_ACCOUNT_ID
BLOTATO_FB_ACCOUNT_ID
BLOTATO_FB_PAGE_ID
```

`OPENAI_TEXT_MODEL` may be omitted to use the existing project default.

## Deployment ownership

- **GitHub Actions:** twice-daily carousel schedule.
- **Railway (`python bot.py`):** Telegram ingestion, video processing, approval callbacks, and approved video publication.

Do not run `scheduler.py` on Railway while GitHub Actions scheduling is enabled, or carousels may be duplicated.
