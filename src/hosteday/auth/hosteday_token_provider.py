"""Token provider protocol and Static / Storage-backed / Combined implementations."""

from __future__ import annotations

import json
from typing import Protocol, runtime_checkable

from hosteday.auth.hosteday_auth_storage import (
    HostedayAuthStorage,
    HostedayAuthStorageKeys,
)
from hosteday.auth.hosteday_session import HostedaySession


@runtime_checkable
class HostedayTokenProvider(Protocol):
    """Async provider returning the active bearer access token, or ``None``."""

    async def get_token(self) -> str | None:
        ...


class StaticHostedayTokenProvider:
    """Returns a fixed bearer token supplied by the caller."""

    def __init__(self, token: str | None) -> None:
        self._token = token

    async def get_token(self) -> str | None:
        return self._token


class HostedayAuthTokenProvider:
    """Reads the active bearer token from ``HostedayAuthStorage``."""

    def __init__(self, storage: HostedayAuthStorage) -> None:
        self._storage = storage

    async def get_token(self) -> str | None:
        direct = await self._storage.read(HostedayAuthStorageKeys.ACCESS_TOKEN)
        if direct and direct.strip():
            return direct.strip()

        serialized = await self._storage.read(HostedayAuthStorageKeys.SESSION)
        if not serialized or not serialized.strip():
            return None

        try:
            decoded = json.loads(serialized)
            if not isinstance(decoded, dict):
                return None
            session = HostedaySession.from_json(decoded)
            if session.is_expired:
                return None
            return session.access_token.strip() or None
        except (ValueError, json.JSONDecodeError):
            return None


class HostedayCombinedTokenProvider:
    """Reads from ``primary`` (auth storage) first, falling back to an external provider."""

    def __init__(
        self,
        *,
        primary: HostedayTokenProvider,
        fallback: HostedayTokenProvider | None = None,
    ) -> None:
        self._primary = primary
        self._fallback = fallback

    async def get_token(self) -> str | None:
        primary_token = await self._primary.get_token()
        if primary_token and primary_token.strip():
            return primary_token.strip()

        if self._fallback is not None:
            fallback_token = await self._fallback.get_token()
            if fallback_token and fallback_token.strip():
                return fallback_token.strip()

        return None
