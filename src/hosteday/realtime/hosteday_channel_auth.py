"""Dynamic broadcasting channel authorization delegate for private, presence, and encrypted channels."""

from __future__ import annotations

import base64
import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from hosteday.exceptions import HostedayRealtimeAuthorizationException
from hosteday.realtime.hosteday_channel_type import HostedayChannelType


@dataclass(frozen=True)
class ChannelAuthData:
    """Authorization credentials returned by ``/api/broadcasting/auth-manual``."""

    auth: str
    channel_data: str | None = None
    shared_secret: bytes | None = None


HeadersBuilder = Callable[[], Awaitable[Mapping[str, str]]]


class HostedayChannelAuthorizationDelegate:
    """Executes dynamic header evaluation on every broadcasting authorization request."""

    def __init__(
        self,
        *,
        authorization_endpoint: str,
        headers_builder: HeadersBuilder,
        http_client: httpx.AsyncClient | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.authorization_endpoint = authorization_endpoint
        self.headers_builder = headers_builder
        self._http_client = http_client
        self._timeout = timeout

    async def authorize(
        self,
        *,
        socket_id: str,
        channel_name: str,
        channel_type: HostedayChannelType,
    ) -> ChannelAuthData:
        """Authorizes ``channel_name`` for ``socket_id`` using form URL-encoded POST."""
        dynamic_headers = dict(await self.headers_builder())
        auth_header = dynamic_headers.get("Authorization") or dynamic_headers.get("authorization")
        if not auth_header or not auth_header.strip():
            raise HostedayRealtimeAuthorizationException(
                f'Missing dynamic Authorization bearer token when authorizing channel "{channel_name}".',
                status_code=401,
            )

        headers = {
            **dynamic_headers,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        form_body = {
            "socket_id": socket_id,
            "channel_name": channel_name,
        }

        if self._http_client is not None:
            response = await self._http_client.post(
                self.authorization_endpoint,
                headers=headers,
                data=form_body,
                timeout=self._timeout,
            )
        else:
            async with httpx.AsyncClient(timeout=self._timeout) as temp_client:
                response = await temp_client.post(
                    self.authorization_endpoint,
                    headers=headers,
                    data=form_body,
                )

        if response.status_code != 200:
            raise HostedayRealtimeAuthorizationException(
                f'Broadcasting channel authorization failed with HTTP {response.status_code} '
                f'for "{channel_name}": {response.text}',
                status_code=response.status_code,
            )

        return self.parse_response(response.text, channel_type=channel_type)

    @staticmethod
    def parse_response(
        raw_body: str,
        *,
        channel_type: HostedayChannelType,
    ) -> ChannelAuthData:
        """Parses standard ``{auth, channel_data}`` and HosteDay ``{data: {auth, ...}}`` envelopes."""
        try:
            decoded: Any = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            raise HostedayRealtimeAuthorizationException(
                "Invalid JSON returned by broadcasting auth endpoint.",
                status_code=200,
                error=exc,
            ) from exc

        payload: Mapping[str, Any] | None = None
        if isinstance(decoded, Mapping):
            if "auth" in decoded:
                payload = decoded
            elif isinstance(decoded.get("data"), Mapping) and "auth" in decoded["data"]:
                payload = decoded["data"]

        if payload is None:
            raise HostedayRealtimeAuthorizationException(
                f'Broadcasting auth endpoint returned payload without "auth" key: {raw_body}',
                status_code=200,
            )

        auth_raw = payload.get("auth")
        auth = str(auth_raw).strip() if auth_raw is not None else ""
        if not auth:
            raise HostedayRealtimeAuthorizationException(
                'Broadcasting auth endpoint returned empty "auth" key.',
                status_code=200,
            )

        channel_data: str | None = None
        if channel_type is HostedayChannelType.PRESENCE:
            raw_channel_data = payload.get("channel_data")
            if isinstance(raw_channel_data, str):
                cleaned_cd = raw_channel_data.strip()
                channel_data = cleaned_cd if cleaned_cd else "{}"
            elif raw_channel_data is not None:
                channel_data = json.dumps(raw_channel_data, separators=(",", ":"))
            else:
                channel_data = "{}"

        shared_secret: bytes | None = None
        if channel_type is HostedayChannelType.PRIVATE_ENCRYPTED:
            raw_secret = payload.get("shared_secret")
            if not isinstance(raw_secret, str) or not raw_secret.strip():
                raise HostedayRealtimeAuthorizationException(
                    'Private encrypted channel auth payload is missing "shared_secret".',
                    status_code=200,
                )
            try:
                shared_secret = base64.b64decode(raw_secret)
            except Exception as exc:
                raise HostedayRealtimeAuthorizationException(
                    'Invalid base64 "shared_secret" returned by broadcasting auth endpoint.',
                    status_code=200,
                    error=exc,
                ) from exc

        return ChannelAuthData(
            auth=auth,
            channel_data=channel_data,
            shared_secret=shared_secret,
        )
