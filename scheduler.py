"""
Smart Content Hub – Scheduler
Runs two post cycles per day: morning and evening.
Usage: python scheduler.py
Keep this running in the background (or use Task Scheduler on Windows).
"""

import sys
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import logging
import time
from datetime import datetime

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from colorama import Fore, Style, init as colorama_init

import config

colorama_init(autoreset=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(config.BASE_DIR / "data" / "scheduler.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)


def _run_viral_scrape():
    """Refresh competitor viral intel (runs at 6am daily, cached for 3 days)."""
    try:
        from modules.viral_scraper import scrape_and_cache
        intel = scrape_and_cache()
        topics = intel.get("top_topics", [])
        hooks  = intel.get("top_hooks", [])
        log.info("Viral intel refreshed — top topics: %s", ", ".join(topics[:3]) or "none")
        log.info("Viral hooks loaded: %d", len(hooks))
    except Exception as exc:
        log.error("Viral scrape failed (non-fatal): %s", exc)


def _run_post():
    """Import and run main.run() — kept as a late import so any crash is isolated."""
    try:
        from main import run
        run()
    except Exception as exc:
        log.error("Unhandled error in post cycle: %s", exc, exc_info=True)


def _parse_time(t: str):
    """Parse '08:00' into (hour, minute)."""
    h, m = t.split(":")
    return int(h), int(m)


def main():
    morning_h, morning_m = _parse_time(config.MORNING_POST_TIME)
    midday_h,  midday_m  = _parse_time(config.MIDDAY_POST_TIME)
    evening_h, evening_m = _parse_time(config.EVENING_POST_TIME)

    scheduler = BlockingScheduler(timezone="America/New_York")  # Change to your timezone

    scheduler.add_job(
        _run_viral_scrape,
        CronTrigger(hour=6, minute=0),
        id="viral_scrape",
        name="Daily Viral Intel Scrape (06:00)",
        max_instances=1,
        misfire_grace_time=600,
    )

    scheduler.add_job(
        _run_post,
        CronTrigger(hour=morning_h, minute=morning_m),
        id="morning_post",
        name=f"Morning Post ({config.MORNING_POST_TIME})",
        max_instances=1,
        misfire_grace_time=300,
    )

    scheduler.add_job(
        _run_post,
        CronTrigger(hour=midday_h, minute=midday_m),
        id="midday_post",
        name=f"Midday Post ({config.MIDDAY_POST_TIME})",
        max_instances=1,
        misfire_grace_time=300,
    )

    scheduler.add_job(
        _run_post,
        CronTrigger(hour=evening_h, minute=evening_m),
        id="evening_post",
        name=f"Evening Post ({config.EVENING_POST_TIME})",
        max_instances=1,
        misfire_grace_time=300,
    )

    # Start Telegram bot polling in a background daemon thread
    if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
        import threading
        from modules.telegram_bot import run_bot
        bot_thread = threading.Thread(target=run_bot, name="telegram-bot", daemon=True)
        bot_thread.start()
        log.info("Telegram bot started (chat_id=%s)", config.TELEGRAM_CHAT_ID)

    print(Fore.CYAN + "=" * 60)
    print(Fore.CYAN + "  Smart Content Hub – Scheduler Active")
    print(Fore.CYAN + "=" * 60)
    print(Fore.MAGENTA + f"  [VI] Viral scrape  -> 06:00 (cached 72h)")
    print(Fore.GREEN + f"  [AM] Morning post  -> {config.MORNING_POST_TIME}")
    print(Fore.GREEN + f"  [MD] Midday post   -> {config.MIDDAY_POST_TIME}")
    print(Fore.GREEN + f"  [PM] Evening post  -> {config.EVENING_POST_TIME}")
    if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
        print(Fore.BLUE + f"  [TG] Telegram bot  -> listening (chat {config.TELEGRAM_CHAT_ID})")
    print(Fore.YELLOW + f"\n  Current time       -> {datetime.now().strftime('%H:%M:%S')}")
    print(Fore.WHITE + "\n  Press Ctrl+C to stop.\n")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print(Fore.RED + "\n  Scheduler stopped.")


if __name__ == "__main__":
    main()
