"""Async HTTP transport for HosteDay REST APIs built on ``httpx``."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

import httpx

from hosteday.config.hosteday_config import HostedayConfig
from hosteday.exceptions import HostedayException
from hosteday.http.query_builder import QueryBuilder

if TYPE_CHECKING:
    from hosteday.auth.hosteday_token_provider import HostedayTokenProvider

_SUPPORTED_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})
_BODY_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class HostedayHttpClient:
    """Low-level async HTTP client for HosteDay APIs."""

    def __init__(
        self,
        *,
        config: HostedayConfig,
        token_provider: HostedayTokenProvider | None = None,
        client: httpx.AsyncClient | None = None,
        timeout: float = 30.0,
        on_network_result: Callable[[bool], None] | None = None,
    ) -> None:
        self.config: HostedayConfig = config
        self.token_provider: HostedayTokenProvider | None = token_provider
        self.timeout: float = timeout
        self.on_network_result: Callable[[bool], None] | None = on_network_result
        self._owns_client: bool = client is None
        self._client: httpx.AsyncClient = client or httpx.AsyncClient(timeout=timeout)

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
        if id is not None and filters:
            raise ValueError(
                "filters are supported only for index GET requests when id is omitted."
            )

        return await self.request(
            method="GET",
            path=path,
            id=id,
            query_parameters=QueryBuilder.build_resource_query_parameters(
                query_parameters=query_parameters,
                search=search,
                filters=filters,
                relation_field=relation_field,
                relation_value=relation_value,
            ),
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
        with_auth: bool = False,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return await self.request(
            method="POST",
            path=path,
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
        with_auth: bool = False,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return await self.request(
            method="PUT",
            path=path,
            id=id,
            body=body,
            query_parameters=QueryBuilder.build_resource_query_parameters(
                query_parameters=query_parameters,
                relation_field=relation_field,
                relation_value=relation_value,
            ),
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
        with_auth: bool = False,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return await self.request(
            method="PATCH",
            path=path,
            id=id,
            body=body,
            query_parameters=QueryBuilder.build_resource_query_parameters(
                query_parameters=query_parameters,
                relation_field=relation_field,
                relation_value=relation_value,
            ),
            with_auth=with_auth,
            headers=headers,
            timeout=timeout,
        )

    async def delete(
        self,
        path: str,
        *,
        id: Any = None,
        body: Mapping[str, Any] | None = None,
        relation_field: str | None = None,
        relation_value: Any = None,
        query_parameters: Mapping[str, Any] | None = None,
        with_auth: bool = False,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return await self.request(
            method="DELETE",
            path=path,
            id=id,
            body=body,
            query_parameters=QueryBuilder.build_resource_query_parameters(
                query_parameters=query_parameters,
                relation_field=relation_field,
                relation_value=relation_value,
            ),
            with_auth=with_auth,
            headers=headers,
            timeout=timeout,
        )

    async def post_form(
        self,
        path: str,
        *,
        data: Mapping[str, str],
        with_auth: bool = True,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        """Sends an ``application/x-www-form-urlencoded`` POST request (used by broadcasting auth)."""
        url = self.config.uri(path)
        request_headers = await self._build_headers(
            with_auth=with_auth,
            has_json_body=False,
            headers=headers,
        )
        request_headers["Content-Type"] = "application/x-www-form-urlencoded"
        try:
            response = await self._client.post(
                url,
                data=dict(data),
                headers=request_headers,
                timeout=timeout if timeout is not None else self.timeout,
            )
            if self.on_network_result is not None:
                self.on_network_result(True)
            return response
        except httpx.TimeoutException as exc:
            if self.on_network_result is not None:
                self.on_network_result(False)
            raise HostedayException("Hosteday request timed out.", error=exc) from exc
        except httpx.HTTPError as exc:
            if self.on_network_result is not None:
                self.on_network_result(False)
            raise HostedayException(f"Hosteday network error: {exc}", error=exc) from exc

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
        normalized_method = method.strip().upper()
        if normalized_method not in _SUPPORTED_METHODS:
            raise HostedayException(f"Unsupported HTTP method: {method}")

        has_json_body = body is not None and normalized_method in _BODY_METHODS

        url = self.config.uri(path)
        if id is not None:
            url = QueryBuilder.append_id_to_url(url, id)

        base_url, params = QueryBuilder.flatten_query_parameters(url, query_parameters)

        request_headers = await self._build_headers(
            with_auth=with_auth,
            has_json_body=has_json_body,
            headers=headers,
        )

        effective_timeout = timeout if timeout is not None else self.timeout

        try:
            response = await self._client.request(
                method=normalized_method,
                url=base_url,
                params=tuple(params) if params else None,
                headers=request_headers,
                content=json.dumps(dict(body)).encode("utf-8") if has_json_body and body is not None else None,
                timeout=effective_timeout,
            )
        except httpx.TimeoutException as exc:
            if self.on_network_result is not None:
                self.on_network_result(False)
            raise HostedayException("Hosteday request timed out.", error=exc) from exc
        except httpx.HTTPError as exc:
            if self.on_network_result is not None:
                self.on_network_result(False)
            raise HostedayException(f"Hosteday network error: {exc}", error=exc) from exc

        if self.on_network_result is not None:
            self.on_network_result(True)

        try:
            decoded = self._decode_response(response.text)
        except HostedayException as err:
            raise HostedayException(
                f"HTTP {response.status_code}: {err.message}",
                status_code=response.status_code,
                response={"raw_body": response.text},
                error=err.error,
            ) from err

        if response.status_code < 200 or response.status_code >= 300:
            raise HostedayException.from_response(
                decoded,
                status_code=response.status_code,
            )

        return decoded

    async def _build_headers(
        self,
        *,
        with_auth: bool,
        has_json_body: bool,
        headers: Mapping[str, str] | None = None,
    ) -> dict[str, str]:
        result: dict[str, str] = {
            "Accept": "application/json",
            **self.config.default_headers,
        }
        if has_json_body:
            result["Content-Type"] = "application/json"

        if headers:
            result.update(headers)

        if with_auth:
            token = (
                await self.token_provider.get_token()
                if self.token_provider is not None
                else None
            )
            clean_token = token.strip() if token else ""
            if not clean_token:
                raise HostedayException(
                    "Missing authentication token.",
                    status_code=401,
                )
            result["Authorization"] = f"Bearer {clean_token}"

        return result

    @staticmethod
    def _decode_response(body: str) -> dict[str, Any]:
        clean = body.strip()
        if not clean:
            return {}
        try:
            decoded = json.loads(clean)
        except json.JSONDecodeError as exc:
            raise HostedayException(
                "Hosteday returned an invalid JSON response.",
                error=exc,
            ) from exc

        if isinstance(decoded, dict):
            return decoded
        return {"data": decoded}

    async def close(self) -> None:
        """Closes the underlying ``httpx.AsyncClient`` when owned by this instance."""
        if self._owns_client:
            await self._client.aclose()
