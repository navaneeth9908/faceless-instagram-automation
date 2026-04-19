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
    evening_h, evening_m = _parse_time(config.EVENING_POST_TIME)

    scheduler = BlockingScheduler(timezone="America/New_York")  # Change to your timezone

    scheduler.add_job(
        _run_post,
        CronTrigger(hour=morning_h, minute=morning_m),
        id="morning_post",
        name=f"Morning Post ({config.MORNING_POST_TIME})",
        max_instances=1,
        misfire_grace_time=300,    # Fire up to 5 min late if PC was sleeping
    )

    scheduler.add_job(
        _run_post,
        CronTrigger(hour=evening_h, minute=evening_m),
        id="evening_post",
        name=f"Evening Post ({config.EVENING_POST_TIME})",
        max_instances=1,
        misfire_grace_time=300,
    )

    print(Fore.CYAN + "=" * 60)
    print(Fore.CYAN + "  Smart Content Hub – Scheduler Active")
    print(Fore.CYAN + "=" * 60)
    print(Fore.GREEN + f"  [AM] Morning post  -> {config.MORNING_POST_TIME}")
    print(Fore.GREEN + f"  [PM] Evening post  -> {config.EVENING_POST_TIME}")
    print(Fore.YELLOW + f"\n  Current time       -> {datetime.now().strftime('%H:%M:%S')}")
    print(Fore.WHITE + "\n  Press Ctrl+C to stop.\n")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print(Fore.RED + "\n  Scheduler stopped.")


if __name__ == "__main__":
    main()
