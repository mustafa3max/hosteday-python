"""Normalized realtime event payload model."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class HostedayRealtimeEvent:
    """Represents a realtime event received through HosteDay WebSocket channels."""

    name: str
    channel_name: str
    payload: dict[str, Any]
    raw: Any = None

    @classmethod
    def from_raw(
        cls,
        *,
        name: str,
        channel_name: str,
        data: Any,
        raw: Any = None,
    ) -> HostedayRealtimeEvent:
        return cls(
            name=name,
            channel_name=channel_name,
            payload=_normalize_payload(data),
            raw=raw,
        )

    @property
    def data(self) -> dict[str, Any]:
        return self.payload

    def __getitem__(self, key: str) -> Any:
        return self.payload[key]

    def __contains__(self, key: object) -> bool:
        return key in self.payload

    @property
    def message(self) -> str | None:
        return self._string_value("message")

    @property
    def id(self) -> str | None:
        return self._string_value("id")

    @property
    def title(self) -> str | None:
        return self._string_value("title")

    @property
    def type(self) -> str | None:
        return self._string_value("type")

    @property
    def user(self) -> dict[str, Any] | None:
        val = self.payload.get("user")
        if isinstance(val, Mapping):
            return dict(val)
        return None

    @property
    def user_id(self) -> str | None:
        u = self.user
        if u is None or u.get("id") is None:
            return None
        return str(u["id"])

    @property
    def user_name(self) -> str | None:
        u = self.user
        if u is None or u.get("name") is None:
            return None
        return str(u["name"])

    @property
    def user_email(self) -> str | None:
        u = self.user
        if u is None or u.get("email") is None:
            return None
        return str(u["email"])

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "channel": self.channel_name,
            "payload": self.payload,
        }

    def _string_value(self, key: str) -> str | None:
        value = self.payload.get(key)
        if value is None:
            return None
        text = str(value).strip()
        return text if text else None


def _normalize_payload(data: Any) -> dict[str, Any]:
    if data is None:
        return {}
    if isinstance(data, Mapping):
        return dict(data)
    if isinstance(data, str):
        return _normalize_string_payload(data)
    return {"data": data}


def _normalize_string_payload(data: str, *, depth: int = 0) -> dict[str, Any]:
    trimmed = data.strip()
    if not trimmed:
        return {}
    try:
        decoded = json.loads(trimmed)
    except json.JSONDecodeError:
        return {"message": data}

    if decoded is None:
        return {}
    if isinstance(decoded, Mapping):
        return dict(decoded)
    if isinstance(decoded, str) and depth < 2:
        return _normalize_string_payload(decoded, depth=depth + 1)
    return {"data": decoded}
