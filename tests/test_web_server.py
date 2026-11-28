"""Tests for the embedded ``HostedayWebApp`` facade (``Hosteday.create_web_app``)."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from hosteday import (
    Hosteday,
    HostedayConfig,
    HostedayWebError,
    MemoryHostedayAuthStorage,
)


@pytest.mark.asyncio
async def test_web_app_builtin_bff_and_custom_routes(tmp_path: Path) -> None:
    if Hosteday.is_initialized:
        await Hosteday.dispose()

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/auth/login":
            return httpx.Response(
                200,
                json={
                    "token": "jwt_web_token_123",
                    "user": {
                        "id": "u_42",
                        "name": "Mustafa",
                        "email": "mustafa@hosteday.com",
                        "email_verified_at": "2026-01-01T00:00:00Z",
                        "avatar_url": "avatars/u_42.png",
                    },
                },
            )
        if path == "/api/broadcasting/auth-manual":
            form = parse_qs(request.content.decode("utf-8"))
            assert form["socket_id"] == ["123.456"]
            assert form["channel_name"] == ["presence-auction.1"]
            return httpx.Response(
                200,
                json={
                    "auth": "app_key:sig_abc",
                    "channel_data": {"user_id": "u_42", "user_info": {"name": "Mustafa"}},
                },
            )
        if path == "/api/notifications/devices/register":
            return httpx.Response(200, json={"success": True})
        if path == "/api/tasks" and request.method == "GET":
            return httpx.Response(200, json={"success": True, "data": [{"id": 10, "title": "Ship"}]})
        if path == "/api/tasks" and request.method == "POST":
            return httpx.Response(201, json={"success": True, "data": {"id": 11, "title": "New Task"}})
        if path == "/api/tasks/11" and request.method == "DELETE":
            return httpx.Response(204, text="")
        return httpx.Response(200, json={"ok": True})

    sdk_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_handler))

    static_dir = tmp_path / "static"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<html><body>HosteDay SPA</body></html>", encoding="utf-8")
    (static_dir / "firebase-messaging-sw.js").write_text("// sw", encoding="utf-8")

    cfg = HostedayConfig(
        project_domain="demo.hosteday.com",
        api_token="super_secret_api_key",
        pusher_key="reverb_key",
        realtime_host="ws1.hosteday.com",
        realtime_port=8080,
        realtime_scheme="wss",
        firebase_api_key="AIzaTest",
        firebase_app_id="1:123:web:abc",
        firebase_project_id="demo-fb",
    )

    await Hosteday.initialize_app(
        config=cfg,
        auth_storage=MemoryHostedayAuthStorage(),
        connect_realtime=False,
        enable_active_probe=False,
        http_client=sdk_http,
    )

    try:
        web = Hosteday.create_web_app(
            title="Test Web App",
            static_dir=static_dir,
            http_client=sdk_http,
            auto_initialize=False,
        )

        @web.get("/bff/custom-items")
        async def _custom_items() -> dict[str, Any]:
            return {"items": [{"id": 1, "name": "Rolex"}]}

        @web.get("notes")
        async def _clean_notes() -> dict[str, Any]:
            return {"items": [{"id": 1, "data": "Hello Note", "user_id": "u_42"}]}

        @web.get("/bff/custom-error")
        async def _custom_error() -> dict[str, Any]:
            raise HostedayWebError(422, "Custom validation error")

        web.crud("tasks", owner_field="user_id")

        transport = httpx.ASGITransport(app=web.asgi_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1) Public config never leaks project_api_key
            pub = await client.get("/bff/config/public")
            assert pub.status_code == 200
            pub_json = pub.json()
            assert "super_secret_api_key" not in pub.text
            assert pub_json["config"]["hasFirebaseConfig"] is True
            assert pub_json["config"]["firebase"]["projectId"] == "demo-fb"
            assert pub_json["config"]["realtime"]["wsUrl"].startswith("wss://ws1.hosteday.com:443")

            # 2) Unauthenticated /bff/auth/me
            me_before = await client.get("/bff/auth/me")
            assert me_before.status_code == 200
            assert me_before.json()["user"] is None

            # 3) Login -> /bff/auth/me
            login = await client.post(
                "/bff/auth/login",
                json={"email": "mustafa@hosteday.com", "password": "secret"},
            )
            assert login.status_code == 200
            assert login.json()["user"]["id"] == "u_42"
            assert login.json()["user"]["avatar_url"] == "https://demo.hosteday.com/storage/avatars/u_42.png"

            me_after = await client.get("/bff/auth/me")
            assert me_after.status_code == 200
            assert me_after.json()["user"]["name"] == "Mustafa"

            # 4) Realtime channel auth proxy
            rt_auth = await client.post(
                "/bff/realtime/auth",
                json={"socket_id": "123.456", "channel_name": "presence-auction.1"},
            )
            assert rt_auth.status_code == 200
            assert rt_auth.json()["auth"] == "app_key:sig_abc"
            assert isinstance(rt_auth.json()["channel_data"], str)

            # 5) Custom routes (including clean slashless "notes" -> "/bff/notes") & HostedayWebError
            custom = await client.get("/bff/custom-items")
            assert custom.status_code == 200
            assert custom.json()["items"][0]["name"] == "Rolex"

            notes = await client.get("/bff/notes")
            assert notes.status_code == 200
            assert notes.json()["items"][0]["data"] == "Hello Note"

            err = await client.get("/bff/custom-error")
            assert err.status_code == 422
            assert err.json()["detail"] == "Custom validation error"

            # 6) One-line web.crud("tasks") endpoints
            tasks_list = await client.get("/bff/tasks")
            assert tasks_list.status_code == 200
            assert tasks_list.json()["items"][0]["title"] == "Ship"

            task_created = await client.post("/bff/tasks", json={"title": "New Task"})
            assert task_created.status_code == 200
            assert task_created.json()["item"]["id"] == 11

            task_deleted = await client.delete("/bff/tasks/11")
            assert task_deleted.status_code == 200
            assert task_deleted.json()["deleted"] is True

            # 7) SPA index & Firebase Service Worker header
            idx = await client.get("/")
            assert idx.status_code == 200
            assert "HosteDay SPA" in idx.text

            sw = await client.get("/firebase-messaging-sw.js")
            assert sw.status_code == 200
            assert sw.headers.get("service-worker-allowed") == "/"
    finally:
        await Hosteday.dispose()
        await sdk_http.aclose()
