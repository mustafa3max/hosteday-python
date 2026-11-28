"""Pusher v7 / Laravel Reverb asyncio WebSocket client with heartbeat and auto-reconnect."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx

from hosteday._version import __version__
from hosteday.auth.hosteday_auth_storage import (
    HostedayAuthStorage,
    HostedayAuthStorageKeys,
)
from hosteday.auth.hosteday_token_provider import HostedayTokenProvider
from hosteday.config.hosteday_config import HostedayConfig
from hosteday.config.hosteday_url_resolver import HostedayUrlResolver
from hosteday.exceptions import HostedayException
from hosteday.reactive.observable_state import ObservableState
from hosteday.realtime.connection_state import RealtimeConnectionState
from hosteday.realtime.hosteday_channel import (
    ChannelSubscription,
    HostedayChannel,
    PresenceChannel,
)
from hosteday.realtime.hosteday_channel_auth import HostedayChannelAuthorizationDelegate
from hosteday.realtime.hosteday_channel_type import (
    HostedayChannelType,
    infer_channel_type,
    normalize_channel_name,
)
from hosteday.realtime.hosteday_realtime_event import HostedayRealtimeEvent

HostedayRealtimeCallback = Callable[[HostedayRealtimeEvent], Any]


class WebSocketProtocol(Protocol):
    """Minimal WebSocket interface compatible with ``websockets`` and test doubles."""

    async def send(self, message: str) -> None:
        ...

    async def recv(self) -> str | bytes:
        ...

    async def close(self, code: int = 1000, reason: str = "") -> None:
        ...


WebSocketConnector = Callable[[str], Awaitable[WebSocketProtocol]]


async def _default_ws_connector(uri: str) -> WebSocketProtocol:
    import websockets

    return await websockets.connect(uri, ping_interval=None, ping_timeout=None)


class HostedayRealtimeClient:
    """Manages HosteDay Pusher v7 / Laravel Reverb WebSocket connections and channels."""

    DEFAULT_ACTIVITY_SECONDS: float = 120.0
    WAIT_FOR_PONG_SECONDS: float = 30.0
    MIN_RECONNECT_DELAY_SECONDS: float = 1.0
    MAX_RECONNECT_DELAY_SECONDS: float = 30.0

    def __init__(
        self,
        *,
        config: HostedayConfig,
        token_provider: HostedayTokenProvider | None = None,
        auth_storage: HostedayAuthStorage | None = None,
        headers_callback: Callable[[], Awaitable[Mapping[str, str]]] | None = None,
        http_client: httpx.AsyncClient | None = None,
        ws_connector: WebSocketConnector | None = None,
        activity_timeout: float = DEFAULT_ACTIVITY_SECONDS,
        pong_timeout: float = WAIT_FOR_PONG_SECONDS,
        min_reconnect_delay: float = MIN_RECONNECT_DELAY_SECONDS,
        max_reconnect_delay: float = MAX_RECONNECT_DELAY_SECONDS,
    ) -> None:
        self.config = config
        self.token_provider = token_provider
        self.auth_storage = auth_storage
        self.headers_callback = headers_callback
        self._http_client = http_client
        self._ws_connector: WebSocketConnector = ws_connector or _default_ws_connector

        self._default_activity_timeout = activity_timeout
        self._activity_timeout = activity_timeout
        self._pong_timeout = pong_timeout
        self._min_reconnect_delay = min_reconnect_delay
        self._max_reconnect_delay = max_reconnect_delay
        self._reconnect_delay = min_reconnect_delay

        self._auth_delegate = HostedayChannelAuthorizationDelegate(
            authorization_endpoint=config.uri(config.broadcasting_auth_path),
            headers_builder=self.build_authorization_headers,
            http_client=http_client,
        )

        self._channels: dict[str, HostedayChannel] = {}
        self._subscriptions: dict[str, list[ChannelSubscription]] = {}
        self._subscribed_or_pending: set[str] = set()

        self._ws: WebSocketProtocol | None = None
        self._socket_id: str | None = None
        self._last_error: str | None = None
        self._last_activity: float = time.monotonic()
        self._manual_disconnect: bool = False

        self._connection_state = ObservableState(
            RealtimeConnectionState.DISCONNECTED,
            distinct_until_changed=True,
        )
        self._is_connected_state = ObservableState(False, distinct_until_changed=True)
        self._error_state: ObservableState[str | None] = ObservableState(None)

        self._receive_task: asyncio.Task[None] | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._pong_task: asyncio.Task[None] | None = None
        self._reconnect_task: asyncio.Task[None] | None = None

    @property
    def connection_state(self) -> RealtimeConnectionState:
        return self._connection_state.value

    @property
    def is_connected(self) -> bool:
        return self._is_connected_state.value

    @property
    def socket_id(self) -> str | None:
        return self._socket_id

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def on_connection_state_changed(self) -> AsyncIterator[bool]:
        return self._is_connected_state.stream(replay_current=True)

    def on_error(self) -> AsyncIterator[str | None]:
        return self._error_state.stream(replay_current=False)

    @property
    def resolved_host(self) -> str:
        return HostedayUrlResolver.normalize_realtime_host(self.config.realtime_host)

    @property
    def resolved_port(self) -> int:
        return HostedayUrlResolver.resolve_realtime_port(
            scheme=self.config.realtime_scheme,
            host=self.resolved_host,
            port=self.config.realtime_port,
        )

    @property
    def resolved_websocket_uri(self) -> str:
        scheme = self.config.realtime_scheme.lower()
        host = self.resolved_host
        port = self.resolved_port
        key = self.config.pusher_key.strip()
        query = urlencode(
            {
                "protocol": "7",
                "client": "hosteday-python",
                "version": __version__,
                "flash": "false",
            }
        )
        return f"{scheme}://{host}:{port}/app/{key}?{query}"

    async def connect(self) -> None:
        """Opens the WebSocket connection to Laravel Reverb / Pusher v7."""
        if self._ws is not None and self.connection_state in {
            RealtimeConnectionState.CONNECTED,
            RealtimeConnectionState.CONNECTING,
        }:
            return

        if not self.resolved_host:
            msg = "Missing realtime host. Configure realtime_host before connecting realtime."
            self._report_error(msg)
            raise HostedayException(msg)

        if not self.config.pusher_key.strip():
            msg = "Missing Pusher key. Configure realtime_app_key before connecting realtime."
            self._report_error(msg)
            raise HostedayException(msg)

        self._manual_disconnect = False
        self._connection_state.emit(RealtimeConnectionState.CONNECTING)

        try:
            self._ws = await self._ws_connector(self.resolved_websocket_uri)
        except Exception as exc:
            self._report_error(
                f"WebSocket connection error ({self.resolved_host}:{self.resolved_port}): {exc}"
            )
            self._schedule_reconnect()
            raise HostedayException(
                f"Failed to connect to Hosteday realtime: {exc}",
                error=exc,
            ) from exc

        self._last_activity = time.monotonic()
        self._reconnect_delay = self._min_reconnect_delay
        self._receive_task = asyncio.create_task(self._receive_loop())
        self._start_heartbeat()

    async def disconnect(self) -> None:
        """Cancels listeners, unsubscribes channels, and closes the WebSocket cleanly."""
        self._manual_disconnect = True
        await self._cancel_background_tasks()

        for subs in self._subscriptions.values():
            for sub in subs:
                sub.cancel()
        self._subscriptions.clear()

        if self._ws is not None:
            for ch_name in list(self._channels.keys()):
                try:
                    await self._send_raw(
                        json.dumps(
                            {"event": "pusher:unsubscribe", "data": {"channel": ch_name}}
                        )
                    )
                except Exception:
                    pass
            try:
                await self._ws.close(1000, "Client disconnect")
            except Exception:
                pass
            self._ws = None

        for channel in self._channels.values():
            channel.clear_listeners()
        self._channels.clear()
        self._subscribed_or_pending.clear()

        self._socket_id = None
        self._connection_state.emit(RealtimeConnectionState.DISCONNECTED)
        self._is_connected_state.emit(False)

    # ------------------------------------------------------------------
    # Channel Accessors & Subscription APIs
    # ------------------------------------------------------------------

    def public_channel(self, channel_name: str) -> HostedayChannel:
        normalized = normalize_channel_name(channel_name, HostedayChannelType.PUBLIC)
        return self._get_or_create_channel(normalized, HostedayChannelType.PUBLIC)

    def private_channel(self, channel_name: str) -> HostedayChannel:
        normalized = normalize_channel_name(channel_name, HostedayChannelType.PRIVATE)
        return self._get_or_create_channel(normalized, HostedayChannelType.PRIVATE)

    def presence_channel(self, channel_name: str) -> PresenceChannel:
        normalized = normalize_channel_name(channel_name, HostedayChannelType.PRESENCE)
        channel = self._get_or_create_channel(normalized, HostedayChannelType.PRESENCE)
        if not isinstance(channel, PresenceChannel):
            raise HostedayException(
                f'A different channel type is already registered for "{normalized}".'
            )
        return channel

    def private_encrypted_channel(self, channel_name: str) -> HostedayChannel:
        normalized = normalize_channel_name(channel_name, HostedayChannelType.PRIVATE_ENCRYPTED)
        return self._get_or_create_channel(normalized, HostedayChannelType.PRIVATE_ENCRYPTED)

    def channel(
        self,
        channel_name: str,
        *,
        channel_type: HostedayChannelType = HostedayChannelType.PUBLIC,
    ) -> HostedayChannel:
        if channel_type is HostedayChannelType.PUBLIC:
            return self.public_channel(channel_name)
        if channel_type is HostedayChannelType.PRIVATE:
            return self.private_channel(channel_name)
        if channel_type is HostedayChannelType.PRESENCE:
            return self.presence_channel(channel_name)
        return self.private_encrypted_channel(channel_name)

    def get_channel(
        self,
        channel_name: str,
        *,
        channel_type: HostedayChannelType = HostedayChannelType.PUBLIC,
    ) -> HostedayChannel | None:
        normalized = normalize_channel_name(channel_name, channel_type)
        return self._channels.get(normalized)

    async def subscribe_public(self, channel_name: str) -> HostedayChannel:
        ch = self.public_channel(channel_name)
        await self._subscribe_channel_if_connected(ch)
        return ch

    async def subscribe_private(self, channel_name: str) -> HostedayChannel:
        if not self.is_connected and self._ws is None:
            await self.connect()
        ch = self.private_channel(channel_name)
        await self._subscribe_channel_if_connected(ch)
        return ch

    async def subscribe_presence(self, channel_name: str) -> PresenceChannel:
        if not self.is_connected and self._ws is None:
            await self.connect()
        ch = self.presence_channel(channel_name)
        await self._subscribe_channel_if_connected(ch)
        return ch

    async def subscribe_private_encrypted(self, channel_name: str) -> HostedayChannel:
        if not self.is_connected and self._ws is None:
            await self.connect()
        ch = self.private_encrypted_channel(channel_name)
        await self._subscribe_channel_if_connected(ch)
        return ch

    async def listen(
        self,
        *,
        channel: str,
        event: str,
        on_event: HostedayRealtimeCallback,
        channel_type: HostedayChannelType = HostedayChannelType.PUBLIC,
    ) -> ChannelSubscription:
        ch = self.channel(channel, channel_type=channel_type)
        sub = ch.bind(event, on_event)
        self._track_subscription(ch.name, sub)
        await self._subscribe_channel_if_connected(ch)
        return sub

    async def listen_public(
        self,
        *,
        channel: str,
        event: str,
        on_event: HostedayRealtimeCallback,
    ) -> ChannelSubscription:
        return await self.listen(
            channel=channel,
            event=event,
            on_event=on_event,
            channel_type=HostedayChannelType.PUBLIC,
        )

    async def listen_private(
        self,
        *,
        channel: str,
        event: str,
        on_event: HostedayRealtimeCallback,
    ) -> ChannelSubscription:
        return await self.listen(
            channel=channel,
            event=event,
            on_event=on_event,
            channel_type=HostedayChannelType.PRIVATE,
        )

    async def listen_presence(
        self,
        *,
        channel: str,
        event: str,
        on_event: HostedayRealtimeCallback,
    ) -> ChannelSubscription:
        return await self.listen(
            channel=channel,
            event=event,
            on_event=on_event,
            channel_type=HostedayChannelType.PRESENCE,
        )

    async def listen_private_encrypted(
        self,
        *,
        channel: str,
        event: str,
        on_event: HostedayRealtimeCallback,
    ) -> ChannelSubscription:
        return await self.listen(
            channel=channel,
            event=event,
            on_event=on_event,
            channel_type=HostedayChannelType.PRIVATE_ENCRYPTED,
        )

    async def listen_presence_members_list(
        self,
        *,
        channel: str,
        on_event: HostedayRealtimeCallback,
    ) -> ChannelSubscription:
        """Listens for initial presence members; immediately replays snapshot if already subscribed."""
        presence = self.presence_channel(channel)
        sub = presence.bind("pusher:subscription_succeeded", on_event)
        self._track_subscription(presence.name, sub)

        if presence.is_subscribed:
            snapshot = presence.build_presence_snapshot_payload()
            event = HostedayRealtimeEvent.from_raw(
                name="pusher:subscription_succeeded",
                channel_name=presence.name,
                data=snapshot,
            )
            loop = asyncio.get_running_loop()
            loop.call_soon(self._invoke_callback, on_event, event)

        await self._subscribe_channel_if_connected(presence)
        return sub

    async def listen_presence_member_added(
        self,
        *,
        channel: str,
        on_event: HostedayRealtimeCallback,
    ) -> ChannelSubscription:
        return await self.listen_presence(
            channel=channel,
            event="pusher:member_added",
            on_event=on_event,
        )

    async def listen_presence_member_removed(
        self,
        *,
        channel: str,
        on_event: HostedayRealtimeCallback,
    ) -> ChannelSubscription:
        return await self.listen_presence(
            channel=channel,
            event="pusher:member_removed",
            on_event=on_event,
        )

    async def unsubscribe(
        self,
        channel_name: str,
        *,
        channel_type: HostedayChannelType | None = None,
    ) -> None:
        trimmed = channel_name.strip()
        if not trimmed:
            return

        effective_type = channel_type or infer_channel_type(trimmed)
        primary = normalize_channel_name(trimmed, effective_type)
        candidates = [primary, trimmed]
        if not trimmed.startswith(("presence-", "private-")):
            candidates.extend(
                [f"presence-{trimmed}", f"private-{trimmed}", f"private-encrypted-{trimmed}"]
            )

        resolved_key = primary
        for candidate in candidates:
            if candidate in self._channels or candidate in self._subscriptions:
                resolved_key = candidate
                break

        subs = self._subscriptions.pop(resolved_key, [])
        for sub in subs:
            sub.cancel()

        removed = self._channels.pop(resolved_key, None)
        self._subscribed_or_pending.discard(resolved_key)
        if removed is not None:
            removed.clear_listeners()
            if self.is_connected and self._ws is not None:
                await self._send_raw(
                    json.dumps(
                        {"event": "pusher:unsubscribe", "data": {"channel": resolved_key}}
                    )
                )

    async def send_client_event(
        self,
        *,
        channel_name: str,
        event_name: str,
        data: Mapping[str, Any],
    ) -> None:
        if not self.is_connected or self._ws is None:
            raise HostedayException("Realtime client is not connected. Call connect() first.")
        await self._send_raw(
            json.dumps(
                {
                    "event": event_name,
                    "channel": channel_name,
                    "data": dict(data),
                }
            )
        )

    async def build_authorization_headers(self) -> dict[str, str]:
        """Builds dynamic HTTP headers for ``/api/broadcasting/auth-manual``."""
        if self.headers_callback is not None:
            return dict(await self.headers_callback())

        headers: dict[str, str] = {
            "Accept": "application/json",
            **self.config.default_headers,
        }
        api_token = self.config.api_token.strip() if self.config.api_token else ""
        if api_token:
            headers["X-Api-Token"] = api_token
            if self.config.api_token_header:
                headers[self.config.api_token_header] = api_token

        token: str | None = None
        if self.token_provider is not None:
            token = await self.token_provider.get_token()
        if not token and self.auth_storage is not None:
            token = await self.auth_storage.read(HostedayAuthStorageKeys.ACCESS_TOKEN)

        if token and token.strip():
            headers["Authorization"] = f"Bearer {token.strip()}"

        return headers

    # ------------------------------------------------------------------
    # Internal Pusher v7 Protocol Engine
    # ------------------------------------------------------------------

    async def handle_incoming_message(self, raw_message: str) -> None:
        """Processes a single Pusher v7 JSON frame (public for deterministic unit testing)."""
        self._last_activity = time.monotonic()
        if self._pong_task is not None and not self._pong_task.done():
            self._pong_task.cancel()
            self._pong_task = None

        try:
            frame = json.loads(raw_message)
        except json.JSONDecodeError:
            return

        if not isinstance(frame, Mapping):
            return

        raw_event = frame.get("event")
        if not isinstance(raw_event, str) or not raw_event:
            return

        event_name = self._normalize_event_name(raw_event)
        channel_name = frame.get("channel")
        data = frame.get("data")

        if event_name == "pusher:connection_established":
            parsed = HostedayRealtimeEvent.from_raw(
                name=event_name,
                channel_name="",
                data=data,
            ).payload
            sid = parsed.get("socket_id")
            if sid is not None and str(sid).strip():
                self._socket_id = str(sid).strip()

            server_timeout = parsed.get("activity_timeout")
            if isinstance(server_timeout, (int, float)) and server_timeout > 0:
                self._activity_timeout = min(
                    float(server_timeout), self._default_activity_timeout
                )
            else:
                self._activity_timeout = self._default_activity_timeout

            self._last_error = None
            self._reconnect_delay = self._min_reconnect_delay
            self._connection_state.emit(RealtimeConnectionState.CONNECTED)
            self._is_connected_state.emit(True)
            await self._resubscribe_all_channels()
            return

        if event_name == "pusher:pong":
            return

        if event_name == "pusher:error":
            err_detail = HostedayRealtimeEvent.from_raw(
                name=event_name,
                channel_name=str(channel_name or ""),
                data=data,
            ).payload
            code = err_detail.get("code")
            msg = err_detail.get("message") or data
            code_part = f" (code {code})" if code is not None else ""
            ch_part = f" on {channel_name}" if channel_name else ""
            self._report_error(f"Pusher/Reverb server error{code_part}{ch_part}: {msg}")
            return

        if isinstance(channel_name, str) and channel_name.strip():
            ch = self._channels.get(channel_name.strip())
            if ch is not None:
                ch.dispatch_event(event_name, data, raw=frame)

    @staticmethod
    def _normalize_event_name(event: str) -> str:
        if event.startswith("pusher_internal:"):
            return f"pusher:{event[len('pusher_internal:'):]}"
        return event

    async def _receive_loop(self) -> None:
        ws = self._ws
        if ws is None:
            return
        try:
            while True:
                raw = await ws.recv()
                text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
                await self.handle_incoming_message(text)
        except asyncio.CancelledError:
            return
        except Exception as exc:
            if not self._manual_disconnect:
                self._report_error(f"WebSocket closed unexpectedly: {exc}")
                self._handle_unexpected_disconnect()

    def _start_heartbeat(self) -> None:
        if self._heartbeat_task is not None and not self._heartbeat_task.done():
            self._heartbeat_task.cancel()
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def _heartbeat_loop(self) -> None:
        try:
            while not self._manual_disconnect:
                check_step = min(1.0, max(0.05, self._activity_timeout / 4.0))
                await asyncio.sleep(check_step)
                if not self.is_connected or self._ws is None:
                    continue
                idle = time.monotonic() - self._last_activity
                if idle >= self._activity_timeout and (
                    self._pong_task is None or self._pong_task.done()
                ):
                    await self._send_ping()
        except asyncio.CancelledError:
            return

    async def _send_ping(self) -> None:
        await self._send_raw(json.dumps({"event": "pusher:ping", "data": {}}))
        if self._pong_task is not None and not self._pong_task.done():
            self._pong_task.cancel()
        self._pong_task = asyncio.create_task(self._wait_for_pong())

    async def _wait_for_pong(self) -> None:
        try:
            await asyncio.sleep(self._pong_timeout)
            if self._ws is not None and not self._manual_disconnect:
                self._report_error("WebSocket pong timeout; reconnecting.")
                try:
                    await self._ws.close(1001, "Pong timeout")
                except Exception:
                    pass
                self._handle_unexpected_disconnect()
        except asyncio.CancelledError:
            return

    def _handle_unexpected_disconnect(self) -> None:
        self._ws = None
        self._socket_id = None
        self._subscribed_or_pending.clear()
        for ch in self._channels.values():
            ch.is_subscribed = False
        self._is_connected_state.emit(False)
        self._connection_state.emit(RealtimeConnectionState.RECONNECTING)
        self._schedule_reconnect()

    def _schedule_reconnect(self) -> None:
        if self._manual_disconnect:
            return
        if self._reconnect_task is not None and not self._reconnect_task.done():
            return
        self._reconnect_task = asyncio.create_task(self._reconnect_loop())

    async def _reconnect_loop(self) -> None:
        try:
            delay = self._reconnect_delay
            self._reconnect_delay = min(delay * 2.0, self._max_reconnect_delay)
            await asyncio.sleep(delay)
            if not self._manual_disconnect:
                try:
                    await self.connect()
                except Exception:
                    pass
        except asyncio.CancelledError:
            return

    async def _resubscribe_all_channels(self) -> None:
        self._subscribed_or_pending.clear()
        for ch in list(self._channels.values()):
            try:
                await self._subscribe_channel_on_socket(ch)
            except Exception as exc:
                self._report_error(f'Channel subscribe failed for "{ch.name}": {exc}')

    async def _subscribe_channel_if_connected(self, channel: HostedayChannel) -> None:
        if (
            self.is_connected
            and self._socket_id
            and self._ws is not None
            and channel.name not in self._subscribed_or_pending
        ):
            await self._subscribe_channel_on_socket(channel)

    async def _subscribe_channel_on_socket(self, channel: HostedayChannel) -> None:
        self._subscribed_or_pending.add(channel.name)
        data_obj: dict[str, Any] = {"channel": channel.name}
        if channel.channel_type is not HostedayChannelType.PUBLIC:
            if not self._socket_id:
                self._subscribed_or_pending.discard(channel.name)
                return
            try:
                auth_data = await self._auth_delegate.authorize(
                    socket_id=self._socket_id,
                    channel_name=channel.name,
                    channel_type=channel.channel_type,
                )
            except Exception as exc:
                self._subscribed_or_pending.discard(channel.name)
                self._report_error(f'Channel authorization failed for "{channel.name}": {exc}')
                raise
            data_obj["auth"] = auth_data.auth
            if auth_data.channel_data is not None:
                data_obj["channel_data"] = (
                    auth_data.channel_data
                    if isinstance(auth_data.channel_data, str)
                    else json.dumps(auth_data.channel_data, separators=(",", ":"))
                )
            if auth_data.shared_secret is not None:
                channel.shared_secret = auth_data.shared_secret

        await self._send_raw(json.dumps({"event": "pusher:subscribe", "data": data_obj}))

    async def _send_raw(self, payload: str) -> None:
        if self._ws is None:
            return
        self._last_activity = time.monotonic()
        await self._ws.send(payload)

    def _get_or_create_channel(
        self,
        normalized: str,
        channel_type: HostedayChannelType,
    ) -> HostedayChannel:
        existing = self._channels.get(normalized)
        if existing is not None:
            return existing
        if channel_type is HostedayChannelType.PRESENCE:
            ch: HostedayChannel = PresenceChannel(name=normalized, client=self)
        else:
            ch = HostedayChannel(name=normalized, channel_type=channel_type, client=self)
        self._channels[normalized] = ch
        return ch

    def _track_subscription(self, channel_name: str, sub: ChannelSubscription) -> None:
        self._subscriptions.setdefault(channel_name, []).append(sub)

    def _report_error(self, message: str) -> None:
        self._last_error = message
        self._error_state.emit(message)

    @staticmethod
    def _invoke_callback(
        callback: HostedayRealtimeCallback,
        event: HostedayRealtimeEvent,
    ) -> None:
        result = callback(event)
        if asyncio.iscoroutine(result):
            asyncio.ensure_future(result)

    async def _cancel_background_tasks(self) -> None:
        tasks = [
            self._receive_task,
            self._heartbeat_task,
            self._pong_task,
            self._reconnect_task,
        ]
        self._receive_task = None
        self._heartbeat_task = None
        self._pong_task = None
        self._reconnect_task = None
        for task in tasks:
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
