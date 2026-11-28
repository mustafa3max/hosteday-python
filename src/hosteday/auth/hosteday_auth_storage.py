"""Auth storage protocol, canonical keys, and Memory/File/Keyring implementations."""

from __future__ import annotations

import asyncio
import importlib
import json
import os
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


class HostedayAuthStorageKeys:
    """Canonical storage keys shared across all HosteDay SDKs."""

    SESSION: str = "hosteday.auth.session"
    ACCESS_TOKEN: str = "hosteday.auth.access_token"


@runtime_checkable
class HostedayAuthStorage(Protocol):
    """Async key-value storage contract for persisting authentication sessions."""

    async def read(self, key: str) -> str | None:
        """Reads a stored value by key, returning ``None`` when absent."""
        ...

    async def write(self, key: str, value: str) -> None:
        """Persists ``value`` under ``key``."""
        ...

    async def delete(self, key: str) -> None:
        """Removes ``key`` if present."""
        ...


class MemoryHostedayAuthStorage:
    """In-memory ``HostedayAuthStorage`` implementation (default for tests & serverless)."""

    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    async def read(self, key: str) -> str | None:
        return self._store.get(key)

    async def write(self, key: str, value: str) -> None:
        self._store[key] = value

    async def delete(self, key: str) -> None:
        self._store.pop(key, None)


class JsonFileHostedayAuthStorage:
    """File-backed JSON storage with restrictive POSIX permissions (``0o600``)."""

    def __init__(self, path: str | Path) -> None:
        self._path: Path = Path(path)
        self._lock: asyncio.Lock = asyncio.Lock()

    def _load_sync(self) -> dict[str, str]:
        if not self._path.exists():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(raw, dict):
            return {}
        return {str(k): str(v) for k, v in raw.items() if v is not None}

    def _save_sync(self, data: dict[str, str]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        try:
            os.chmod(self._path, 0o600)
        except OSError:
            pass

    async def read(self, key: str) -> str | None:
        async with self._lock:
            data = await asyncio.to_thread(self._load_sync)
            return data.get(key)

    async def write(self, key: str, value: str) -> None:
        async with self._lock:
            data = await asyncio.to_thread(self._load_sync)
            data[key] = value
            await asyncio.to_thread(self._save_sync, data)

    async def delete(self, key: str) -> None:
        async with self._lock:
            data = await asyncio.to_thread(self._load_sync)
            if key in data:
                del data[key]
                await asyncio.to_thread(self._save_sync, data)


class KeyringHostedayAuthStorage:
    """OS-keyring backed storage (requires ``pip install hosteday_python[encrypted]``)."""

    def __init__(self, service_name: str = "hosteday_python") -> None:
        try:
            keyring: Any = importlib.import_module("keyring")
        except ImportError as exc:
            raise ImportError(
                "KeyringHostedayAuthStorage requires the 'encrypted' extra. "
                "Install it with: pip install hosteday_python[encrypted]"
            ) from exc
        self._keyring: Any = keyring
        self._service_name = service_name

    async def read(self, key: str) -> str | None:
        result = await asyncio.to_thread(
            self._keyring.get_password, self._service_name, key
        )
        return str(result) if result is not None else None

    async def write(self, key: str, value: str) -> None:
        await asyncio.to_thread(
            self._keyring.set_password, self._service_name, key, value
        )

    async def delete(self, key: str) -> None:
        def _delete() -> None:
            try:
                self._keyring.delete_password(self._service_name, key)
            except Exception:
                pass

        await asyncio.to_thread(_delete)
