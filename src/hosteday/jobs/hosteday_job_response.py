"""Typed + Mapping-compatible response model for HosteDay background jobs."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from types import MappingProxyType
from typing import Any


class HostedayJobResponse(Mapping[str, Any]):
    """Represents a background job response with read-only Mapping compatibility."""

    def __init__(
        self,
        *,
        raw: Mapping[str, Any],
        job_id: str | None = None,
        status: str | None = None,
        success: bool = True,
        message: str | None = None,
        payload: Mapping[str, Any] | None = None,
        data: Any = None,
    ) -> None:
        self._raw: Mapping[str, Any] = MappingProxyType(dict(raw))
        self.job_id: str | None = job_id
        self.status: str | None = status
        self.success: bool = success
        self.message: str | None = message
        self.payload: dict[str, Any] | None = dict(payload) if payload is not None else None
        self.data: Any = data

    @classmethod
    def from_json(cls, payload: Mapping[str, Any]) -> HostedayJobResponse:
        raw_status = payload.get("status")
        status_str = str(raw_status) if raw_status is not None else None
        is_success = payload.get("success") is True or (
            status_str is not None and status_str != "failed"
        )

        raw_payload = payload.get("payload")
        payload_dict = dict(raw_payload) if isinstance(raw_payload, Mapping) else None

        raw_id = payload.get("job_id")
        if raw_id is None:
            raw_id = payload.get("id")
        if raw_id is None:
            raw_id = payload.get("jobId")

        raw_message = payload.get("message")
        return cls(
            raw=payload,
            job_id=str(raw_id) if raw_id is not None else None,
            status=status_str,
            success=is_success,
            message=str(raw_message) if raw_message is not None else None,
            payload=payload_dict,
            data=payload.get("data"),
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
            f"HostedayJobResponse(job_id={self.job_id!r}, status={self.status!r}, "
            f"success={self.success!r}, message={self.message!r})"
        )
