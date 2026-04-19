# Smart Content Hub 🚀
**Fully automated faceless Instagram carousel bot — posts twice daily with zero manual work.**

---

## What it does
1. **Fetches** trending news from Google News RSS + NewsAPI (AI, tech, geopolitics)
2. **Generates** 5-slide carousel scripts with GPT-4o-mini (viral, bold, engaging)
3. **Renders** cinematic 1080×1080 carousel images with Pillow
4. **Posts** to Instagram automatically via instagrapi
5. **Schedules** itself at 8 AM & 7 PM every day

---

## Quick Start

### 1. Install Python 3.10+
Download from [python.org](https://python.org)

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. Run setup (once)
```bash
python setup.py
```

### 4. Fill in your credentials
Edit the `.env` file that was created:
```
INSTAGRAM_USERNAME=your_username
INSTAGRAM_PASSWORD=your_password
OPENAI_API_KEY=sk-...
NEWS_API_KEY=your_key        ← optional but recommended (free at newsapi.org)
```

### 5. Test with dry run (no actual posting)
```bash
python main.py --dry-run
```
Check the `output/` folder for your generated carousel images.

### 6. Start the bot!
```bash
python scheduler.py
```
Keep this window open. It will post at **8:00 AM** and **7:00 PM** automatically.

---

## Folder Structure
```
├── main.py              # Run one post cycle manually
├── scheduler.py         # Twice-daily automation
├── config.py            # All settings
├── setup.py             # One-time setup
├── .env                 # Your secrets (never commit this!)
├── modules/
│   ├── news_fetcher.py      # Google News + NewsAPI
│   ├── content_generator.py # OpenAI GPT-4o-mini
│   ├── image_renderer.py    # Pillow carousel renderer
│   ├── instagram_poster.py  # instagrapi uploader
│   └── logger.py            # SQLite post tracker
├── assets/
│   ├── fonts/           # Bebas Neue (auto-downloaded)
│   └── backgrounds/     # Optional background images
├── output/              # Generated carousel images
└── data/
    ├── posts.db         # Post history (SQLite)
    └── run.log          # Full logs
```

---

## API Keys You Need

| Key | Where to get | Cost |
|-----|-------------|------|
| `OPENAI_API_KEY` | [platform.openai.com](https://platform.openai.com/api-keys) | ~$0.002/post |
| `NEWS_API_KEY` | [newsapi.org/register](https://newsapi.org/register) | Free (100 req/day) |
| Instagram | Just your username + password | Free |

---

## Running 24/7 on Windows (Recommended)
Use **Windows Task Scheduler** to auto-start `scheduler.py` when your PC boots:

1. Open Task Scheduler → Create Basic Task
2. Trigger: **When the computer starts**
3. Action: Start a program
   - Program: `python`
   - Arguments: `scheduler.py`
   - Start in: `C:\path\to\your\project`

---

## Customise Your Bot

Edit `config.py` to change:
- **Topics**: Add or remove news categories
- **Post times**: `MORNING_POST_TIME` / `EVENING_POST_TIME`
- **Colour themes**: `TOPIC_THEMES` dict
- **Channel name**: `CHANNEL_NAME` / `CHANNEL_HANDLE`
- **Slides per post**: `SLIDES_PER_POST`

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| Instagram login fails | Check username/password in `.env`; disable 2FA or enter code when prompted |
| No stories found | Check your internet; add `NEWS_API_KEY` for more sources |
| Images look wrong | Run `python main.py --dry-run` and check `output/` folder |
| Scheduler doesn't fire | Make sure `python scheduler.py` is running and PC isn't sleeping |

---

## Cost Estimate
~$0.12/month using GPT-4o-mini at 60 posts/month (2/day × 30 days).
