"""Tracked channel objects, presence member caching, whisper events, and NaCl decryption."""

from __future__ import annotations

import asyncio
import base64
import inspect
import json
from collections.abc import Awaitable, Callable, Mapping
from typing import TYPE_CHECKING, Any

from hosteday.realtime.hosteday_channel_type import HostedayChannelType
from hosteday.realtime.hosteday_realtime_event import HostedayRealtimeEvent

if TYPE_CHECKING:
    from hosteday.realtime.hosteday_realtime_client import HostedayRealtimeClient

RealtimeEventHandler = Callable[[HostedayRealtimeEvent], Any]


class ChannelSubscription:
    """Handle allowing callers to cancel a single event listener on a channel."""

    def __init__(self, cancel_fn: Callable[[], None]) -> None:
        self._cancel_fn = cancel_fn
        self._cancelled = False

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled

    def cancel(self) -> None:
        if not self._cancelled:
            self._cancelled = True
            self._cancel_fn()


class HostedayChannel:
    """Represents a tracked public, private, or private-encrypted channel."""

    def __init__(
        self,
        *,
        name: str,
        channel_type: HostedayChannelType,
        client: HostedayRealtimeClient,
    ) -> None:
        self.name: str = name
        self.channel_type: HostedayChannelType = channel_type
        self._client: HostedayRealtimeClient = client
        self._listeners: dict[str, list[RealtimeEventHandler]] = {}
        self.is_subscribed: bool = False
        self.shared_secret: bytes | None = None

    def bind(self, event_name: str, handler: RealtimeEventHandler) -> ChannelSubscription:
        """Registers an event listener for ``event_name`` and returns a cancellable handle."""
        bucket = self._listeners.setdefault(event_name, [])
        bucket.append(handler)

        def _cancel() -> None:
            handlers = self._listeners.get(event_name)
            if handlers and handler in handlers:
                handlers.remove(handler)
                if not handlers:
                    self._listeners.pop(event_name, None)

        return ChannelSubscription(_cancel)

    async def whisper(self, event_name: str, data: Mapping[str, Any]) -> None:
        """Sends a client-to-client whisper event (auto-prefixing ``client-``) on a subscribed private/presence channel."""
        if self.channel_type is HostedayChannelType.PUBLIC:
            raise ValueError("Whisper (client-to-client) events require a private or presence channel.")
        if not self.is_subscribed:
            from hosteday.exceptions import HostedayException

            raise HostedayException(
                f'Cannot send whisper on "{self.name}" before subscription has succeeded.'
            )
        clean_event = event_name.strip()
        if not clean_event:
            raise ValueError("Whisper event name cannot be empty.")
        prefixed = clean_event if clean_event.startswith("client-") else f"client-{clean_event}"
        await self._client.send_client_event(
            channel_name=self.name,
            event_name=prefixed,
            data=dict(data),
        )

    def dispatch_event(self, event_name: str, data: Any, *, raw: Any = None) -> None:
        """Handles an incoming Pusher/Reverb event on this channel."""
        if event_name == "pusher:subscription_succeeded":
            self.is_subscribed = True

        effective_data = data
        if (
            self.channel_type is HostedayChannelType.PRIVATE_ENCRYPTED
            and self.shared_secret is not None
            and not event_name.startswith("pusher:")
        ):
            effective_data = self._decrypt_payload(data, self.shared_secret)

        event = HostedayRealtimeEvent.from_raw(
            name=event_name,
            channel_name=self.name,
            data=effective_data,
            raw=raw,
        )

        handlers = list(self._listeners.get(event_name, ()))
        if event_name.startswith("."):
            stripped = event_name[1:]
            for h in self._listeners.get(stripped, ()):
                if h not in handlers:
                    handlers.append(h)
        for handler in handlers:
            result = handler(event)
            if inspect.isawaitable(result):
                asyncio.ensure_future(self._run_async_handler(result))

    @staticmethod
    async def _run_async_handler(awaitable: Awaitable[Any]) -> None:
        await awaitable

    @staticmethod
    def _decrypt_payload(data: Any, shared_secret: bytes) -> Any:
        payload_obj: Mapping[str, Any] | None = None
        if isinstance(data, Mapping):
            payload_obj = data
        elif isinstance(data, str):
            try:
                parsed = json.loads(data)
                if isinstance(parsed, Mapping):
                    payload_obj = parsed
            except json.JSONDecodeError:
                return data

        if payload_obj is None:
            return data
        ciphertext_b64 = payload_obj.get("ciphertext")
        nonce_b64 = payload_obj.get("nonce")
        if not isinstance(ciphertext_b64, str) or not isinstance(nonce_b64, str):
            return data

        try:
            from nacl.secret import SecretBox  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ImportError(
                "Decrypting private-encrypted channels requires PyNaCl. "
                "Install it with: pip install hosteday_python[crypto]"
            ) from exc

        box = SecretBox(shared_secret)
        decrypted = box.decrypt(
            base64.b64decode(ciphertext_b64),
            nonce=base64.b64decode(nonce_b64),
        )
        return decrypted.decode("utf-8")

    def clear_listeners(self) -> None:
        self._listeners.clear()
        self.is_subscribed = False


class PresenceChannel(HostedayChannel):
    """Presence channel tracking currently connected members."""

    def __init__(self, *, name: str, client: HostedayRealtimeClient) -> None:
        super().__init__(
            name=name,
            channel_type=HostedayChannelType.PRESENCE,
            client=client,
        )
        self._members: dict[str, dict[str, Any]] = {}

    @property
    def members(self) -> dict[str, dict[str, Any]]:
        """Snapshot copy of currently connected presence members keyed by user ID."""
        return dict(self._members)

    @property
    def members_count(self) -> int:
        return len(self._members)

    def build_presence_snapshot_payload(self) -> dict[str, Any]:
        """Builds the canonical Pusher ``subscription_succeeded`` presence snapshot."""
        return {
            "presence": {
                "count": len(self._members),
                "ids": list(self._members.keys()),
                "hash": {k: dict(v) for k, v in self._members.items()},
            }
        }

    def dispatch_event(self, event_name: str, data: Any, *, raw: Any = None) -> None:
        normalized = HostedayRealtimeEvent.from_raw(
            name=event_name,
            channel_name=self.name,
            data=data,
            raw=raw,
        ).payload

        if event_name == "pusher:subscription_succeeded":
            presence_raw = normalized.get("presence")
            if isinstance(presence_raw, str):
                try:
                    presence_obj: Mapping[str, Any] = json.loads(presence_raw)
                except json.JSONDecodeError:
                    presence_obj = normalized
            elif isinstance(presence_raw, Mapping):
                presence_obj = presence_raw
            else:
                presence_obj = normalized

            hash_raw = presence_obj.get("hash")
            if isinstance(hash_raw, str):
                try:
                    parsed_hash = json.loads(hash_raw)
                    member_hash: Mapping[str, Any] | None = (
                        parsed_hash if isinstance(parsed_hash, Mapping) else None
                    )
                except json.JSONDecodeError:
                    member_hash = None
            elif isinstance(hash_raw, Mapping):
                member_hash = hash_raw
            else:
                member_hash = None

            self._members.clear()
            if member_hash is not None:
                for member_id, info in member_hash.items():
                    self._members[str(member_id)] = (
                        dict(info) if isinstance(info, Mapping) else {"id": str(member_id)}
                    )
            elif isinstance(presence_obj.get("ids"), list):
                for member_id in presence_obj["ids"]:
                    sid = str(member_id)
                    self._members[sid] = {"id": sid}
        elif event_name == "pusher:member_added":
            added_id = normalized.get("id")
            if added_id is None:
                added_id = normalized.get("user_id")
            if added_id is not None:
                info = normalized.get("info")
                self._members[str(added_id)] = (
                    dict(info) if isinstance(info, Mapping) else {"id": str(added_id)}
                )
        elif event_name == "pusher:member_removed":
            removed_id = normalized.get("id")
            if removed_id is None:
                removed_id = normalized.get("user_id")
            if removed_id is not None:
                self._members.pop(str(removed_id), None)

        super().dispatch_event(event_name, data, raw=raw)

    def clear_listeners(self) -> None:
        super().clear_listeners()
        self._members.clear()
