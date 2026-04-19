"""
Smart Content Hub – One-time Setup Script
Downloads Bebas Neue font and creates all required directories.
Run once: python setup.py
"""

import os
import sys
import zipfile
import io
from pathlib import Path

# Force UTF-8 output on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import requests
from colorama import Fore, Style, init as colorama_init

colorama_init(autoreset=True)


def step(msg: str):
    print(Fore.CYAN + f"  › {msg}")


def ok(msg: str):
    print(Fore.GREEN + f"  ✓ {msg}")


def warn(msg: str):
    print(Fore.YELLOW + f"  ⚠ {msg}")


def err(msg: str):
    print(Fore.RED + f"  ✗ {msg}")


# ── Directories ────────────────────────────────────────────────────────────

DIRS = [
    "assets/fonts",
    "assets/backgrounds",
    "output",
    "data",
]


def create_dirs():
    step("Creating directory structure…")
    for d in DIRS:
        Path(d).mkdir(parents=True, exist_ok=True)
    ok("Directories ready")


# ── Fonts ──────────────────────────────────────────────────────────────────

FONT_URL = (
    "https://github.com/google/fonts/raw/main/ofl/bebasneue/BebasNeue-Regular.ttf"
)
FONT_DEST = Path("assets/fonts/BebasNeue-Regular.ttf")


def download_font():
    step("Downloading Bebas Neue font…")
    if FONT_DEST.exists():
        ok("Bebas Neue already present")
        return
    try:
        r = requests.get(FONT_URL, timeout=20)
        r.raise_for_status()
        FONT_DEST.write_bytes(r.content)
        ok(f"Font saved → {FONT_DEST}")
    except Exception as exc:
        warn(f"Font download failed ({exc}). Will fall back to Impact/Arial.")


# ── .env check ─────────────────────────────────────────────────────────────

def check_env():
    step("Checking .env file…")
    env_path = Path(".env")
    example   = Path(".env.example")
    if not env_path.exists():
        if example.exists():
            import shutil
            shutil.copy(example, env_path)
            warn(".env not found — copied from .env.example. Fill in your credentials!")
        else:
            warn(".env not found. Create it with your credentials.")
    else:
        ok(".env file present")

    # Quick key check
    from dotenv import load_dotenv
    load_dotenv()
    missing = []
    for key in ["INSTAGRAM_USERNAME", "INSTAGRAM_PASSWORD", "OPENAI_API_KEY"]:
        if not os.getenv(key) or os.getenv(key, "").startswith("your_"):
            missing.append(key)
    if missing:
        warn(f"Missing / placeholder values in .env: {', '.join(missing)}")
    else:
        ok("All required credentials detected in .env")


# ── Main ───────────────────────────────────────────────────────────────────

def main():
    print()
    print(Fore.CYAN + "  +========================================+")
    print(Fore.CYAN + "  |   Smart Content Hub - Setup            |")
    print(Fore.CYAN + "  +========================================+")
    print()

    create_dirs()
    download_font()
    check_env()

    print()
    print(Fore.GREEN + "  ✅ Setup complete!")
    print()
    print(Fore.WHITE + "  Next steps:")
    print("    1. Edit .env with your Instagram + OpenAI credentials")
    print("    2. pip install -r requirements.txt")
    print("    3. python main.py --dry-run   ← test without posting")
    print("    4. python scheduler.py         ← start the bot!")
    print()


if __name__ == "__main__":
    main()
