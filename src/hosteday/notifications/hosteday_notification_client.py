"""Push notification client managing device tokens, 404 fallbacks, topics, and dispatching."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from typing import Any

from hosteday.auth.hosteday_token_provider import HostedayTokenProvider
from hosteday.config.hosteday_config import HostedayConfig
from hosteday.exceptions import HostedayException
from hosteday.http.hosteday_http_client import HostedayHttpClient
from hosteday.notifications.hosteday_notification_response import (
    HostedayNotificationResponse,
)
from hosteday.reactive.observable_state import ObservableState


class HostedayNotificationClient:
    """Manages HosteDay push notifications, device token sync/unlink, topics, and server push."""

    def __init__(
        self,
        *,
        config: HostedayConfig,
        http: HostedayHttpClient,
        token_provider: HostedayTokenProvider | None = None,
    ) -> None:
        self.config = config
        self.http = http
        self.token_provider = token_provider

        self._token_state: ObservableState[str | None] = ObservableState(None)
        self._subscribed_topics: set[str] = set()
        if config.default_notification_topic and config.default_notification_topic.strip():
            self._subscribed_topics.add(config.default_notification_topic.strip())

        self.current_device_id: str | None = None
        self.current_device_type: str | None = None
        self.current_device_name: str | None = None
        self._disposed: bool = False

    @property
    def is_enabled(self) -> bool:
        return self.config.notifications_enabled

    @property
    def current_token(self) -> str | None:
        return self._token_state.value

    def on_token_changed(self) -> AsyncIterator[str | None]:
        return self._token_state.stream(replay_current=True)

    @property
    def subscribed_topics(self) -> frozenset[str]:
        return frozenset(self._subscribed_topics)

    async def sync_device_token(
        self,
        *,
        token: str,
        access_token: str | None = None,
        device_type: str | None = None,
        device_id: str | None = None,
        device_name: str | None = None,
        endpoint: str | None = None,
    ) -> dict[str, Any]:
        """Synchronizes or registers a device token with the HosteDay server."""
        return await self.register_device_token(
            token=token,
            access_token=access_token,
            device_type=device_type,
            device_id=device_id,
            device_name=device_name,
            endpoint=endpoint,
        )

    async def register_device_token(
        self,
        *,
        token: str,
        access_token: str | None = None,
        device_type: str | None = None,
        device_id: str | None = None,
        device_name: str | None = None,
        endpoint: str | None = None,
    ) -> dict[str, Any]:
        """Registers a device token (for authenticated users or guests) with automatic 404 fallback."""
        self._ensure_not_disposed()
        clean_token = token.strip()
        if not clean_token:
            raise HostedayException("A valid device token is required.")

        clean_access = access_token.strip() if access_token else ""
        has_explicit_auth = bool(clean_access)
        has_auth = has_explicit_auth or await self._has_authenticated_user()

        body: dict[str, Any] = {
            "device_token": clean_token,
            "token": clean_token,
        }
        if device_type:
            body["device_type"] = device_type
        if device_id:
            body["device_id"] = device_id
        if device_name:
            body["device_name"] = device_name

        headers = {"Authorization": f"Bearer {clean_access}"} if has_explicit_auth else None
        target_path = endpoint or self.config.register_device_token_path

        try:
            response = await self.http.post(
                target_path,
                body=body,
                headers=headers,
                with_auth=(not has_explicit_auth) and has_auth,
            )
        except HostedayException as exc:
            if exc.status_code == 404:
                alternative = (
                    "/api/notifications/devices/register"
                    if target_path == "/api/device-tokens"
                    else "/api/device-tokens"
                )
                response = await self.http.post(
                    alternative,
                    body=body,
                    headers=headers,
                    with_auth=(not has_explicit_auth) and has_auth,
                )
            else:
                raise

        self.current_device_id = device_id
        self.current_device_type = device_type
        self.current_device_name = device_name
        self._token_state.emit(clean_token)
        return response

    async def unregister_device_token(
        self,
        *,
        token: str,
        device_id: str | None = None,
        action: str | None = "unlink",
        logout_only: bool | None = None,
        access_token: str | None = None,
        endpoint: str | None = None,
    ) -> dict[str, Any]:
        """Unregisters or unlinks a device token with automatic 404 fallback."""
        self._ensure_not_disposed()
        clean_token = token.strip()
        if not clean_token:
            return {}

        clean_access = access_token.strip() if access_token else ""
        has_explicit_auth = bool(clean_access)
        has_auth = has_explicit_auth or await self._has_authenticated_user()

        body: dict[str, Any] = {
            "device_token": clean_token,
            "token": clean_token,
        }
        if device_id:
            body["device_id"] = device_id
        if action:
            body["action"] = action
        if logout_only is not None:
            body["logout_only"] = logout_only

        headers = {"Authorization": f"Bearer {clean_access}"} if has_explicit_auth else None
        target_path = endpoint or self.config.unregister_device_token_path

        try:
            response = await self.http.post(
                target_path,
                body=body,
                headers=headers,
                with_auth=(not has_explicit_auth) and has_auth,
            )
        except HostedayException as exc:
            if exc.status_code == 404:
                alternative = (
                    "/api/notifications/devices/unregister"
                    if target_path == "/api/device-tokens"
                    else "/api/device-tokens"
                )
                response = await self.http.post(
                    alternative,
                    body=body,
                    headers=headers,
                    with_auth=(not has_explicit_auth) and has_auth,
                )
            else:
                raise

        if self._token_state.value == clean_token:
            self._token_state.emit(None)
        return response

    async def get_registered_devices(self) -> list[dict[str, Any]]:
        """Retrieves devices registered for the authenticated user."""
        self._ensure_not_disposed()
        has_auth = await self._has_authenticated_user()
        response = await self.http.get(
            self.config.registered_devices_path,
            with_auth=has_auth,
        )

        raw_list: Any = None
        for key in ("data", "devices", "records", "items"):
            if key in response and response[key] is not None:
                raw_list = response[key]
                break

        if isinstance(raw_list, list):
            return [dict(item) for item in raw_list if isinstance(item, Mapping)]
        return []

    async def send_notification(
        self,
        *,
        title: str,
        body: str,
        recipient_user_id: str | None = None,
        recipient_token: str | None = None,
        topic: str | None = None,
        data: Mapping[str, Any] | None = None,
        provider: str | None = None,
    ) -> HostedayNotificationResponse:
        """Dispatches an immediate push notification through the HosteDay server gateway."""
        self._ensure_not_disposed()
        clean_title = title.strip()
        clean_body = body.strip()
        if not clean_title:
            raise HostedayException("A notification title is required.")
        if not clean_body:
            raise HostedayException("A notification body is required.")

        target_topic = topic or self.config.default_notification_topic
        has_auth = await self._has_authenticated_user()

        payload: dict[str, Any] = {
            "title": clean_title,
            "body": clean_body,
        }
        if recipient_user_id:
            payload["recipient_user_id"] = recipient_user_id
        if recipient_token:
            payload["recipient_token"] = recipient_token
        if target_topic:
            payload["topic"] = target_topic
        if data:
            payload["data"] = dict(data)
        if provider:
            payload["provider"] = provider

        response = await self.http.post(
            self.config.send_notification_path,
            body=payload,
            with_auth=has_auth,
        )
        return HostedayNotificationResponse.from_json(response)

    async def subscribe_to_topic(self, topic: str) -> None:
        self._ensure_not_disposed()
        cleaned = topic.strip()
        if cleaned:
            self._subscribed_topics.add(cleaned)

    async def unsubscribe_from_topic(self, topic: str) -> None:
        self._ensure_not_disposed()
        cleaned = topic.strip()
        self._subscribed_topics.discard(cleaned)

    async def dispose(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        await self._token_state.close()

    async def _has_authenticated_user(self) -> bool:
        if self.token_provider is None:
            return False
        token = await self.token_provider.get_token()
        return bool(token and token.strip())

    def _ensure_not_disposed(self) -> None:
        if self._disposed:
            raise HostedayException("Notification client has been disposed.")
