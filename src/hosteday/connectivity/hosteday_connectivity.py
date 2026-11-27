"""Hybrid connectivity monitor combining periodic active probes and passive HTTP hooks."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import httpx

from hosteday.config.hosteday_config import HostedayConfig
from hosteday.reactive.observable_state import ObservableState


class HostedayConnectivity:
    """Monitors connectivity to HosteDay via active probing (every 4.0s, 3.0s timeout) and passive HTTP callbacks."""

    DEFAULT_CHECK_INTERVAL: float = 4.0
    DEFAULT_PROBE_TIMEOUT: float = 3.0
    FALLBACK_PROBE_URL: str = "https://hosteday.com"

    def __init__(
        self,
        *,
        config: HostedayConfig,
        probe_client: httpx.AsyncClient | None = None,
        check_interval: float = DEFAULT_CHECK_INTERVAL,
        probe_timeout: float = DEFAULT_PROBE_TIMEOUT,
        initial_connected: bool = True,
        enable_active_probe: bool = True,
    ) -> None:
        self.config = config
        self._check_interval = check_interval
        self._probe_timeout = probe_timeout
        self._enable_active_probe = enable_active_probe
        self._owns_client = probe_client is None
        self._probe_client: httpx.AsyncClient | None = probe_client
        self._status = ObservableState(initial_connected, distinct_until_changed=True)
        self._probe_task: asyncio.Task[None] | None = None
        self._disposed: bool = False

    @property
    def is_connected(self) -> bool:
        return self._status.value

    def on_status_change(self) -> AsyncIterator[bool]:
        """Async iterator emitting distinct connectivity changes (True=online, False=offline)."""
        return self._status.stream(replay_current=True)

    def start(self) -> None:
        """Starts periodic active probing if enabled and an event loop is running."""
        if self._disposed or not self._enable_active_probe:
            return
        if self._probe_task is not None and not self._probe_task.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._probe_task = loop.create_task(self._probe_loop())

    def report_success(self) -> None:
        """Passive hook invoked by ``HostedayHttpClient`` upon any HTTP response."""
        if not self._disposed:
            self._status.emit(True)

    def report_failure(self, _error: object = None) -> None:
        """Passive hook invoked by ``HostedayHttpClient`` upon network/timeout failure."""
        if not self._disposed:
            self._status.emit(False)

    def update_status(self, is_online: bool) -> None:
        if not self._disposed:
            self._status.emit(is_online)

    async def check_now(self) -> bool:
        """Runs an immediate active reachability probe against ``config.base_url`` (with fallback)."""
        if self._disposed:
            return self.is_connected

        primary_url = self.config.base_url.strip() or self.FALLBACK_PROBE_URL
        reachable = await self._probe_single_url(primary_url)

        is_local = any(
            marker in primary_url for marker in ("localhost", "127.0.0.1", "10.0.2.2")
        )
        if not reachable and primary_url != self.FALLBACK_PROBE_URL and not is_local:
            reachable = await self._probe_single_url(self.FALLBACK_PROBE_URL)

        self.update_status(reachable)
        return reachable

    async def _probe_single_url(self, url: str) -> bool:
        client = self._ensure_probe_client()
        headers = self.config.default_headers
        try:
            resp = await client.head(
                url,
                headers=headers,
                timeout=self._probe_timeout,
                follow_redirects=False,
            )
            return resp.status_code > 0
        except httpx.HTTPError:
            try:
                resp = await client.get(
                    url,
                    headers=headers,
                    timeout=self._probe_timeout,
                    follow_redirects=False,
                )
                return resp.status_code > 0
            except httpx.HTTPError:
                return False

    def _ensure_probe_client(self) -> httpx.AsyncClient:
        if self._probe_client is None:
            self._probe_client = httpx.AsyncClient(timeout=self._probe_timeout)
        return self._probe_client

    async def _probe_loop(self) -> None:
        try:
            while not self._disposed:
                await asyncio.sleep(self._check_interval)
                if self._disposed:
                    break
                await self.check_now()
        except asyncio.CancelledError:
            return

    async def dispose(self) -> None:
        """Cancels periodic probing and releases the internal HTTP probe client."""
        if self._disposed:
            return
        self._disposed = True
        if self._probe_task is not None and not self._probe_task.done():
            self._probe_task.cancel()
            try:
                await self._probe_task
            except asyncio.CancelledError:
                pass
            self._probe_task = None

        if self._owns_client and self._probe_client is not None:
            await self._probe_client.aclose()
            self._probe_client = None

        await self._status.close()
