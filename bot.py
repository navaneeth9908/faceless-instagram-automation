"""
Telegram bot entry point — runs on Railway 24/7.

It accepts carousel topics/articles and approval-first video URLs. GitHub Actions
owns the twice-daily carousel schedule; Railway must run only this bot worker to
avoid duplicate scheduled posts.
"""

import logging
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)

log = logging.getLogger(__name__)

if not config.TELEGRAM_BOT_TOKEN:
    log.error("TELEGRAM_BOT_TOKEN not set — exiting")
    sys.exit(1)

if not config.TELEGRAM_CHAT_ID:
    log.error("TELEGRAM_CHAT_ID not set — exiting")
    sys.exit(1)

log.info("Smart Content Hub — Telegram Bot starting (chat_id=%s)", config.TELEGRAM_CHAT_ID)

from modules.telegram_bot import run_bot
run_bot()
