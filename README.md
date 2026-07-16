# Smart Content Hub
**Faceless AI/tech media automation — scheduled carousels plus approval-first short-form videos for Instagram, TikTok, and Facebook.**

Channel: [@smart.contenthub](https://instagram.com/smart.contenthub)

---

## What it does

1. **Scrapes viral intel** — Apify pulls top posts from 12 competitor accounts every 3 days (cached)
2. **Fetches trending news** — Google News RSS + NewsAPI across AI, tech, geopolitics, wealth, and more
3. **Generates content** — Google Gemini writes 7-slide carousel scripts with viral hooks injected from competitor data
4. **Renders slides** — Pillow builds cinematic 1080×1080 images with topic-matched colour themes
5. **Posts carousels everywhere** — Blotato publishes to Instagram + TikTok + Facebook simultaneously
6. **Processes video links** — YouTube, Instagram Reels, TikTok, and direct video URLs are clipped and rendered as 9:16 short-form videos
7. **Requires video approval** — Telegram sends the final MP4 before any video is published
8. **Verifies publication** — approved videos are polled to terminal status and final platform URLs are sent back to Telegram
9. **Schedules carousels** — GitHub Actions owns the twice-daily carousel schedule

---

## Telegram video workflow

Send the Telegram bot a YouTube URL, Instagram Reel, TikTok URL, direct MP4 link, or `video <URL>`. The bot analyzes, clips, stitches, captions, and renders the source, then sends the final video for approval. Nothing is published until **Approve + confirm rights** is pressed.

Full operating guide: [docs/TELEGRAM_VIDEO_APPROVAL.md](docs/TELEGRAM_VIDEO_APPROVAL.md)

---

## Quick Start

### 1. Install Python 3.10+
Download from [python.org](https://python.org)

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure credentials
```bash
cp .env.example .env
```
Then fill in `.env` (see [API Keys](#api-keys) below).

### 4. Test with dry run (no actual posting)
```bash
python main.py --dry-run
```
Check the `output/` folder for generated carousel images.

### 5. Run one cycle manually
```bash
python main.py
```

### 6. Start the scheduler (twice-daily automation)
```bash
python scheduler.py
```
Keep this running. Posts at **8:00 AM** and **7:00 PM** daily.

---

## API Keys

| Variable | Service | Cost | Where to get |
|----------|---------|------|-------------|
| `GEMINI_API_KEY` | Google Gemini (AI content) | Free | [aistudio.google.com](https://aistudio.google.com/app/apikey) |
| `NEWS_API_KEY` | NewsAPI | Free (100 req/day) | [newsapi.org/register](https://newsapi.org/register) |
| `UNSPLASH_ACCESS_KEY` | Unsplash photos | Free | [unsplash.com/developers](https://unsplash.com/developers) |
| `PEXELS_API_KEY` | Pexels photos | Free | [pexels.com/api](https://www.pexels.com/api/) |
| `IMGBB_API_KEY` | imgbb (public image hosting) | Free | [api.imgbb.com](https://api.imgbb.com) |
| `APIFY_API_KEY` | Apify (competitor scraping + Instagram fallback) | Free tier available | [apify.com](https://apify.com) |
| `OPENAI_API_KEY` | Clip selection, transcription, and overlay detection | Paid | [platform.openai.com](https://platform.openai.com) |
| `TELEGRAM_BOT_TOKEN` | Telegram ingestion and approval bot | Free | [@BotFather](https://t.me/BotFather) |
| `TELEGRAM_CHAT_ID` | Authorized private Telegram chat | — | Your Telegram numeric chat ID |
| `BLOTATO_API_KEY` | Blotato (multi-platform posting) | Paid | [blotato.com](https://blotato.com) |
| `BLOTATO_IG_ACCOUNT_ID` | Blotato Instagram account ID | — | Run `python get_blotato_accounts.py` |
| `BLOTATO_TT_ACCOUNT_ID` | Blotato TikTok account ID | — | Run `python get_blotato_accounts.py` |
| `BLOTATO_FB_ACCOUNT_ID` | Blotato Facebook account ID | — | Run `python get_blotato_accounts.py` |
| `BLOTATO_FB_PAGE_ID` | Blotato Facebook page ID | — | Run `python get_blotato_accounts.py` |
| `SLACK_BOT_TOKEN` | Slack notifications | Free | [api.slack.com/apps](https://api.slack.com/apps) |
| `SLACK_CHANNEL` | Slack channel name | — | e.g. `#smart-content-hub` |

> **Optional:** `APITEMPLATE_API_KEY` enables HTML-template-based slide rendering as an alternative to Pillow. Not required for basic use.

---

## Folder Structure

```
├── main.py                    # Run one post cycle manually
├── scheduler.py               # Twice-daily automation (APScheduler)
├── config.py                  # All settings and topic themes
├── get_blotato_accounts.py    # Helper: find your Blotato account IDs
├── test_mode.py               # Integration test without posting
├── test_render.py             # Render test images locally
├── .env                       # Your secrets (never commit this!)
├── .env.example               # Template — copy to .env
├── modules/
│   ├── news_fetcher.py        # Google News RSS + NewsAPI story picker
│   ├── viral_scraper.py       # Apify competitor scraping (3-day cache)
│   ├── content_generator.py   # Google Gemini script generator
│   ├── image_renderer.py      # Pillow carousel renderer
│   ├── apitemplate_renderer.py# APITemplate.io renderer (alternative)
│   ├── blotato_poster.py      # Blotato multi-platform uploader
│   ├── instagram_poster.py    # imgbb uploader (used by Blotato flow)
│   ├── slack_notifier.py      # Slack post + error notifications
│   └── logger.py              # SQLite post history tracker
├── assets/
│   └── fonts/                 # Fonts for slide rendering
├── output/                    # Generated carousel images (per-cycle folders)
└── data/
    ├── posts.db               # Post history (SQLite)
    ├── viral_intel.json       # Cached competitor scrape (refreshed every 3 days)
    ├── run.log                # Main cycle logs
    └── scheduler.log          # Scheduler logs
```

---

## Configuration

All settings live in [config.py](config.py).

| Setting | Default | Description |
|---------|---------|-------------|
| `TOPICS` | 24 topics | News categories to rotate through |
| `MORNING_POST_TIME` | `08:00` | First daily post time |
| `EVENING_POST_TIME` | `19:00` | Second daily post time |
| `SLIDES_PER_POST` | `7` | Slides per carousel |
| `CHANNEL_NAME` | `Smart Content Hub` | Branding shown on slides |
| `CHANNEL_HANDLE` | `@smart.contenthub` | Handle shown on slides |
| `COMPETITOR_ACCOUNTS` | 12 accounts | Apify scrape targets for viral intel |
| `TOPIC_THEMES` | 8 themes | Per-topic colour palettes for slides |
| `DRY_RUN` | `false` | Set `true` to generate without posting |

---

## Pipeline Flow

```
Google Trends + NewsAPI
        │
        ▼
  pick_trending_story()
        │
        ▼
  load_intel()  ← Apify viral cache (refreshed every 3 days)
        │
        ▼
  generate_post()  ← Gemini injects viral hooks from intel
        │
        ▼
  render_carousel()  ← Pillow → 7 × 1080×1080 images
        │
        ▼
  post_all_platforms()  ← Blotato → Instagram + TikTok + Facebook
        │
        ▼
  send_post_notification()  ← Slack
```

---

## Running 24/7 on Windows

Use **Windows Task Scheduler** to auto-start `scheduler.py` on boot:

1. Open Task Scheduler → Create Basic Task
2. Trigger: **When the computer starts**
3. Action: Start a program
   - Program: `python`
   - Arguments: `scheduler.py`
   - Start in: `C:\path\to\your\project`

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| No story found | Check internet; add `NEWS_API_KEY` for more sources |
| Gemini errors | Verify `GEMINI_API_KEY` in `.env` |
| Images look wrong | Run `python test_render.py` and check `output/` folder |
| Blotato posting fails | Run `python get_blotato_accounts.py` to verify account IDs |
| Slack not notifying | Check `SLACK_BOT_TOKEN` has `chat:write` scope and is in the channel |
| Viral intel stale | Delete `data/viral_intel.json` to force a fresh Apify scrape |
| Scheduler not firing | Ensure `scheduler.py` is running and PC is not sleeping |

---

## Cost Estimate

| Service | Cost |
|---------|------|
| Google Gemini | Free |
| NewsAPI | Free (100 req/day) |
| Unsplash / Pexels | Free |
| imgbb | Free |
| Apify | Free tier (scrapes competitor accounts every 3 days) |
| Blotato | Paid subscription |
| Slack | Free |

**Total API cost: ~$0/month** (excluding Blotato subscription).
