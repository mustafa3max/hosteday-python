"""Represents feature flags and plan entitlements for a HosteDay application."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any


class HostedayFeatures:
    """Plan entitlements and feature flags for a HosteDay project."""

    DEFAULT_FEATURES: Mapping[str, bool] = MappingProxyType(
        {
            "push_notifications": True,
            "realtime_websockets": True,
            "database_management": True,
        }
    )

    def __init__(self, features: Mapping[str, bool] | None = None) -> None:
        if features is None:
            self._features: Mapping[str, bool] = self.DEFAULT_FEATURES
        else:
            self._features = MappingProxyType(dict(features))

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> HostedayFeatures:
        """Parses feature flags flexibly from booleans, numbers, or strings."""
        parsed: dict[str, bool] = {}
        for key, value in data.items():
            if isinstance(value, bool):
                parsed[str(key)] = value
            elif isinstance(value, (int, float)):
                parsed[str(key)] = value != 0
            elif isinstance(value, str):
                lower = value.strip().lower()
                parsed[str(key)] = lower in {"true", "1"}
        return cls(parsed)

    @classmethod
    def from_file(cls, path: str | Path) -> HostedayFeatures:
        """Loads feature flags from a JSON file."""
        file_path = Path(path)
        raw = json.loads(file_path.read_text(encoding="utf-8"))
        if not isinstance(raw, Mapping):
            raise ValueError(f"Expected a JSON object in features file '{file_path}'.")
        return cls.from_dict(raw)

    def is_enabled(self, key: str, *, default: bool = True) -> bool:
        """Checks whether a feature key is enabled, falling back to ``default``."""
        return self._features.get(key, default)

    @property
    def is_notifications_enabled(self) -> bool:
        return self.is_enabled("push_notifications")

    @property
    def is_realtime_enabled(self) -> bool:
        return self.is_enabled("realtime_websockets")

    @property
    def is_database_enabled(self) -> bool:
        return self.is_enabled("database_management")

    def to_dict(self) -> dict[str, bool]:
        """Returns a mutable copy of all registered feature flags."""
        return dict(self._features)

    def __repr__(self) -> str:
        return f"HostedayFeatures({dict(self._features)!r})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, HostedayFeatures):
            return NotImplemented
        return dict(self._features) == dict(other._features)
