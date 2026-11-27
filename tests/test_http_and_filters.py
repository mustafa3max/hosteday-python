"""Tests for HTTP transport, QueryBuilder (Laravel filters), ResponseReader, and HostedayException."""

from __future__ import annotations

import httpx
import pytest

from hosteday import (
    MAX_FILTER_VALUES,
    MAX_FILTERS,
    HostedayClient,
    HostedayConfig,
    HostedayException,
    HostedayResponseReader,
    StaticHostedayTokenProvider,
)


@pytest.mark.asyncio
async def test_crud_index_show_create_update_delete_and_filters() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if request.method == "GET" and request.url.path == "/api/products":
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "message": None,
                    "data": {
                        "current_page": 2,
                        "per_page": 15,
                        "data": [{"id": 7, "name": "Laptop", "price": "1999.99"}],
                        "next_page_url": "https://demo.hosteday.com/api/products?page=3",
                        "prev_page_url": "https://demo.hosteday.com/api/products?page=1",
                        "from": 16,
                        "to": 30,
                        "total": 45,
                        "last_page": 3,
                    },
                },
            )
        if request.method == "GET" and request.url.raw_path == b"/api/products/a%2Fb":
            return httpx.Response(
                200,
                json={"success": True, "data": {"id": "a/b", "name": "Encoded"}},
            )
        if request.method == "POST":
            return httpx.Response(201, json={"success": True, "data": {"id": 99}})
        if request.method == "PATCH":
            return httpx.Response(200, json={"success": True, "data": {"id": 99, "name": "New"}})
        if request.method == "DELETE":
            return httpx.Response(204, text="")
        return httpx.Response(404, json={"message": "Not found"})

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    cfg = HostedayConfig(project_domain="demo.hosteday.com", api_token="proj_key")

    async with HostedayClient(
        config=cfg,
        http_client=mock_http,
        token_provider=StaticHostedayTokenProvider("user_jwt"),
        enable_active_probe=False,
    ) as client:
        page = await client.index(
            "/api/products",
            page=2,
            search="lap",
            filters={"status": ["active", "active", "pending"], "in_stock": True},
            relation_field="category_id",
            relation_value=5,
        )
        assert page.current_page == 2
        assert page.has_next_page is True
        assert page.has_previous_page is True
        assert page.items[0]["price"] == "1999.99"  # no forced coercion

        req0 = captured[0]
        assert req0.headers["X-Api-Token"] == "proj_key"
        assert "Authorization" not in req0.headers
        assert "filters%5Bstatus%5D%5B%5D=active" in str(req0.url)
        assert "filters%5Bstatus%5D%5B%5D=pending" in str(req0.url)
        assert str(req0.url).count("active") == 1  # deduplicated
        assert "filters%5Bin_stock%5D=true" in str(req0.url)
        assert "relation_field=category_id" in str(req0.url)
        assert "relation_value=5" in str(req0.url)

        shown = await client.show("/products", id="a/b")
        assert shown["id"] == "a/b"

        created = await client.create("/products", body={"name": "Phone"})
        assert created["data"]["id"] == 99
        assert captured[2].headers["Authorization"] == "Bearer user_jwt"
        assert captured[2].headers["Content-Type"] == "application/json"

        updated = await client.update("/products", id=99, body={"name": "New"})
        assert updated["data"]["name"] == "New"

        deleted = await client.delete("/products", id=99)
        assert deleted == {}


@pytest.mark.asyncio
async def test_filter_limits_validation_and_401_without_network() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            422,
            json={
                "message": "The given data was invalid.",
                "errors": {"email": ["The email field is required."]},
            },
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    cfg = HostedayConfig(project_domain="demo.hosteday.com")

    async with HostedayClient(
        config=cfg, http_client=mock_http, enable_active_probe=False
    ) as client:
        # Exceeding MAX_FILTERS (20)
        too_many = {f"f_{i}": "x" for i in range(MAX_FILTERS + 1)}
        with pytest.raises(ValueError, match="maximum of 20"):
            await client.index("/products", filters=too_many)

        # Exceeding MAX_FILTER_VALUES (100)
        with pytest.raises(ValueError, match="maximum of 100"):
            await client.index("/products", filters={"tag": list(range(MAX_FILTER_VALUES + 1))})

        # Invalid field name
        with pytest.raises(ValueError, match="letters, numbers, and underscores"):
            await client.index("/products", filters={"bad-field": "1"})

        # Missing relation partner
        with pytest.raises(ValueError, match="provided together"):
            await client.index("/products", relation_field="category_id")

        # Filters not allowed with id
        with pytest.raises(ValueError, match="id is omitted"):
            await client.get("/products", id=1, filters={"status": "active"})

        # Missing auth token throws 401 before network
        with pytest.raises(HostedayException) as auth_err:
            await client.create("/products", body={"name": "X"})
        assert auth_err.value.is_unauthenticated
        assert calls == 0

        # 422 Laravel validation error parsing
        with pytest.raises(HostedayException) as val_err:
            await client.get("/products")
        assert val_err.value.is_validation_error
        assert val_err.value.display_message == "The email field is required."
        assert val_err.value.first_error_for("email") == "The email field is required."


def test_response_reader_rejects_malformed_envelopes() -> None:
    with pytest.raises(HostedayException, match="success must be true"):
        HostedayResponseReader.show({"success": 1, "data": {"id": 1}})

    with pytest.raises(HostedayException, match="positive integer"):
        HostedayResponseReader.index(
            {
                "success": True,
                "data": {"current_page": 0, "per_page": 15, "data": []},
            }
        )
