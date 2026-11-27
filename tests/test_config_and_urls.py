"""Tests for HostedayConfig, HostedayUrlResolver security guardrails, and HostedayStaticPages."""

from __future__ import annotations

import pytest

from hosteday import HostedayConfig, HostedayStaticPages, HostedayUrlResolver


def test_url_resolver_api_dedup_and_localhost_preservation() -> None:
    resolver = HostedayUrlResolver(project_domain="max.hosteday.com")
    assert resolver.host == "https://max.hosteday.com"
    assert resolver.api_base_url == "https://max.hosteday.com/api"

    for raw in (
        "products",
        "/products",
        "/api/products",
        "/products//",
        "https://max.hosteday.com/api/products",
    ):
        assert resolver.api(raw) == "https://max.hosteday.com/api/products"

    local = HostedayUrlResolver(project_domain="http://localhost:8787/")
    assert local.host == "http://localhost:8787"
    assert local.api("/items") == "http://localhost:8787/api/items"


def test_url_resolver_blocks_path_traversal_fragments_and_foreign_origin() -> None:
    resolver = HostedayUrlResolver(project_domain="max.hosteday.com")

    for bad_path in (
        "../secret",
        "/products/../../etc/passwd",
        "/products/%2e%2e/secret",
        "/products/a%2fb",
        "/products/a\\b",
        "/products#section",
        "https://evil.example.com/api/products",
        "https://user:pass@max.hosteday.com/api/products",
    ):
        with pytest.raises(ValueError):
            resolver.api(bad_path)


def test_static_pages_and_storage_urls() -> None:
    resolver = HostedayUrlResolver(project_domain="max.hosteday.com")
    pages = HostedayStaticPages(resolver)
    assert pages["info"] == "https://max.hosteday.com/info"
    assert pages["/about/"] == "https://max.hosteday.com/about"

    with pytest.raises(ValueError):
        _ = pages["a/b"]

    assert resolver.storage("products/img.png") == "https://max.hosteday.com/storage/products/img.png"
    assert (
        resolver.storage("/storage/products/img.png")
        == "https://max.hosteday.com/storage/products/img.png"
    )
    assert resolver.storage("https://cdn.example.com/x.png") == "https://cdn.example.com/x.png"


def test_realtime_host_and_port_normalization() -> None:
    cfg = HostedayConfig(
        project_domain="demo.hosteday.com",
        pusher_key="app_key",
        realtime_host="ws3.hosteday.com",
        realtime_scheme="wss",
        realtime_port=8080,
    )
    assert cfg.realtime_url == "wss://ws.hosteday.com:443/app/app_key"
    assert cfg.sign_in_path == "/api/auth/login"
    assert cfg.broadcasting_auth_path == "/api/broadcasting/auth-manual"


def test_config_from_env() -> None:
    cfg = HostedayConfig.from_env(
        environ={
            "HOSTEDAY_PROJECT_DOMAIN": "env.hosteday.com",
            "HOSTEDAY_PROJECT_API_KEY": "secret_env",
            "HOSTEDAY_REALTIME_SCHEME": "ws",
            "HOSTEDAY_REALTIME_PORT": "6001",
            "HOSTEDAY_FEATURES": '{"push_notifications": false, "realtime_websockets": true}',
        }
    )
    assert cfg.host == "https://env.hosteday.com"
    assert cfg.api_token == "secret_env"
    assert cfg.realtime_port == 6001
    assert cfg.features.is_notifications_enabled is False
    assert cfg.features.is_realtime_enabled is True
