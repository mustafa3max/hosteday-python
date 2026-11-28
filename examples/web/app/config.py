"""Config path discovery for the HosteDay Auctions web example."""

from __future__ import annotations

import os
from pathlib import Path

WEB_ROOT: Path = Path(__file__).resolve().parents[1]
STATIC_DIR: Path = WEB_ROOT / "static"
SESSION_FILE: Path = WEB_ROOT / ".hosteday_web_session.json"


def resolve_hosteday_config_path() -> Path:
    """Locates ``hosteday_config.json`` in ``examples/web/``, ``examples/desktop/``, or ``examples/config/``."""
    env_override = os.environ.get("HOSTEDAY_WEB_CONFIG_PATH")
    if env_override:
        return Path(env_override)

    for candidate in (
        WEB_ROOT / "hosteday_config.json",
        WEB_ROOT.parent / "desktop" / "hosteday_config.json",
        WEB_ROOT.parent / "config" / "hosteday_config.json",
    ):
        if candidate.is_file():
            return candidate
    return WEB_ROOT / "hosteday_config.json"


def resolve_firebase_config_path() -> Path | None:
    """Locates optional ``firebase-config.json`` without modifying ``hosteday_config.json``."""
    env_override = os.environ.get("HOSTEDAY_WEB_FIREBASE_CONFIG_PATH")
    if env_override and Path(env_override).is_file():
        return Path(env_override)

    for candidate in (
        WEB_ROOT / "firebase-config.json",
        WEB_ROOT / "web" / "firebase-config.json",
        WEB_ROOT.parent / "desktop" / "firebase-config.json",
    ):
        if candidate.is_file():
            return candidate
    return None
