"""Paths, .env loading and persisted user settings."""
import json
import os
import sys
import threading
from pathlib import Path

from dotenv import dotenv_values, load_dotenv, set_key

APP_NAME = "Lingo"

FROZEN = getattr(sys, "frozen", False)
# Folder with bundled resources (ui/, assets/).
RES_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
# Folder the user sees: next to the .exe when packaged, the project root otherwise.
HOME_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent.parent
ASSETS_DIR = RES_DIR / "assets"

DATA_DIR = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
DATA_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = DATA_DIR / "settings.json"
HISTORY_DB = DATA_DIR / "history.db"

DEFAULTS = {
    "translate_model": "gemini-3.5-flash-lite",
    "grammar_model": "gemini-4-hydrogen",
    "hotkey_translate": "ctrl+alt+t",
    "hotkey_grammar": "ctrl+alt+g",
    "theme": "system",          # light | dark | system
    "always_on_top": False,
    "auto_copy": False,
    "start_with_windows": False,
    "grammar_mode": "quick",    # quick | detailed
    "explain_lang": "id",       # id | en  (language of grammar explanations)
    # pronunciation
    "tts_engine": "windows",    # windows (free, offline) | gemini (natural voice)
    "tts_accent": "us",         # us | uk
    "tts_slow": False,          # 0.75x speed
    "tts_model": "gemini-3.8-flash-lite-tts",
    "tts_voice": "Kore",        # Gemini prebuilt voice
}
AUDIO_CACHE_DIR = DATA_DIR / "audio"

MODEL_SUGGESTIONS = [
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-4-neon",
]


def _env_path() -> Path:
    for path in (HOME_DIR / ".env", Path.cwd() / ".env"):
        if path.exists():
            return path
    return HOME_DIR / ".env"


def load_api_key() -> str:
    path = _env_path()
    if path.exists():
        load_dotenv(path, override=False)
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "API_KEY"):
        val = (os.environ.get(name) or "").strip().strip('"').strip("'")
        if val:
            return val
    return ""


def save_api_key(api_key: str) -> Path:
    api_key = api_key.strip()
    if not api_key:
        raise ValueError("API key cannot be empty")
    if "\n" in api_key or "\r" in api_key:
        raise ValueError("API key must be a single line")

    path = _env_path()
    values = dotenv_values(path) if path.exists() else {}
    names = [name for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "API_KEY") if name in values]
    if not names:
        names = ["API_KEY"]
    for name in names:
        success, _, _ = set_key(str(path), name, api_key, quote_mode="always")
        if not success:
            raise OSError(f"Could not update {path}")
    return path


class Settings:
    def __init__(self):
        self._lock = threading.Lock()
        self.data = dict(DEFAULTS)
        try:
            saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            self.data.update({k: v for k, v in saved.items() if k in DEFAULTS})
        except (OSError, ValueError):
            pass

    def __getitem__(self, key):
        return self.data[key]

    def update(self, patch: dict) -> dict:
        with self._lock:
            for k, v in patch.items():
                if k in DEFAULTS and isinstance(v, type(DEFAULTS[k])):
                    self.data[k] = v.strip() if isinstance(v, str) else v
            SETTINGS_FILE.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            return dict(self.data)
