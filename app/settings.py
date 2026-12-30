from __future__ import annotations

import json
import os
import sys
from copy import deepcopy
from pathlib import Path

from i18n import UI_LANG_CODES, detect_ui_lang


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


APP_DIR = _app_dir()
ENGINE_DIR = APP_DIR / "motor"
USER_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "WebtoonCeviri"
SETTINGS_PATH = USER_DIR / "ayarlar.json"
LEGACY_SETTINGS = APP_DIR / "ayarlar.json"

DEFAULTS = {
    "source_lang": "English",
    "target_lang": "Türk dili",
    "translator": "yandex",
    "yandex_api_key": "",
    "openai_api_key": "",
    "openai_model": "gpt-4.1-mini",
    "gemini_api_key": "",
    "gemini_model": "gemini-flash-latest",
    "glossary_path": "",
    "font_family": "Comic Neue",
    "output_dir": str(Path.home() / "Desktop" / "Webtoon Cikti"),
    "make_pdf": True,
    "make_html": True,
    "open_reader": True,
    "use_gpu": True,
    "llm_context": True,
    "ui_lang": "",
    "edit_shortcuts": {
        "select": "V",
        "text": "T",
        "pen": "B",
        "eraser": "E",
        "highlighter": "H",
        "heal": "J",
        "rect": "U",
        "ellipse": "O",
        "fill": "G",
        "delete": "Delete",
        "undo": "Ctrl+Z",
        "redo": "Ctrl+Y",
        "color": "C",
        "save": "Ctrl+S",
        "brush_up": "]",
        "brush_down": "[",
    },
}


def load_settings() -> dict:
    data = deepcopy(DEFAULTS)
    source = SETTINGS_PATH if SETTINGS_PATH.exists() else LEGACY_SETTINGS
    saved_lang = None
    if source.exists():
        try:
            saved = json.loads(source.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                data.update({k: saved[k] for k in DEFAULTS if k in saved and k != "edit_shortcuts"})
                saved_shortcuts = saved.get("edit_shortcuts")
                if isinstance(saved_shortcuts, dict):
                    merged = dict(DEFAULTS["edit_shortcuts"])
                    merged.update({k: str(v) for k, v in saved_shortcuts.items() if k in merged})
                    data["edit_shortcuts"] = merged
                saved_lang = saved.get("ui_lang")
        except (OSError, json.JSONDecodeError):
            pass
    if saved_lang not in UI_LANG_CODES:
        data["ui_lang"] = detect_ui_lang()
    return data


def save_settings(data: dict) -> None:
    USER_DIR.mkdir(parents=True, exist_ok=True)
    clean = deepcopy(DEFAULTS)
    clean.update({k: data[k] for k in DEFAULTS if k in data})
    shortcuts = data.get("edit_shortcuts")
    if isinstance(shortcuts, dict):
        merged = dict(DEFAULTS["edit_shortcuts"])
        merged.update({k: str(v) for k, v in shortcuts.items() if k in merged})
        clean["edit_shortcuts"] = merged
    SETTINGS_PATH.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
