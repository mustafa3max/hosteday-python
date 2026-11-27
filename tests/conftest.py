"""Shared pytest fixtures and deterministic in-memory WebSocket / HTTP test doubles."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from hosteday import Hosteday, HostedayConfig


class FakeWebSocket:
    """In-memory WebSocket double for deterministic Pusher v7 protocol testing."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.sent_raw: list[str] = []
        self.closed: bool = False
        self.close_code: int | None = None
        self.close_reason: str = ""
        self._incoming: asyncio.Queue[str | BaseException] = asyncio.Queue()

    async def send(self, message: str) -> None:
        self.sent_raw.append(message)
        try:
            self.sent.append(json.loads(message))
        except json.JSONDecodeError:
            self.sent.append({"raw": message})

    async def recv(self) -> str:
        item = await self._incoming.get()
        if isinstance(item, BaseException):
            raise item
        return item

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed = True
        self.close_code = code
        self.close_reason = reason
        self._incoming.put_nowait(ConnectionError("socket closed"))

    def push_server_frame(self, frame: dict[str, Any]) -> None:
        self._incoming.put_nowait(json.dumps(frame))

    def fail(self, exc: BaseException) -> None:
        self._incoming.put_nowait(exc)


@pytest.fixture
def sample_config() -> HostedayConfig:
    return HostedayConfig(
        project_domain="demo.hosteday.com",
        api_token="proj_token_123",
        pusher_key="reverb_key_123",
        realtime_host="ws3.hosteday.com",
        realtime_scheme="wss",
        realtime_port=8080,
    )


def make_mock_http_client(
    handler: Callable[[httpx.Request], httpx.Response],
) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
async def reset_hosteday_singleton() -> Any:
    """Guarantees every test starts and finishes with a clean ``Hosteday`` singleton."""
    await Hosteday.dispose()
    yield
    await Hosteday.dispose()
