"""Typed + Mapping-compatible response model for HosteDay push notifications."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from types import MappingProxyType
from typing import Any


class HostedayNotificationResponse(Mapping[str, Any]):
    """Represents a HosteDay notification dispatch response with read-only Mapping compatibility."""

    def __init__(
        self,
        *,
        success: bool,
        message_id: str | None = None,
        error: str | None = None,
        data: Mapping[str, Any] | None = None,
        raw: Mapping[str, Any] | None = None,
    ) -> None:
        self.success: bool = success
        self.message_id: str | None = message_id
        self.error: str | None = error
        self.data: dict[str, Any] | None = dict(data) if data is not None else None

        if raw is not None:
            raw_dict = dict(raw)
        else:
            raw_dict = {"success": success}
            if message_id is not None:
                raw_dict["message_id"] = message_id
            if error is not None:
                raw_dict["error"] = error
            if data is not None:
                raw_dict["data"] = dict(data)
        self._raw: Mapping[str, Any] = MappingProxyType(raw_dict)

    @classmethod
    def from_json(cls, payload: Mapping[str, Any]) -> HostedayNotificationResponse:
        success = payload.get("success") is True
        raw_data = payload.get("data")
        data_dict = dict(raw_data) if isinstance(raw_data, Mapping) else None

        raw_msg_id = (
            payload.get("message_id")
            or payload.get("messageId")
            or (data_dict.get("message_id") if data_dict else None)
            or (data_dict.get("messageId") if data_dict else None)
        )
        raw_error = payload.get("error")
        if raw_error is None and not success:
            raw_error = payload.get("message") or "Notification dispatch failed."

        return cls(
            success=success,
            message_id=str(raw_msg_id) if raw_msg_id is not None else None,
            error=str(raw_error) if raw_error is not None else None,
            data=data_dict,
            raw=payload,
        )

    def __getitem__(self, key: str) -> Any:
        return self._raw[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._raw)

    def __len__(self) -> int:
        return len(self._raw)

    def to_json(self) -> dict[str, Any]:
        return dict(self._raw)

    def __repr__(self) -> str:
        return (
            f"HostedayNotificationResponse(success={self.success!r}, "
            f"message_id={self.message_id!r}, error={self.error!r}, data={self.data!r})"
        )
