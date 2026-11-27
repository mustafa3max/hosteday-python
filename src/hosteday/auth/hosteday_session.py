"""Represents an authenticated HosteDay user session and parses Laravel auth responses."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from hosteday.auth.hosteday_user import HostedayUser


@dataclass(frozen=True)
class HostedaySession:
    """Authenticated user session with bearer access token and optional expiry."""

    user: HostedayUser
    access_token: str
    refresh_token: str | None = None
    token_type: str = "Bearer"
    expires_at: datetime | None = None

    @property
    def is_expired(self) -> bool:
        """Returns whether the session token has expired."""
        if self.expires_at is None:
            return False
        expiry = (
            self.expires_at
            if self.expires_at.tzinfo is not None
            else self.expires_at.replace(tzinfo=timezone.utc)
        )
        return expiry < datetime.now(timezone.utc)

    @classmethod
    def from_json(cls, payload: Mapping[str, Any]) -> HostedaySession:
        """Restores a session from persisted storage JSON."""
        user_data = _as_dict(payload.get("user"))
        if user_data is None:
            raise ValueError("Stored Hosteday session does not include user data.")

        access_token = _first_text([payload], ("access_token", "accessToken", "token"))
        if access_token is None:
            raise ValueError("Stored Hosteday session does not include an access token.")

        return cls(
            user=HostedayUser.from_json(user_data),
            access_token=access_token,
            refresh_token=_first_text([payload], ("refresh_token", "refreshToken")),
            token_type=_first_text([payload], ("token_type", "tokenType")) or "Bearer",
            expires_at=_parse_date(payload.get("expires_at") or payload.get("expiresAt")),
        )

    @classmethod
    def from_auth_response(cls, response: Mapping[str, Any]) -> HostedaySession:
        """Parses common Laravel auth shapes: ``{token, user}``, ``{access_token, user}``, or ``{data: {...}}``."""
        root = dict(response)
        data = _as_dict(root.get("data"))
        sources: list[Mapping[str, Any]] = [data, root] if data is not None else [root]

        user_data = (
            (_as_dict(data.get("user")) if data is not None else None)
            or _as_dict(root.get("user"))
            or (data if _looks_like_user(data) else None)
            or (root if _looks_like_user(root) else None)
        )
        if user_data is None:
            raise ValueError("Authentication response does not include user data.")

        access_token = _first_text(sources, ("access_token", "accessToken", "token"))
        if access_token is None:
            raise ValueError("Authentication response does not include an access token.")

        expires_at = _parse_date(
            _first_value(sources, ("expires_at", "expiresAt"))
        ) or _expires_at_from_seconds(_first_value(sources, ("expires_in", "expiresIn")))

        return cls(
            user=HostedayUser.from_json(user_data),
            access_token=access_token,
            refresh_token=_first_text(sources, ("refresh_token", "refreshToken")),
            token_type=_first_text(sources, ("token_type", "tokenType")) or "Bearer",
            expires_at=expires_at,
        )

    def to_json(self) -> dict[str, Any]:
        expires_iso: str | None = None
        if self.expires_at is not None:
            dt = (
                self.expires_at.astimezone(timezone.utc)
                if self.expires_at.tzinfo is not None
                else self.expires_at.replace(tzinfo=timezone.utc)
            )
            expires_iso = dt.isoformat()

        return {
            "user": self.user.to_json(),
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "token_type": self.token_type,
            "expires_at": expires_iso,
        }

    def copy_with(
        self,
        *,
        user: HostedayUser | None = None,
        access_token: str | None = None,
        refresh_token: str | None = None,
        token_type: str | None = None,
        expires_at: datetime | None = None,
    ) -> HostedaySession:
        return HostedaySession(
            user=user if user is not None else self.user,
            access_token=access_token if access_token is not None else self.access_token,
            refresh_token=refresh_token if refresh_token is not None else self.refresh_token,
            token_type=token_type if token_type is not None else self.token_type,
            expires_at=expires_at if expires_at is not None else self.expires_at,
        )


def _as_dict(value: Any) -> dict[str, Any] | None:
    if isinstance(value, Mapping):
        return dict(value)
    return None


def _looks_like_user(value: Mapping[str, Any] | None) -> bool:
    if value is None:
        return False
    return "id" in value or "user_id" in value or "uuid" in value


def _first_value(sources: Sequence[Mapping[str, Any]], keys: Sequence[str]) -> Any:
    for source in sources:
        for key in keys:
            if key in source and source[key] is not None:
                return source[key]
    return None


def _first_text(sources: Sequence[Mapping[str, Any]], keys: Sequence[str]) -> str | None:
    value = _first_value(sources, keys)
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _parse_date(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return (
            value.astimezone(timezone.utc)
            if value.tzinfo is not None
            else value.replace(tzinfo=timezone.utc)
        )
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return (
        parsed.astimezone(timezone.utc)
        if parsed.tzinfo is not None
        else parsed.replace(tzinfo=timezone.utc)
    )


def _expires_at_from_seconds(value: Any) -> datetime | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    return datetime.now(timezone.utc) + timedelta(seconds=seconds)
