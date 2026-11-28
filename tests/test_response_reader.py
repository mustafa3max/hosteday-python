"""Tests for flexible paginated & unpaginated ``HostedayResponseReader.index()`` with auto ``/api`` resolution."""

from __future__ import annotations

import httpx
import pytest

from hosteday import (
    Hosteday,
    HostedayConfig,
    MemoryHostedayAuthStorage,
    StaticHostedayTokenProvider,
)


@pytest.mark.asyncio
async def test_client_index_supports_unpaginated_and_paginated_envelopes_with_auto_api_prefix() -> None:
    if Hosteday.is_initialized:
        await Hosteday.dispose()

    seen_paths: list[str] = []
    call_count = 0

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        seen_paths.append(request.url.path)

        # First call: unpaginated flat list envelope {"success": true, "data": [...]}
        if call_count == 1:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": [
                        {"id": 1, "title": "Rolex Daytona", "current_price": 1500},
                        {"id": 2, "title": "Omega Speedmaster", "current_price": 900},
                    ],
                },
            )

        # Second call: paginated envelope {"success": true, "data": {"data": [...], "current_page": 2, ...}}
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "data": [{"id": 3, "title": "Patek Philippe", "current_price": 4200}],
                    "current_page": 2,
                    "per_page": 10,
                    "from": 11,
                    "to": 11,
                    "total": 11,
                    "last_page": 2,
                },
            },
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
    cfg = HostedayConfig(project_domain="demo.hosteday.com", api_token="proj_key")

    await Hosteday.initialize_app(
        config=cfg,
        auth_storage=MemoryHostedayAuthStorage(),
        connect_realtime=False,
        enable_active_probe=False,
        http_client=mock_http,
    )

    try:
        # 1) Unpaginated list
        flat_page = await Hosteday.client.index("/auctions")
        assert seen_paths[0] == "/api/auctions"
        assert len(flat_page.items) == 2
        assert flat_page.items[0]["title"] == "Rolex Daytona"
        assert flat_page.current_page == 1
        assert flat_page.last_page == 1
        assert flat_page.total == 2

        # 2) Paginated list
        paged = await Hosteday.client.index("/auctions", page=2, per_page=10)
        assert seen_paths[1] == "/api/auctions"
        assert len(paged.items) == 1
        assert paged.items[0]["title"] == "Patek Philippe"
        assert paged.current_page == 2
        assert paged.per_page == 10
        assert paged.last_page == 2
        assert paged.total == 11
    finally:
        await Hosteday.dispose()
        await mock_http.aclose()


@pytest.mark.asyncio
async def test_create_update_delete_auto_unwrap_and_patch_to_put_fallback() -> None:
    if Hosteday.is_initialized:
        await Hosteday.dispose()

    methods_seen: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        methods_seen.append(request.method)
        if request.method == "POST" and request.url.path == "/api/notes":
            return httpx.Response(
                201,
                json={"success": True, "data": {"id": 7, "data": "Created note", "user_id": "u1"}},
            )
        if request.method == "PATCH" and request.url.path == "/api/notes/7":
            return httpx.Response(405, json={"message": "Method Not Allowed"})
        if request.method == "PUT" and request.url.path == "/api/notes/7":
            return httpx.Response(
                200,
                json={"success": True, "data": {"id": 7, "data": "Updated via PUT", "user_id": "u1"}},
            )
        if request.method == "DELETE" and request.url.path == "/api/notes/7":
            return httpx.Response(200, json={"success": True, "data": {"id": 7}})
        return httpx.Response(404, json={"message": "Not found"})

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
    cfg = HostedayConfig(project_domain="demo.hosteday.com", api_token="proj_key")

    await Hosteday.initialize_app(
        config=cfg,
        token_provider=StaticHostedayTokenProvider("user_jwt"),
        auth_storage=MemoryHostedayAuthStorage(),
        connect_realtime=False,
        enable_active_probe=False,
        http_client=mock_http,
    )

    try:
        created = await Hosteday.client.create("notes", body={"data": "Created note"})
        assert created == {"id": 7, "data": "Created note", "user_id": "u1"}

        # partial=True attempts PATCH, receives 405, automatically retries with PUT, and unwraps data
        updated = await Hosteday.client.update("notes", id=7, body={"data": "Updated via PUT"})
        assert updated == {"id": 7, "data": "Updated via PUT", "user_id": "u1"}
        assert methods_seen == ["POST", "PATCH", "PUT"]

        deleted = await Hosteday.client.delete("notes", id=7)
        assert deleted == {"deleted": True, "id": 7}
    finally:
        await Hosteday.dispose()
        await mock_http.aclose()
