from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "aseer_events.db"
UPLOADS = ROOT / "static/images/uploads"

CITIES = {
    "Abha": "أبها",
    # "Khamis Mushait": "خميس مشيط",
    "Rijal Alma": "رجال ألمع",
}

CATEGORIES = {
    "حفلات": "",
    "فعاليات": "",
    "ثقافية": "",
    "أنشطة خارجية": "",
}

# Add official accounts only, e.g. {"X": "https://x.com/..."}
SOCIAL_LINKS = {}
