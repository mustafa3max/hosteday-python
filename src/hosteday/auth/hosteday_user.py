"""Represents the currently authenticated HosteDay user with alias normalization."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any

_UNSET = object()


class HostedayUser:
    """Immutable authenticated user model preserving raw API attributes."""

    def __init__(
        self,
        *,
        id: str,
        email: str | None = None,
        display_name: str | None = None,
        email_verified: bool = False,
        photo_url: str | None = None,
        created_at: datetime | None = None,
        updated_at: datetime | None = None,
        data: Mapping[str, Any] | None = None,
    ) -> None:
        self.id: str = id
        self.email: str | None = email
        self.display_name: str | None = display_name
        self.email_verified: bool = email_verified
        self.photo_url: str | None = photo_url
        self.created_at: datetime | None = created_at
        self.updated_at: datetime | None = updated_at
        self.data: Mapping[str, Any] = MappingProxyType(dict(data) if data else {})

    @property
    def name(self) -> str | None:
        return self.display_name

    @property
    def avatar_url(self) -> str | None:
        return self.photo_url

    @property
    def is_email_verified(self) -> bool:
        return self.email_verified

    @property
    def has_email(self) -> bool:
        return bool(self.email and self.email.strip())

    @property
    def has_display_name(self) -> bool:
        return bool(self.display_name and self.display_name.strip())

    @property
    def has_photo_url(self) -> bool:
        return bool(self.photo_url and self.photo_url.strip())

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def __contains__(self, key: object) -> bool:
        return key in self.data

    @classmethod
    def from_json(cls, payload: Mapping[str, Any]) -> HostedayUser:
        normalized = dict(payload)
        user_id = _first_text(normalized, ("id", "user_id", "uuid"))
        if user_id is None:
            raise ValueError("Hosteday user response does not include an id.")

        return cls(
            id=user_id,
            email=_first_text(normalized, ("email",)),
            display_name=_first_text(
                normalized,
                ("name", "display_name", "displayName", "full_name", "fullName"),
            ),
            email_verified=_parse_email_verified(normalized),
            photo_url=_first_text(
                normalized,
                (
                    "avatar_url",
                    "avatarUrl",
                    "avatar",
                    "photo_url",
                    "photoUrl",
                    "image",
                    "image_url",
                    "imageUrl",
                ),
            ),
            created_at=_first_datetime(normalized, ("created_at", "createdAt")),
            updated_at=_first_datetime(normalized, ("updated_at", "updatedAt")),
            data=normalized,
        )

    def to_json(self) -> dict[str, Any]:
        result: dict[str, Any] = dict(self.data)
        result["id"] = self.id
        if self.email is not None:
            result["email"] = self.email
        if self.display_name is not None:
            result["name"] = self.display_name
        result["email_verified"] = self.email_verified
        if self.photo_url is not None:
            result["avatar_url"] = self.photo_url
        if self.created_at is not None:
            result["created_at"] = self.created_at.isoformat()
        if self.updated_at is not None:
            result["updated_at"] = self.updated_at.isoformat()
        return result

    def copy_with(
        self,
        *,
        id: str | None = None,
        email: Any = _UNSET,
        display_name: Any = _UNSET,
        email_verified: bool | None = None,
        photo_url: Any = _UNSET,
        created_at: Any = _UNSET,
        updated_at: Any = _UNSET,
        data: Mapping[str, Any] | None = None,
    ) -> HostedayUser:
        return HostedayUser(
            id=id if id is not None else self.id,
            email=self.email if email is _UNSET else email,
            display_name=self.display_name if display_name is _UNSET else display_name,
            email_verified=(
                email_verified if email_verified is not None else self.email_verified
            ),
            photo_url=self.photo_url if photo_url is _UNSET else photo_url,
            created_at=self.created_at if created_at is _UNSET else created_at,
            updated_at=self.updated_at if updated_at is _UNSET else updated_at,
            data=data if data is not None else self.data,
        )

    def __repr__(self) -> str:
        return (
            f"HostedayUser(id={self.id!r}, email={self.email!r}, "
            f"display_name={self.display_name!r}, email_verified={self.email_verified!r}, "
            f"photo_url={self.photo_url!r})"
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, HostedayUser):
            return NotImplemented
        return (
            self.id == other.id
            and self.email == other.email
            and self.display_name == other.display_name
            and self.email_verified == other.email_verified
            and self.photo_url == other.photo_url
        )


def _first_text(values: Mapping[str, Any], keys: Sequence[str]) -> str | None:
    for key in keys:
        value = values.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return None


def _first_datetime(values: Mapping[str, Any], keys: Sequence[str]) -> datetime | None:
    for key in keys:
        parsed = _to_datetime(values.get(key))
        if parsed is not None:
            return parsed
    return None


def _parse_email_verified(values: Mapping[str, Any]) -> bool:
    direct = values.get("email_verified")
    if direct is None:
        direct = values.get("emailVerified")
    if _to_bool(direct):
        return True

    verified_at = values.get("email_verified_at")
    if verified_at is None:
        verified_at = values.get("emailVerifiedAt")
    if verified_at is None:
        return False
    if isinstance(verified_at, str):
        return bool(verified_at.strip())
    return True


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if value is None:
        return False
    return str(value).strip().lower() in {"true", "1", "yes"}


def _to_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return datetime.fromtimestamp(value / 1000.0, tz=timezone.utc)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = f"{text[:-1]}+00:00"
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            return None
    return None
