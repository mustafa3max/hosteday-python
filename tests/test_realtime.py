"""Tests for Pusher v7 / Laravel Reverb realtime client, auth delegate, presence, and whisper."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from conftest import FakeWebSocket
from hosteday import (
    HostedayChannelType,
    HostedayClient,
    HostedayConfig,
    HostedayRealtimeAuthorizationException,
    HostedayRealtimeClient,
    HostedayRealtimeEvent,
    StaticHostedayTokenProvider,
)


@pytest.mark.asyncio
async def test_realtime_handshake_auth_presence_replay_whisper_and_heartbeat() -> None:
    ws = FakeWebSocket()
    auth_calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        auth_calls.append(request)
        if request.url.path == "/api/broadcasting/auth-manual":
            body_text = request.content.decode("utf-8")
            if "presence-" in body_text:
                return httpx.Response(
                    200,
                    json={
                        "success": True,
                        "data": {
                            "auth": "reverb_key_123:sig_presence",
                            "channel_data": {"user_id": 42, "user_info": {"name": "Ali"}},
                        },
                    },
                )
            return httpx.Response(200, json={"auth": "reverb_key_123:sig_private"})
        return httpx.Response(200, json={"success": True})

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    cfg = HostedayConfig(
        project_domain="demo.hosteday.com",
        api_token="proj_123",
        pusher_key="reverb_key_123",
        realtime_host="ws3.hosteday.com",
        realtime_scheme="wss",
        realtime_port=8080,
    )

    rt = HostedayRealtimeClient(
        config=cfg,
        token_provider=StaticHostedayTokenProvider("user_jwt_99"),
        http_client=mock_http,
        ws_connector=lambda _uri: asyncio.sleep(0, result=ws),
        activity_timeout=0.15,
        pong_timeout=0.5,
    )

    assert rt.resolved_host == "ws.hosteday.com"
    assert rt.resolved_port == 443
    assert "wss://ws.hosteday.com:443/app/reverb_key_123?protocol=7" in rt.resolved_websocket_uri

    await rt.connect()
    ws.push_server_frame(
        {
            "event": "pusher:connection_established",
            "data": json.dumps({"socket_id": "1234.5678", "activity_timeout": 120}),
        }
    )
    await asyncio.sleep(0.03)
    assert rt.is_connected is True
    assert rt.socket_id == "1234.5678"

    # Subscribe to presence channel -> triggers form POST /api/broadcasting/auth-manual
    presence = await rt.subscribe_presence("auction.room")
    assert presence.name == "presence-auction.room"
    assert len(auth_calls) == 1
    assert auth_calls[0].headers["Authorization"] == "Bearer user_jwt_99"
    assert auth_calls[0].headers["X-Api-Token"] == "proj_123"
    assert "application/x-www-form-urlencoded" in auth_calls[0].headers["Content-Type"]

    sub_frame = next(f for f in ws.sent if f.get("event") == "pusher:subscribe")
    assert sub_frame["data"]["channel"] == "presence-auction.room"
    assert sub_frame["data"]["auth"] == "reverb_key_123:sig_presence"
    assert json.loads(sub_frame["data"]["channel_data"])["user_id"] == 42

    # Simulate subscription_succeeded from server
    ws.push_server_frame(
        {
            "event": "pusher_internal:subscription_succeeded",
            "channel": "presence-auction.room",
            "data": json.dumps(
                {
                    "presence": {
                        "count": 1,
                        "ids": ["42"],
                        "hash": {"42": {"name": "Ali"}},
                    }
                }
            ),
        }
    )
    await asyncio.sleep(0.03)
    assert presence.is_subscribed is True
    assert presence.members_count == 1

    # Late listener to listen_presence_members_list receives immediate replay snapshot!
    replayed: list[HostedayRealtimeEvent] = []
    await rt.listen_presence_members_list(
        channel="auction.room",
        on_event=lambda e: replayed.append(e),
    )
    await asyncio.sleep(0.03)
    assert len(replayed) == 1
    assert replayed[0].payload["presence"]["count"] == 1

    # Whisper event prefixes client-
    await presence.whisper("new-bid", {"amount": 300})
    whisper_frame = next(f for f in ws.sent if f.get("event") == "client-new-bid")
    assert whisper_frame["channel"] == "presence-auction.room"
    assert whisper_frame["data"] == {"amount": 300}

    # Heartbeat ping triggers after activity_timeout (0.15s)
    await asyncio.sleep(0.25)
    assert any(f.get("event") == "pusher:ping" for f in ws.sent)

    await rt.disconnect()
    assert rt.is_connected is False


@pytest.mark.asyncio
async def test_realtime_channel_validation_and_missing_token_auth_error() -> None:
    cfg = HostedayConfig(
        project_domain="demo.hosteday.com",
        pusher_key="k",
        realtime_host="ws.hosteday.com",
    )
    mock_http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={}))
    )

    async with HostedayClient(
        config=cfg, http_client=mock_http, enable_active_probe=False
    ) as client:
        with pytest.raises(ValueError):
            client.realtime.public_channel("private-bad")
        with pytest.raises(ValueError):
            client.realtime.private_channel("presence-bad")
        with pytest.raises(ValueError):
            client.realtime.presence_channel("private-bad")

        enc = client.realtime.private_encrypted_channel("private-secret")
        assert enc.name == "private-encrypted-secret"
        assert enc.channel_type is HostedayChannelType.PRIVATE_ENCRYPTED

        # Missing Authorization token raises HostedayRealtimeAuthorizationException(401)
        with pytest.raises(HostedayRealtimeAuthorizationException) as err:
            await client.realtime._auth_delegate.authorize(
                socket_id="1.2",
                channel_name="private-room",
                channel_type=HostedayChannelType.PRIVATE,
            )
        assert err.value.status_code == 401


@pytest.mark.asyncio
async def test_presence_channel_data_str_root_hash_whisper_guard_and_rest_parity() -> None:
    ws = FakeWebSocket()
    rest_bodies: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/broadcasting/auth-manual":
            # Server returns channel_data as None -> must become "{}" string on wire
            return httpx.Response(200, json={"auth": "k:sig_presence", "channel_data": None})
        if request.url.path == "/api/realtime/events/presence":
            rest_bodies.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json={"success": True})

    cfg = HostedayConfig(
        project_domain="demo.hosteday.com",
        pusher_key="k",
        realtime_host="ws.hosteday.com",
    )
    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async with HostedayClient(
        config=cfg,
        http_client=mock_http,
        token_provider=StaticHostedayTokenProvider("jwt_ok"),
        enable_active_probe=False,
        ws_connector=lambda _uri: asyncio.sleep(0, result=ws),
    ) as client:
        await client.realtime.connect()
        ws.push_server_frame(
            {"event": "pusher:connection_established", "data": json.dumps({"socket_id": "9.1"})}
        )
        await asyncio.sleep(0.03)

        presence = await client.realtime.subscribe_presence("auction.1")
        sub_frame = next(f for f in ws.sent if f.get("event") == "pusher:subscribe")
        assert isinstance(sub_frame["data"]["channel_data"], str)
        assert sub_frame["data"]["channel_data"] == "{}"

        # Whisper before subscription_succeeded must fail cleanly
        from hosteday import HostedayException

        with pytest.raises(HostedayException, match="before subscription has succeeded"):
            await presence.whisper("new-bid", {"amount": 100})

        # Root-level hash payload in pusher_internal:subscription_succeeded
        received_lists: list[HostedayRealtimeEvent] = []
        await client.realtime.listen_presence_members_list(
            channel="auction.1",
            on_event=lambda e: received_lists.append(e),
        )
        ws.push_server_frame(
            {
                "event": "pusher_internal:subscription_succeeded",
                "channel": "presence-auction.1",
                "data": json.dumps({"hash": {"7": {"name": "Kotlin User"}}}),
            }
        )
        await asyncio.sleep(0.03)

        assert presence.is_subscribed is True
        assert presence.members == {"7": {"name": "Kotlin User"}}
        assert len(received_lists) == 1

        # Whisper now succeeds with exact Pusher v7 frame
        await presence.whisper("new-bid", {"amount": 250})
        whisper_frame = next(f for f in ws.sent if f.get("event") == "client-new-bid")
        assert whisper_frame == {
            "event": "client-new-bid",
            "channel": "presence-auction.1",
            "data": {"amount": 250},
        }

        # REST publish sends BOTH "data" and "payload" for Kotlin parity
        await client.publish_presence_event(
            channel="auction.1",
            event="AuctionBidPlaced",
            payload={"amount": 250, "platform": "python"},
        )
        assert rest_bodies[0]["channel"] == "presence-auction.1"
        assert rest_bodies[0]["data"] == {"amount": 250, "platform": "python"}
        assert rest_bodies[0]["payload"] == {"amount": 250, "platform": "python"}
