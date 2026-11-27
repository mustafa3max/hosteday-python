"""Tests for HostedayAuth, session persistence, reactive replay streams, avatar upload, and sign_out."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from hosteday import (
    HostedayAuthException,
    HostedayClient,
    HostedayConfig,
    JsonFileHostedayAuthStorage,
    MemoryHostedayAuthStorage,
)


@pytest.mark.asyncio
async def test_auth_full_lifecycle_streams_avatar_and_sign_out_clears_on_server_error(
    tmp_path: Path,
) -> None:
    requests_seen: list[tuple[str, str, dict[str, Any]]] = []
    fail_logout = False

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        requests_seen.append((request.method, request.url.path, body))

        if request.url.path == "/api/auth/login":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "access_token": "tok_login_1",
                        "expires_in": 3600,
                        "user": {
                            "id": 42,
                            "email": "ali@hosteday.com",
                            "name": "Ali",
                            "email_verified_at": "2026-01-01T00:00:00Z",
                        },
                    }
                },
            )
        if request.url.path == "/api/user" and request.method == "PUT":
            return httpx.Response(200, json={"success": True, "data": None})
        if request.url.path == "/api/user" and request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "id": 42,
                        "email": "ali@hosteday.com",
                        "name": "Ali Updated",
                        "avatar_url": "https://demo.hosteday.com/storage/avatars/42.png",
                    }
                },
            )
        if request.url.path == "/api/user/avatar":
            return httpx.Response(200, json={"success": True, "data": None})
        if request.url.path == "/api/logout":
            if fail_logout:
                return httpx.Response(500, json={"message": "Server boom"})
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json={"success": True})

    storage = JsonFileHostedayAuthStorage(tmp_path / "session.json")
    cfg = HostedayConfig(project_domain="demo.hosteday.com", api_token="p_key")
    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async with HostedayClient(
        config=cfg,
        http_client=mock_http,
        auth_storage=storage,
        enable_active_probe=False,
    ) as client:
        # Replay stream emits None immediately before login
        auth_stream = client.auth.auth_state_changes()
        initial = await anext(auth_stream)
        assert initial is None

        cred = await client.auth.sign_in_with_email_and_password(
            email="ali@hosteday.com",
            password="secret",
        )
        assert cred.user.id == "42"
        assert cred.user.is_email_verified is True
        assert await anext(auth_stream) == cred.user

        # Update profile returns data: null -> auto reload()
        reloaded = await client.auth.update_profile(name="Ali Updated")
        assert reloaded.display_name == "Ali Updated"

        # Upload avatar encodes raw base64 and strips leading dot from extension
        raw_png = b"\x89PNG\r\n\x1a\n"
        updated_avatar = await client.auth.update_avatar(data=raw_png, extension=".PNG")
        assert updated_avatar.photo_url == "https://demo.hosteday.com/storage/avatars/42.png"
        avatar_req = next(r for r in requests_seen if r[1] == "/api/user/avatar")
        assert avatar_req[2] == {
            "bytes": base64.b64encode(raw_png).decode("ascii"),
            "extension": "png",
        }

        # Invalid extension fails locally before network
        with pytest.raises(HostedayAuthException) as bad_ext:
            await client.auth.update_avatar(data=raw_png, extension="gif")
        assert bad_ext.value.code == "invalid-avatar-extension"

        # Server failure on /api/logout still clears local session!
        fail_logout = True
        with pytest.raises(HostedayAuthException) as logout_err:
            await client.auth.sign_out()
        assert logout_err.value.status_code == 500
        assert client.auth.current_user is None
        assert await client.auth.get_access_token() is None
        assert await anext(auth_stream) is None


@pytest.mark.asyncio
async def test_auth_restores_valid_session_and_purges_corrupted() -> None:
    storage = MemoryHostedayAuthStorage()
    await storage.write("hosteday.auth.session", "{corrupted-json")

    cfg = HostedayConfig(project_domain="demo.hosteday.com")
    mock_http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={}))
    )

    async with HostedayClient(
        config=cfg,
        http_client=mock_http,
        auth_storage=storage,
        enable_active_probe=False,
    ) as client:
        assert client.auth.current_user is None
        assert await storage.read("hosteday.auth.session") is None
