"""Static Facade and singleton lifecycle manager for the HosteDay Python SDK."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx

from hosteday.auth.hosteday_auth import HostedayAuth
from hosteday.auth.hosteday_auth_storage import HostedayAuthStorage
from hosteday.auth.hosteday_token_provider import HostedayTokenProvider
from hosteday.config.hosteday_config import HostedayConfig
from hosteday.connectivity.hosteday_connectivity import HostedayConnectivity
from hosteday.features.hosteday_features import HostedayFeatures
from hosteday.hosteday_client import HostedayClient
from hosteday.http.hosteday_http_client import HostedayHttpClient
from hosteday.jobs.hosteday_jobs_client import HostedayJobsClient
from hosteday.notifications.hosteday_notification_client import (
    HostedayNotificationClient,
)
from hosteday.realtime.hosteday_realtime_client import (
    HostedayRealtimeClient,
    WebSocketConnector,
)
from hosteday.web.server import HostedayWebApp


class _HostedayMeta(type):
    """Metaclass exposing static properties directly on ``Hosteday``."""

    _client: HostedayClient | None = None
    _config: HostedayConfig | None = None
    _initializing: asyncio.Future[HostedayClient] | None = None
    _init_lock: asyncio.Lock | None = None

    @property
    def is_initialized(cls) -> bool:
        return cls._client is not None

    @property
    def is_initializing(cls) -> bool:
        return cls._initializing is not None and not cls._initializing.done()

    @property
    def instance(cls) -> HostedayClient:
        if cls._client is None:
            raise RuntimeError(
                "Hosteday has not been initialized. Call Hosteday.initialize_app() first."
            )
        return cls._client

    @property
    def client(cls) -> HostedayClient:
        return cls.instance

    @property
    def config(cls) -> HostedayConfig:
        if cls._config is None:
            raise RuntimeError(
                "Hosteday has not been initialized. Call Hosteday.initialize_app() first."
            )
        return cls._config

    @property
    def auth(cls) -> HostedayAuth:
        return cls.client.auth

    @property
    def http(cls) -> HostedayHttpClient:
        return cls.client.http

    @property
    def realtime(cls) -> HostedayRealtimeClient:
        return cls.client.realtime

    @property
    def notifications(cls) -> HostedayNotificationClient:
        return cls.client.notifications

    @property
    def jobs(cls) -> HostedayJobsClient:
        return cls.client.jobs

    @property
    def features(cls) -> HostedayFeatures:
        return cls.client.features

    @property
    def connectivity(cls) -> HostedayConnectivity:
        return cls.client.connectivity

    @property
    def is_online(cls) -> bool:
        return cls.client.connectivity.is_connected


class Hosteday(metaclass=_HostedayMeta):
    """Global HosteDay application entry point (Static Facade)."""

    CONFIG_FILE_PATH: str = "hosteday_config.json"

    def __new__(cls, *args: Any, **kwargs: Any) -> Hosteday:
        raise TypeError("Hosteday is a static facade and cannot be instantiated directly.")

    @classmethod
    def _get_lock(cls) -> asyncio.Lock:
        if cls._init_lock is None:
            cls._init_lock = asyncio.Lock()
        return cls._init_lock

    @classmethod
    async def initialize_app(
        cls,
        *,
        config: HostedayConfig | None = None,
        options: Mapping[str, Any] | None = None,
        config_path: str | Path | None = None,
        firebase_config_path: str | Path | None = None,
        token_provider: HostedayTokenProvider | None = None,
        auth_storage: HostedayAuthStorage | None = None,
        connect_realtime: bool = True,
        http_client: httpx.AsyncClient | None = None,
        connectivity: HostedayConnectivity | None = None,
        enable_active_probe: bool = True,
        ws_connector: WebSocketConnector | None = None,
    ) -> HostedayClient:
        """Initializes the global HosteDay singleton with in-flight deduplication and atomic rollback."""
        lock = cls._get_lock()
        is_leader = False
        in_flight: asyncio.Future[HostedayClient]

        async with lock:
            if cls._client is not None:
                raise RuntimeError(
                    "Hosteday is already initialized. "
                    "Use Hosteday.client or call Hosteday.dispose() first."
                )
            if cls._initializing is not None and not cls._initializing.done():
                in_flight = cls._initializing
            else:
                loop = asyncio.get_running_loop()
                in_flight = loop.create_future()
                cls._initializing = in_flight
                is_leader = True

        if not is_leader:
            return await in_flight

        app_client: HostedayClient | None = None
        try:
            app_config = cls._resolve_config(
                config=config,
                options=options,
                config_path=config_path,
                firebase_config_path=firebase_config_path,
            )
            app_client = HostedayClient(
                config=app_config,
                token_provider=token_provider,
                http_client=http_client,
                auth_storage=auth_storage,
                connectivity=connectivity,
                enable_active_probe=enable_active_probe,
                ws_connector=ws_connector,
            )

            await app_client.initialize()

            if (
                connect_realtime
                and app_config.has_realtime
                and app_config.features.is_realtime_enabled
            ):
                try:
                    await app_client.realtime.connect()
                except Exception:
                    # Realtime errors are surfaced via Hosteday.realtime.on_error
                    # without blocking application startup.
                    pass

            async with lock:
                cls._config = app_config
                cls._client = app_client
                if not in_flight.done():
                    in_flight.set_result(app_client)
                cls._initializing = None

            return app_client
        except BaseException as exc:
            if app_client is not None:
                try:
                    await app_client.dispose()
                except Exception:
                    pass
            async with lock:
                cls._client = None
                cls._config = None
                if not in_flight.done():
                    in_flight.set_exception(exc)
                cls._initializing = None
            raise

    @classmethod
    def _resolve_config(
        cls,
        *,
        config: HostedayConfig | None,
        options: Mapping[str, Any] | None,
        config_path: str | Path | None,
        firebase_config_path: str | Path | None = None,
    ) -> HostedayConfig:
        if config is not None:
            return config
        if options is not None:
            return HostedayConfig.from_options(
                options,
                firebase_config_path=firebase_config_path,
            )
        target_path = config_path if config_path is not None else cls.CONFIG_FILE_PATH
        return HostedayConfig.from_file(
            target_path,
            firebase_config_path=firebase_config_path,
        )

    @classmethod
    async def connect_realtime(cls) -> None:
        await cls.realtime.connect()

    @classmethod
    async def disconnect_realtime(cls) -> None:
        await cls.realtime.disconnect()

    @classmethod
    def create_web_app(
        cls,
        *,
        title: str = "HosteDay Web App",
        config: HostedayConfig | None = None,
        options: Mapping[str, Any] | None = None,
        config_path: str | Path | None = None,
        firebase_config_path: str | Path | None = None,
        auth_storage: HostedayAuthStorage | None = None,
        session_path: str | Path | None = None,
        static_dir: str | Path | None = None,
        connect_realtime: bool = False,
        enable_active_probe: bool = True,
        http_client: httpx.AsyncClient | None = None,
        auto_initialize: bool = True,
    ) -> HostedayWebApp:
        """Creates an embedded ``HostedayWebApp`` with built-in BFF routes and SPA serving."""
        return HostedayWebApp(
            title=title,
            config=config,
            options=options,
            config_path=config_path,
            firebase_config_path=firebase_config_path,
            auth_storage=auth_storage,
            session_path=session_path,
            static_dir=static_dir,
            connect_realtime=connect_realtime,
            enable_active_probe=enable_active_probe,
            http_client=http_client,
            auto_initialize=auto_initialize,
        )

    @classmethod
    def serve_web(
        cls,
        *,
        host: str = "127.0.0.1",
        port: int = 8000,
        log_level: str = "info",
        title: str = "HosteDay Web App",
        config: HostedayConfig | None = None,
        options: Mapping[str, Any] | None = None,
        config_path: str | Path | None = None,
        firebase_config_path: str | Path | None = None,
        auth_storage: HostedayAuthStorage | None = None,
        session_path: str | Path | None = None,
        static_dir: str | Path | None = None,
        connect_realtime: bool = False,
        enable_active_probe: bool = True,
    ) -> None:
        """Creates and immediately serves a ``HostedayWebApp``."""
        web_app = cls.create_web_app(
            title=title,
            config=config,
            options=options,
            config_path=config_path,
            firebase_config_path=firebase_config_path,
            auth_storage=auth_storage,
            session_path=session_path,
            static_dir=static_dir,
            connect_realtime=connect_realtime,
            enable_active_probe=enable_active_probe,
        )
        web_app.serve(host=host, port=port, log_level=log_level)

    @classmethod
    def run_web(
        cls,
        *,
        host: str = "127.0.0.1",
        port: int = 8000,
        log_level: str = "info",
        title: str = "HosteDay Web App",
        config: HostedayConfig | None = None,
        options: Mapping[str, Any] | None = None,
        config_path: str | Path | None = None,
        firebase_config_path: str | Path | None = None,
        auth_storage: HostedayAuthStorage | None = None,
        session_path: str | Path | None = None,
        static_dir: str | Path | None = None,
        connect_realtime: bool = False,
        enable_active_probe: bool = True,
    ) -> None:
        """Alias for :meth:`serve_web`."""
        cls.serve_web(
            host=host,
            port=port,
            log_level=log_level,
            title=title,
            config=config,
            options=options,
            config_path=config_path,
            firebase_config_path=firebase_config_path,
            auth_storage=auth_storage,
            session_path=session_path,
            static_dir=static_dir,
            connect_realtime=connect_realtime,
            enable_active_probe=enable_active_probe,
        )

    @classmethod
    async def dispose(cls) -> None:
        """Releases all SDK resources and resets the singleton so ``initialize_app`` may be called again."""
        current_client = cls._client
        cls._client = None
        cls._config = None
        cls._initializing = None
        cls._init_lock = None
        if current_client is not None:
            await current_client.dispose()
