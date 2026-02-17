"""Lightweight i18n module for TIC UI strings.

Usage:
    from timod_manager.i18n import init as i18n_init, t

    i18n_init("en")  # Called once at startup
    label = t("account.title")  # "Account"
    msg = t("share.last_upload_turn", turn=5, time="14:30")  # "Turn 5 at 14:30"
"""

import json
from pathlib import Path

_translations: dict[str, str] = {}
_language: str = "en"


def init(language: str = "en") -> None:
    """Load translation file. Called once at app startup."""
    global _translations, _language
    _language = language
    i18n_dir = Path(__file__).parent
    path = i18n_dir / f"{language}.json"
    if not path.exists():
        path = i18n_dir / "en.json"  # fallback
    with open(path, "r", encoding="utf-8") as f:
        _translations = json.load(f)


def t(key: str, **kwargs) -> str:
    """Get translated string. Falls back to key if missing."""
    text = _translations.get(key, key)
    if kwargs:
        return text.format(**kwargs)
    return text


def get_language() -> str:
    """Return current language code."""
    return _language
