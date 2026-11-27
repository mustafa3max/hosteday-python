"""Tests for Hosteday static facade initialization, concurrency dedup, rollback, and re-exports."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

import hosteday
import hosteday_python
from hosteday import Hosteday, HostedayConfig, HostedayException, MemoryHostedayAuthStorage


def test_hosteday_python_reexports_all_symbols() -> None:
    assert hosteday_python.Hosteday is hosteday.Hosteday
    assert hosteday_python.HostedayClient is hosteday.HostedayClient
    assert hosteday_python.__version__ == hosteday.__version__


def test_access_before_initialization_raises_runtime_error() -> None:
    assert not Hosteday.is_initialized
    with pytest.raises(RuntimeError, match="has not been initialized"):
        _ = Hosteday.instance
    with pytest.raises(RuntimeError, match="has not been initialized"):
        _ = Hosteday.config


@pytest.mark.asyncio
async def test_initialize_app_deduplicates_concurrent_calls(sample_config: HostedayConfig) -> None:
    class SlowStorage(MemoryHostedayAuthStorage):
        def __init__(self) -> None:
            super().__init__()
            self.read_count = 0

        async def read(self, key: str) -> str | None:
            self.read_count += 1
            await asyncio.sleep(0.05)
            return await super().read(key)

    storage = SlowStorage()
    c1, c2, c3 = await asyncio.gather(
        Hosteday.initialize_app(
            config=sample_config,
            auth_storage=storage,
            connect_realtime=False,
            enable_active_probe=False,
        ),
        Hosteday.initialize_app(
            config=sample_config,
            auth_storage=storage,
            connect_realtime=False,
            enable_active_probe=False,
        ),
        Hosteday.initialize_app(
            config=sample_config,
            auth_storage=storage,
            connect_realtime=False,
            enable_active_probe=False,
        ),
    )

    assert c1 is c2 is c3
    assert storage.read_count == 1
    assert Hosteday.is_initialized
    assert Hosteday.client is c1
    assert Hosteday.config == sample_config

    with pytest.raises(RuntimeError, match="already initialized"):
        await Hosteday.initialize_app(config=sample_config, connect_realtime=False)


@pytest.mark.asyncio
async def test_initialize_app_atomic_rollback_on_failure(sample_config: HostedayConfig) -> None:
    class FailingStorage(MemoryHostedayAuthStorage):
        async def read(self, key: str) -> str | None:
            raise OSError("disk failure")

    with pytest.raises(OSError, match="disk failure"):
        await Hosteday.initialize_app(
            config=sample_config,
            auth_storage=FailingStorage(),
            connect_realtime=False,
            enable_active_probe=False,
        )

    assert not Hosteday.is_initialized
    assert not Hosteday.is_initializing


@pytest.mark.asyncio
async def test_initialize_from_json_file_and_dispose(tmp_path: Path) -> None:
    cfg_file = tmp_path / "hosteday_config.json"
    cfg_file.write_text(
        '{"project_domain": "file-app.hosteday.com", "project_api_key": "k_123"}',
        encoding="utf-8",
    )

    client = await Hosteday.initialize_app(
        config_path=cfg_file,
        connect_realtime=False,
        enable_active_probe=False,
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={}))
        ),
    )
    assert client.host == "https://file-app.hosteday.com"
    assert Hosteday.config.api_token == "k_123"

    await Hosteday.dispose()
    assert not Hosteday.is_initialized


@pytest.mark.asyncio
async def test_missing_config_file_raises_hosteday_exception(tmp_path: Path) -> None:
    with pytest.raises(HostedayException, match="Missing configuration file"):
        await Hosteday.initialize_app(
            config_path=tmp_path / "does_not_exist.json",
            connect_realtime=False,
            enable_active_probe=False,
        )
