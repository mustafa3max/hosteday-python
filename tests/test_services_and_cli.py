"""Tests for notifications (404 fallback + auth hooks), jobs, connectivity, features, and CLI."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from hosteday import (
    HostedayClient,
    HostedayConfig,
    HostedayConnectivity,
    HostedayFeatures,
    StaticHostedayTokenProvider,
)
from hosteday.cli.setup import fetch_manifest, write_config
from hosteday.cli.setup import main as cli_main


@pytest.mark.asyncio
async def test_notifications_404_fallback_and_auth_lifecycle_hooks() -> None:
    paths_called: list[tuple[str, str, dict[str, object]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        paths_called.append((request.method, request.url.path, body))

        if request.url.path == "/api/notifications/devices/register":
            return httpx.Response(404, json={"message": "Not Found"})
        if request.url.path == "/api/device-tokens":
            return httpx.Response(200, json={"success": True})
        if request.url.path == "/api/notifications/send":
            return httpx.Response(
                200,
                json={"success": True, "data": {"message_id": "msg_777"}},
            )
        if request.url.path == "/api/notifications/devices":
            return httpx.Response(200, json={"devices": [{"id": 1, "device_type": "linux"}]})
        if request.url.path == "/api/auth/login":
            return httpx.Response(
                200,
                json={"token": "jwt_user", "user": {"id": 10, "email": "u@hosteday.com"}},
            )
        if request.url.path == "/api/notifications/devices/unregister":
            return httpx.Response(200, json={"success": True})
        if request.url.path == "/api/logout":
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json={"success": True})

    cfg = HostedayConfig(project_domain="demo.hosteday.com")
    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async with HostedayClient(
        config=cfg, http_client=mock_http, enable_active_probe=False
    ) as client:
        # 1. Guest registration hits 404 on /register -> falls back to /api/device-tokens
        await client.notifications.sync_device_token(
            token="fcm_tok_1",
            device_type="linux",
            device_id="dev-1",
        )
        assert paths_called[0][1] == "/api/notifications/devices/register"
        assert paths_called[1][1] == "/api/device-tokens"
        assert paths_called[1][2]["device_token"] == "fcm_tok_1"
        assert paths_called[1][2]["token"] == "fcm_tok_1"

        # 2. Send notification returns Mapping-compatible response
        notif = await client.notifications.send_notification(
            title="Hello",
            body="World",
            recipient_user_id="10",
        )
        assert notif.success is True
        assert notif.message_id == "msg_777"
        assert notif["success"] is True

        # 3. Get registered devices extracts from "devices"
        devices = await client.notifications.get_registered_devices()
        assert devices == [{"id": 1, "device_type": "linux"}]

        # 4. Sign in triggers on_session_activated -> re-syncs token; sign_out triggers unlink
        await client.auth.sign_in_with_email_and_password(email="u@hosteday.com", password="pw")
        await client.auth.sign_out()
        unregister_calls = [p for p in paths_called if p[1] == "/api/notifications/devices/unregister"]
        assert len(unregister_calls) == 1
        assert unregister_calls[0][2]["action"] == "unlink"
        assert unregister_calls[0][2]["logout_only"] is True


@pytest.mark.asyncio
async def test_jobs_dispatch_status_list_and_mapping_compat() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/api/jobs":
            return httpx.Response(
                202,
                json={"job_id": "job_42", "status": "queued", "message": "Accepted"},
            )
        if request.method == "GET" and request.url.path == "/api/jobs/job_42":
            return httpx.Response(200, json={"id": "job_42", "status": "completed"})
        if request.method == "GET" and request.url.path == "/api/jobs":
            return httpx.Response(200, json={"data": [{"id": "job_42", "status": "completed"}]})
        return httpx.Response(404)

    cfg = HostedayConfig(project_domain="demo.hosteday.com")
    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async with HostedayClient(
        config=cfg,
        http_client=mock_http,
        token_provider=StaticHostedayTokenProvider("jwt_1"),
        enable_active_probe=False,
    ) as client:
        res = await client.jobs.dispatch(name="SendReport", payload={"x": 1}, delay_seconds=5)
        assert res.job_id == "job_42"
        assert res.status == "queued"
        assert res.success is True
        assert res["job_id"] == "job_42"
        with pytest.raises(TypeError):
            res["status"] = "mutated"  # type: ignore[index]

        status = await client.jobs.get_status("job_42")
        assert status.status == "completed"

        listed = await client.jobs.list_jobs(page=1, per_page=10, status="completed")
        assert listed["data"][0]["id"] == "job_42"


@pytest.mark.asyncio
async def test_connectivity_hybrid_and_features() -> None:
    def probe_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            raise httpx.ConnectError("head blocked")
        return httpx.Response(200)

    cfg = HostedayConfig(project_domain="demo.hosteday.com")
    probe_http = httpx.AsyncClient(transport=httpx.MockTransport(probe_handler))
    conn = HostedayConnectivity(
        config=cfg,
        probe_client=probe_http,
        enable_active_probe=False,
    )
    conn.report_failure()
    assert conn.is_connected is False
    assert await conn.check_now() is True
    assert conn.is_connected is True
    await conn.dispose()
    await probe_http.aclose()

    features = HostedayFeatures.from_dict(
        {"push_notifications": "1", "realtime_websockets": 0, "database_management": "false"}
    )
    assert features.is_notifications_enabled is True
    assert features.is_realtime_enabled is False
    assert features.is_database_enabled is False


def test_cli_setup_fetch_and_write(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer setup_tok"
        assert request.url.params["project"] == "my-store"
        return httpx.Response(
            200,
            json={
                "data": {
                    "project_domain": "my-store.hosteday.com",
                    "project_api_key": "pk_live_1",
                    "notifications_enabled": True,
                }
            },
        )

    sync_client = httpx.Client(transport=httpx.MockTransport(handler))
    manifest = fetch_manifest(project="my-store", token="setup_tok", client=sync_client)
    sync_client.close()

    json_out = write_config(manifest, output=tmp_path / "hosteday_config.json", fmt="json")
    assert json.loads(json_out.read_text(encoding="utf-8"))["project_domain"] == "my-store.hosteday.com"

    env_out = write_config(manifest, output=tmp_path / ".env", fmt="env")
    env_text = env_out.read_text(encoding="utf-8")
    assert "HOSTEDAY_PROJECT_DOMAIN=my-store.hosteday.com" in env_text
    assert "HOSTEDAY_NOTIFICATIONS_ENABLED=true" in env_text

    # Missing args returns non-zero exit code cleanly
    assert cli_main(["--project", "", "--token", ""]) == 1
