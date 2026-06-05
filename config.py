import json
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

DB_PATH = DATA_DIR / "car_finder.db"

GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
UI_PASSWORD = os.getenv("UI_PASSWORD")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key")
CAR_USE_DESCRIPTION_FILE = DATA_DIR / "car_use_description.txt"
if CAR_USE_DESCRIPTION_FILE.exists():
    CAR_USE_DESCRIPTION = CAR_USE_DESCRIPTION_FILE.read_text(encoding="utf-8").strip()
else:
    CAR_USE_DESCRIPTION = os.getenv("CAR_USE_DESCRIPTION", "")

YAD2_BASE_URL = "https://www.yad2.co.il/vehicles/cars"
YAD2_ITEM_URL = "https://www.yad2.co.il/vehicles/item"

SCRAPE_JITTER_MINUTES = 5

SETTINGS_FILE = DATA_DIR / "settings.json"

SCRAPE_INTERVAL_OPTIONS = [
    {"value": 0, "label": "ידני בלבד"},
    {"value": 15, "label": "15 דקות"},
    {"value": 30, "label": "30 דקות"},
    {"value": 60, "label": "שעה"},
    {"value": 120, "label": "שעתיים"},
    {"value": 240, "label": "4 שעות"},
    {"value": 360, "label": "6 שעות"},
    {"value": 480, "label": "8 שעות"},
    {"value": 720, "label": "12 שעות"},
    {"value": 1440, "label": "24 שעות"},
]

VALID_INTERVALS = {opt["value"] for opt in SCRAPE_INTERVAL_OPTIONS}


def _load_settings():
    if SETTINGS_FILE.exists():
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    return {}


def _save_settings(settings):
    SETTINGS_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")


def get_scrape_interval():
    """Return scrape interval in minutes (default 30)."""
    return _load_settings().get("scrape_interval_minutes", 30)


def set_scrape_interval(minutes):
    """Persist a new scrape interval."""
    if minutes not in VALID_INTERVALS:
        raise ValueError(f"Invalid interval: {minutes}")
    settings = _load_settings()
    settings["scrape_interval_minutes"] = minutes
    _save_settings(settings)


def get_last_scrape_time():
    """Return ISO timestamp of last scrape start, or None."""
    return _load_settings().get("last_scrape_at")


def set_last_scrape_time(iso_timestamp):
    """Record when the last scrape started (resets the timer)."""
    settings = _load_settings()
    settings["last_scrape_at"] = iso_timestamp
    _save_settings(settings)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
]
