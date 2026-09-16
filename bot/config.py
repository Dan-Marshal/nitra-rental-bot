"""
Configuration module — loads settings from .env file.

All bot-wide constants are defined here: tokens, paths, intervals,
scraping headers, and keyword filter lists.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root (one level above bot/)
_env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_env_path)

# ── Telegram ────────────────────────────────────────────────────────
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "")
CHANNEL_ID: str = os.getenv("CHANNEL_ID", "@NitraPrenajom")
WEBAPP_URL: str = os.getenv("WEBAPP_URL", "https://nitra-rental-bot.onrender.com/webapp/filters")
DEEPSEEK_API_KEY: str = os.getenv("DEEPSEEK_API_KEY", "")



# ── Database ────────────────────────────────────────────────────────
DB_PATH: str = os.getenv("DB_PATH", "data/bot.db")

# ── Scheduler intervals (minutes) ──────────────────────────────────
FETCH_INTERVAL: int = int(os.getenv("FETCH_INTERVAL_MINUTES", "10"))
PUBLISH_DELAY: int = int(os.getenv("PUBLISH_DELAY_MINUTES", "45"))

# ── Subscription ────────────────────────────────────────────────────
SUBSCRIPTION_PRICE_STARS: int = 100

# ── HTTP headers for scraping ───────────────────────────────────────
HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "sk,cs;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://reality.bazos.sk/",
    "Sec-Ch-Ua": '"Chromium";v="128", "Not;A=Brand";v="24", "Google Chrome";v="128"',
    "Sec-Ch-Ua-Mobile": "?0",
    "Sec-Ch-Ua-Platform": '"Windows"',
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
}

EXCLUDE_LOCATIONS: list[str] = []

EXCLUDE_KEYWORDS: list[str] = [
    "kancelar",
    "office",
    "obchodn",
    "sklad",
    "hala",
    "pozemok",
    "budov",
    "objekt",
    "chata",
    "chalup",
    "komerc",
    "prevadzk",
    "salon",
    "nebytov",
    "podnikat",
    "ordinac",
    "predajn",
    "restaurac",
    "kaviare",
]

GIRLS_KEYWORDS: list[str] = [
    "dievca",
    "dievcat",
    "dievcata",
    "dievcatam",
    "spolubyvajucu",
    "spolubyvajuce",
    "studentku",
    "studentky",
    "zenu",
    "zena",
    "zeny",
]
