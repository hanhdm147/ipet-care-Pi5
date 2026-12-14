"""
config.py - Cau hinh tap trung cho he thong iPET CARE tren Raspberry Pi 5.
Ho tro chuyen doi linh hoat giua Camera Module 3 <-> File MP4 va Real Mode <-> Demo Mode.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
PETS_DIR = DATA_DIR / "pets"
HIGHLIGHTS_DIR = DATA_DIR / "highlights"
VIDEOS_DIR = DATA_DIR / "videos"
FORUM_DIR = DATA_DIR / "forum"
DB_PATH = DATA_DIR / "ipet_care.db"

for _d in (DATA_DIR, PETS_DIR, HIGHLIGHTS_DIR, VIDEOS_DIR, FORUM_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def _str_to_bool(val: str, default: bool = False) -> bool:
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


class Settings:
    def __init__(self):
        self.VIDEO_SOURCE: str = os.getenv("VIDEO_SOURCE", "picamera").strip().lower()
        self.VIDEO_PATH: str = str(BASE_DIR / os.getenv("VIDEO_PATH", "data/videos/sample_cat.mp4"))
        self.DEMO_MODE: bool = _str_to_bool(os.getenv("DEMO_MODE", "True"), default=True)

        self.FRAME_WIDTH: int = int(os.getenv("FRAME_WIDTH", "640"))
        self.FRAME_HEIGHT: int = int(os.getenv("FRAME_HEIGHT", "480"))
        self.TARGET_FPS: int = int(os.getenv("TARGET_FPS", "12"))

        self.YOLO_MODEL: str = os.getenv("YOLO_MODEL", "yolo11n.pt")
        self.YOLO_CONF: float = float(os.getenv("YOLO_CONF", "0.40"))
        self.CAT_CLASS_ID: int = 15  # COCO class ID cho "cat"
        self.REID_THRESHOLD: float = float(os.getenv("REID_THRESHOLD", "0.62"))
        self.DETECT_EVERY_N_FRAMES: int = int(os.getenv("DETECT_EVERY_N_FRAMES", "2"))

        self.GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
        self.GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
        self.HIGHLIGHT_BUFFER_SEC: int = 14
        self.HIGHLIGHT_KEYFRAMES: int = 4
        self.HIGHLIGHT_MIN_CONF: float = 0.65

        self.SERVER_HOST: str = os.getenv("SERVER_HOST", "0.0.0.0")
        self.SERVER_PORT: int = int(os.getenv("SERVER_PORT", "8000"))

    @property
    def danger_visit_limit(self) -> int:
        return 3

    @property
    def danger_window_sec(self) -> int:
        # Real: 8 gio | Demo: 2 phut
        return 120 if self.DEMO_MODE else 8 * 3600

    @property
    def danger_dwell_limit_sec(self) -> int:
        # Real: 5 phut | Demo: 10 giay
        return 10 if self.DEMO_MODE else 5 * 60

    @property
    def enter_debounce_sec(self) -> float:
        return 1.0 if self.DEMO_MODE else 2.0

    @property
    def exit_debounce_sec(self) -> float:
        return 2.0 if self.DEMO_MODE else 5.0

    @property
    def highlight_cooldown_sec(self) -> int:
        return 25 if self.DEMO_MODE else 120

    @property
    def highlight_min_cat_sec(self) -> float:
        return 5.0 if self.DEMO_MODE else 8.0


settings = Settings()
