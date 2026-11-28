"""Composition Root and high-level HosteDay SDK client."""

from __future__ import annotations

from collections.abc import Mapping
from types import TracebackType
from typing import Any

import httpx

from hosteday.auth.hosteday_auth import HostedayAuth
from hosteday.auth.hosteday_auth_storage import (
    HostedayAuthStorage,
    HostedayAuthStorageKeys,
    MemoryHostedayAuthStorage,
)
from hosteday.auth.hosteday_token_provider import (
    HostedayAuthTokenProvider,
    HostedayCombinedTokenProvider,
    HostedayTokenProvider,
)
from hosteday.config.hosteday_config import HostedayConfig
from hosteday.config.hosteday_url_resolver import HostedayStaticPages
from hosteday.connectivity.hosteday_connectivity import HostedayConnectivity
from hosteday.exceptions import HostedayException
from hosteday.features.hosteday_features import HostedayFeatures
from hosteday.http.hosteday_http_client import HostedayHttpClient
from hosteday.http.hosteday_response_reader import HostedayPage, HostedayResponseReader
from hosteday.jobs.hosteday_jobs_client import HostedayJobsClient
from hosteday.notifications.hosteday_notification_client import (
    HostedayNotificationClient,
)
from hosteday.realtime.hosteday_realtime_client import (
    HostedayRealtimeClient,
    WebSocketConnector,
)


class HostedayClient:
    """High-level client owning all HosteDay sub-services and lifecycle hooks."""

    def __init__(
        self,
        *,
        config: HostedayConfig,
        token_provider: HostedayTokenProvider | None = None,
        http_client: httpx.AsyncClient | None = None,
        auth_storage: HostedayAuthStorage | None = None,
        features: HostedayFeatures | None = None,
        connectivity: HostedayConnectivity | None = None,
        enable_active_probe: bool = True,
        ws_connector: WebSocketConnector | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.config: HostedayConfig = config
        self.token_provider: HostedayTokenProvider | None = token_provider
        self.auth_storage: HostedayAuthStorage = auth_storage or MemoryHostedayAuthStorage()
        self.features: HostedayFeatures = features or config.features

        auth_token_provider = HostedayAuthTokenProvider(self.auth_storage)
        self.effective_token_provider: HostedayTokenProvider = HostedayCombinedTokenProvider(
            primary=auth_token_provider,
            fallback=token_provider,
        )

        self.connectivity: HostedayConnectivity = connectivity or HostedayConnectivity(
            config=config,
            enable_active_probe=enable_active_probe,
        )

        def _on_network_result(is_online: bool) -> None:
            if is_online:
                self.connectivity.report_success()
            else:
                self.connectivity.report_failure()

        self.http: HostedayHttpClient = HostedayHttpClient(
            config=config,
            token_provider=self.effective_token_provider,
            client=http_client,
            timeout=timeout,
            on_network_result=_on_network_result,
        )

        async def _realtime_headers() -> dict[str, str]:
            session_token = (
                self.auth.current_session.access_token.strip()
                if self.auth.current_session is not None
                else ""
            )
            current_token = session_token or (
                await self.effective_token_provider.get_token()
                or await self.auth_storage.read(HostedayAuthStorageKeys.ACCESS_TOKEN)
                or ""
            )
            clean_token = current_token.strip()
            headers: dict[str, str] = {
                "Accept": "application/json",
                **self.config.default_headers,
            }
            api_token = self.config.api_token.strip() if self.config.api_token else ""
            if api_token:
                headers["X-Api-Token"] = api_token
                if self.config.api_token_header:
                    headers[self.config.api_token_header] = api_token
            if clean_token:
                headers["Authorization"] = f"Bearer {clean_token}"
            return headers

        self.realtime: HostedayRealtimeClient = HostedayRealtimeClient(
            config=config,
            token_provider=self.effective_token_provider,
            auth_storage=self.auth_storage,
            headers_callback=_realtime_headers,
            http_client=http_client,
            ws_connector=ws_connector,
        )

        self.notifications: HostedayNotificationClient = HostedayNotificationClient(
            config=config,
            http=self.http,
            token_provider=self.effective_token_provider,
        )

        self.jobs: HostedayJobsClient = HostedayJobsClient(
            config=config,
            http=self.http,
            token_provider=self.effective_token_provider,
        )

        async def _on_session_activated(_user: Any) -> None:
            current_device_token = self.notifications.current_token
            if current_device_token:
                try:
                    access_token = await self.auth.get_access_token()
                    await self.notifications.sync_device_token(
                        token=current_device_token,
                        access_token=access_token,
                        device_id=self.notifications.current_device_id,
                        device_type=self.notifications.current_device_type,
                        device_name=self.notifications.current_device_name,
                    )
                except Exception:
                    pass
            if (
                self.config.has_realtime
                and self.features.is_realtime_enabled
                and not self.realtime.is_connected
            ):
                try:
                    await self.realtime.connect()
                except Exception:
                    pass

        async def _on_before_sign_out() -> None:
            current_device_token = self.notifications.current_token
            if current_device_token:
                try:
                    access_token = await self.auth.get_access_token()
                    await self.notifications.unregister_device_token(
                        token=current_device_token,
                        device_id=self.notifications.current_device_id,
                        action="unlink",
                        logout_only=True,
                        access_token=access_token,
                    )
                except Exception:
                    pass

        self.auth: HostedayAuth = HostedayAuth(
            config=config,
            http=self.http,
            storage=self.auth_storage,
            on_session_cleared=self.realtime.disconnect,
            on_session_activated=_on_session_activated,
            on_before_sign_out=_on_before_sign_out,
        )

    @property
    def host(self) -> str:
        """Root URL of the project, e.g. ``https://max.hosteday.com``."""
        return self.config.host

    @property
    def api_base_url(self) -> str:
        """Effective REST base URL, normally ``{host}/api``."""
        return self.config.api_base_url

    @property
    def static_pages(self) -> HostedayStaticPages:
        """Public static page accessor, e.g. ``client.static_pages['info']``."""
        return HostedayStaticPages(self.config.urls)

    def storage_url(self, path: str) -> str:
        """Resolves a relative public file path under ``/storage``; preserves external HTTP(S) URLs."""
        return self.config.urls.storage(path)

    async def initialize(self) -> None:
        """Restores persisted auth session and starts periodic connectivity probing."""
        await self.auth.initialize()
        self.connectivity.start()

    async def __aenter__(self) -> HostedayClient:
        await self.initialize()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self.dispose()

    # ------------------------------------------------------------------
    # Standard High-Level CRUD Interface
    # ------------------------------------------------------------------

    async def index(
        self,
        path: str,
        *,
        page: int | None = None,
        per_page: int | None = None,
        search: str | None = None,
        filters: Mapping[str, Any] | None = None,
        relation_field: str | None = None,
        relation_value: Any = None,
        query_parameters: Mapping[str, Any] | None = None,
        with_auth: bool = False,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> HostedayPage[dict[str, Any]]:
        """Fetches one paginated page, unwrapping the HosteDay pagination or flat-list envelope."""
        if page is not None and (type(page) is not int or page < 1):
            raise ValueError("page must be a positive integer.")
        if per_page is not None and (type(per_page) is not int or per_page < 1):
            raise ValueError("per_page must be a positive integer.")

        merged_query: dict[str, Any] = dict(query_parameters) if query_parameters else {}
        if page is not None:
            merged_query["page"] = page
        if per_page is not None:
            merged_query["per_page"] = per_page

        response = await self.get(
            path,
            search=search,
            filters=filters,
            relation_field=relation_field,
            relation_value=relation_value,
            query_parameters=merged_query or None,
            with_auth=with_auth,
            headers=headers,
            timeout=timeout,
        )
        return HostedayResponseReader.index(response)

    async def show(
        self,
        path: str,
        *,
        id: Any,
        search: str | None = None,
        relation_field: str | None = None,
        relation_value: Any = None,
        query_parameters: Mapping[str, Any] | None = None,
        with_auth: bool = False,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Fetches a single record by ``id``, unwrapping the HosteDay resource envelope."""
        response = await self.get(
            path,
            id=id,
            search=search,
            relation_field=relation_field,
            relation_value=relation_value,
            query_parameters=query_parameters,
            with_auth=with_auth,
            headers=headers,
            timeout=timeout,
        )
        return HostedayResponseReader.show(response)

    async def create(
        self,
        path: str,
        *,
        body: Mapping[str, Any],
        query_parameters: Mapping[str, Any] | None = None,
        with_auth: bool = True,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Creates a new resource at ``path`` via authenticated ``POST`` and unwraps the record."""
        response = await self.post(
            path,
            body=body,
            query_parameters=query_parameters,
            with_auth=with_auth,
            headers=headers,
            timeout=timeout,
        )
        return HostedayResponseReader.unwrap_record(response)

    async def update(
        self,
        path: str,
        *,
        id: Any,
        body: Mapping[str, Any],
        relation_field: str | None = None,
        relation_value: Any = None,
        query_parameters: Mapping[str, Any] | None = None,
        with_auth: bool = True,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
        partial: bool = True,
    ) -> dict[str, Any]:
        """Updates a resource by ``id`` (auto-falling back from ``PATCH`` to ``PUT`` on 404/405) and unwraps the record."""
        if partial:
            try:
                response = await self.patch(
                    path,
                    id=id,
                    body=body,
                    relation_field=relation_field,
                    relation_value=relation_value,
                    query_parameters=query_parameters,
                    with_auth=with_auth,
                    headers=headers,
                    timeout=timeout,
                )
                return HostedayResponseReader.unwrap_record(response)
            except HostedayException as exc:
                if exc.status_code not in {404, 405}:
                    raise

        response = await self.put(
            path,
            id=id,
            body=body,
            relation_field=relation_field,
            relation_value=relation_value,
            query_parameters=query_parameters,
            with_auth=with_auth,
            headers=headers,
            timeout=timeout,
        )
        return HostedayResponseReader.unwrap_record(response)

    async def delete(
        self,
        path: str,
        *,
        id: Any = None,
        body: Mapping[str, Any] | None = None,
        relation_field: str | None = None,
        relation_value: Any = None,
        query_parameters: Mapping[str, Any] | None = None,
        with_auth: bool = True,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Deletes a resource at ``path`` (with optional ``id``) and returns a normalized result."""
        response = await self.http.delete(
            path,
            id=id,
            body=body,
            relation_field=relation_field,
            relation_value=relation_value,
            query_parameters=query_parameters,
            with_auth=with_auth,
            headers=headers,
            timeout=timeout,
        )
        return HostedayResponseReader.unwrap_delete(response)

    # ------------------------------------------------------------------
    # Low-Level HTTP Methods
    # ------------------------------------------------------------------

    async def request(
        self,
        *,
        method: str,
        path: str,
        id: Any = None,
        body: Mapping[str, Any] | None = None,
        query_parameters: Mapping[str, Any] | None = None,
        with_auth: bool = False,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return await self.http.request(
            method=method,
            path=path,
            id=id,
            body=body,
            query_parameters=query_parameters,
            with_auth=with_auth,
            headers=headers,
            timeout=timeout,
        )

    async def get(
        self,
        path: str,
        *,
        id: Any = None,
        search: str | None = None,
        filters: Mapping[str, Any] | None = None,
        relation_field: str | None = None,
        relation_value: Any = None,
        query_parameters: Mapping[str, Any] | None = None,
        with_auth: bool = False,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return await self.http.get(
            path,
            id=id,
            search=search,
            filters=filters,
            relation_field=relation_field,
            relation_value=relation_value,
            query_parameters=query_parameters,
            with_auth=with_auth,
            headers=headers,
            timeout=timeout,
        )

    async def post(
        self,
        path: str,
        *,
        body: Mapping[str, Any] | None = None,
        query_parameters: Mapping[str, Any] | None = None,
        with_auth: bool = True,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return await self.http.post(
            path,
            body=body,
            query_parameters=query_parameters,
            with_auth=with_auth,
            headers=headers,
            timeout=timeout,
        )

    async def put(
        self,
        path: str,
        *,
        id: Any = None,
        body: Mapping[str, Any] | None = None,
        relation_field: str | None = None,
        relation_value: Any = None,
        query_parameters: Mapping[str, Any] | None = None,
        with_auth: bool = True,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return await self.http.put(
            path,
            id=id,
            body=body,
            relation_field=relation_field,
            relation_value=relation_value,
            query_parameters=query_parameters,
            with_auth=with_auth,
            headers=headers,
            timeout=timeout,
        )

    async def patch(
        self,
        path: str,
        *,
        id: Any = None,
        body: Mapping[str, Any] | None = None,
        relation_field: str | None = None,
        relation_value: Any = None,
        query_parameters: Mapping[str, Any] | None = None,
        with_auth: bool = True,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return await self.http.patch(
            path,
            id=id,
            body=body,
            relation_field=relation_field,
            relation_value=relation_value,
            query_parameters=query_parameters,
            with_auth=with_auth,
            headers=headers,
            timeout=timeout,
        )

    # ------------------------------------------------------------------
    # Realtime REST Event Publishing Helpers
    # ------------------------------------------------------------------

    async def publish_public_event(
        self,
        *,
        channel: str,
        event: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        payload_dict = dict(payload)
        return await self.post(
            self.config.public_events_path,
            with_auth=False,
            body={
                "channel": channel.strip(),
                "event": event,
                "data": payload_dict,
                "payload": payload_dict,
            },
        )

    async def publish_private_event(
        self,
        *,
        channel: str,
        event: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        cleaned = channel.strip()
        normalized = cleaned if cleaned.startswith("private-") else f"private-{cleaned}"
        payload_dict = dict(payload)
        return await self.post(
            self.config.private_events_path,
            with_auth=True,
            body={
                "channel": normalized,
                "event": event,
                "data": payload_dict,
                "payload": payload_dict,
            },
        )

    async def publish_presence_event(
        self,
        *,
        channel: str,
        event: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        cleaned = channel.strip()
        normalized = cleaned if cleaned.startswith("presence-") else f"presence-{cleaned}"
        payload_dict = dict(payload)
        return await self.post(
            self.config.presence_events_path,
            with_auth=True,
            body={
                "channel": normalized,
                "event": event,
                "data": payload_dict,
                "payload": payload_dict,
            },
        )

    # ------------------------------------------------------------------
    # Deterministic Disposal Sequence
    # ------------------------------------------------------------------

    async def dispose(self) -> None:
        """Releases resources in strict order: connectivity -> notifications -> jobs -> realtime -> auth -> http."""
        await self.connectivity.dispose()
        await self.notifications.dispose()
        await self.jobs.dispose()
        await self.realtime.disconnect()
        await self.auth.dispose()
        await self.http.close()
