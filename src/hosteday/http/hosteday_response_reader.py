"""Strict HosteDay JSON envelope validator and generic ``HostedayPage`` model."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Generic, NoReturn, TypeVar

from hosteday.exceptions import HostedayException

T = TypeVar("T")
U = TypeVar("U")


@dataclass(frozen=True)
class HostedayPage(Generic[T]):
    """One server-provided page of HosteDay records."""

    items: list[T]
    current_page: int
    per_page: int
    next_page_url: str | None = None
    previous_page_url: str | None = None
    from_index: int | None = None
    to_index: int | None = None
    total: int | None = None
    last_page: int | None = None

    @property
    def has_next_page(self) -> bool:
        """Whether the server supplied an informational next-page link."""
        return self.next_page_url is not None

    @property
    def has_previous_page(self) -> bool:
        """Whether the server supplied an informational previous-page link."""
        return self.previous_page_url is not None

    def map_items(self, transform: Callable[[T], U]) -> HostedayPage[U]:
        """Transforms each item in the page while preserving pagination metadata."""
        return HostedayPage(
            items=[transform(item) for item in self.items],
            current_page=self.current_page,
            per_page=self.per_page,
            next_page_url=self.next_page_url,
            previous_page_url=self.previous_page_url,
            from_index=self.from_index,
            to_index=self.to_index,
            total=self.total,
            last_page=self.last_page,
        )


class HostedayResponseReader:
    """Validates and unwraps the standard HosteDay resource envelopes without coercing record fields."""

    @classmethod
    def index(cls, response: Mapping[str, Any]) -> HostedayPage[dict[str, Any]]:
        """Reads and validates either a paginated or flat-list ``index`` response."""
        success = response.get("success")
        if success is False:
            cls._fail(response, "index operation failed")
        if "success" in response and success is not True:
            cls._fail(response, "index.success must be true")

        raw_data = response.get("data")

        # 1) Direct unpaginated list: {"success": true, "data": [...]}
        if isinstance(raw_data, list):
            if any(not isinstance(item, Mapping) for item in raw_data):
                cls._fail(response, "index.data must be a list of objects")
            items = [dict(item) for item in raw_data]
            count = len(items)
            return HostedayPage(
                items=items,
                current_page=1,
                per_page=max(count, 1),
                from_index=1 if count > 0 else 0,
                to_index=count,
                total=count,
                last_page=1,
            )

        # 2) Paginated envelope: {"success": true, "data": {"data": [...], "current_page": 1, ...}}
        if not isinstance(raw_data, Mapping):
            cls._fail(response, "index.data must be an object or a list of objects")

        data = raw_data
        raw_items = data.get("data")
        if not isinstance(raw_items, list) or any(
            not isinstance(item, Mapping) for item in raw_items
        ):
            cls._fail(response, "index.data.data must be a list of objects")

        for key in ("current_page", "per_page"):
            val = data.get(key)
            if type(val) is not int or val < 1:
                cls._fail(response, f"index.data.{key} must be a positive integer")

        for key in ("from", "to", "total", "last_page"):
            val = data.get(key)
            if val is not None and (type(val) is not int or val < 0):
                cls._fail(response, f"index.data.{key} must be an integer or null")

        for key in ("next_page_url", "prev_page_url"):
            val = data.get(key)
            if val is not None and (not isinstance(val, str) or not val.strip()):
                cls._fail(response, f"index.data.{key} must be a non-empty string or null")

        items = [dict(item) for item in raw_items]
        return HostedayPage(
            items=items,
            current_page=data["current_page"],
            per_page=data["per_page"],
            next_page_url=data.get("next_page_url"),
            previous_page_url=data.get("prev_page_url"),
            from_index=data.get("from"),
            to_index=data.get("to"),
            total=data.get("total"),
            last_page=data.get("last_page"),
        )

    @classmethod
    def show(cls, response: Mapping[str, Any]) -> dict[str, Any]:
        """Reads and strictly validates a single-record ``show`` response."""
        return dict(cls._extract_data(response, "show"))

    @classmethod
    def unwrap_record(cls, response: Mapping[str, Any]) -> dict[str, Any]:
        """Unwraps ``{"success": true, "data": {...}}`` to the record dict, or returns clean dict as-is."""
        if response.get("success") is False:
            cls._fail(response, "record operation failed")
        data = response.get("data")
        if isinstance(data, Mapping):
            return dict(data)
        return dict(response)

    @classmethod
    def unwrap_delete(cls, response: Mapping[str, Any]) -> dict[str, Any]:
        """Unwraps a delete response and ensures ``{"deleted": True, ...}``."""
        if response.get("success") is False:
            cls._fail(response, "delete operation failed")
        data = response.get("data")
        if isinstance(data, Mapping):
            return {"deleted": True, **dict(data)}
        if not response:
            return {"deleted": True}
        return {"deleted": True, **dict(response)}

    @classmethod
    def _extract_data(cls, response: Mapping[str, Any], operation: str) -> Mapping[str, Any]:
        success = response.get("success")
        if success is False:
            cls._fail(response, f"{operation} operation failed")
        if success is not True:
            cls._fail(response, f"{operation}.success must be true")

        data = response.get("data")
        if not isinstance(data, Mapping):
            cls._fail(response, f"{operation}.data must be an object")
        return data

    @staticmethod
    def _fail(response: Mapping[str, Any], detail: str) -> NoReturn:
        hosteday_error = HostedayException.from_response(response)
        raise HostedayException(
            f"Invalid Hosteday response: {detail}. {hosteday_error.message}",
            response=response,
            validation_errors=hosteday_error.validation_errors,
            error=ValueError(detail),
        )
