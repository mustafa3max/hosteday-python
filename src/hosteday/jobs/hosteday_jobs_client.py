"""Smart background jobs client for HosteDay."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from hosteday.auth.hosteday_token_provider import HostedayTokenProvider
from hosteday.config.hosteday_config import HostedayConfig
from hosteday.exceptions import HostedayException
from hosteday.http.hosteday_http_client import HostedayHttpClient
from hosteday.jobs.hosteday_job_response import HostedayJobResponse


class HostedayJobsClient:
    """Manages HosteDay background jobs: dispatch, status tracking, and listing."""

    def __init__(
        self,
        *,
        config: HostedayConfig,
        http: HostedayHttpClient,
        token_provider: HostedayTokenProvider | None = None,
    ) -> None:
        self.config = config
        self.http = http
        self.token_provider = token_provider
        self._disposed: bool = False

    @property
    def is_enabled(self) -> bool:
        return self.config.jobs_enabled

    async def dispatch(
        self,
        *,
        name: str,
        payload: Mapping[str, Any] | None = None,
        delay_seconds: int | None = None,
        with_auth: bool = True,
    ) -> HostedayJobResponse:
        """Dispatches a background job to the HosteDay queue."""
        self._ensure_not_disposed()
        clean_name = name.strip()
        if not clean_name:
            raise HostedayException("A valid job name is required.")

        body: dict[str, Any] = {"job": clean_name}
        if payload is not None:
            body["payload"] = dict(payload)
        if delay_seconds is not None:
            body["delay_seconds"] = delay_seconds

        response = await self.http.post(
            self.config.jobs_path,
            body=body,
            with_auth=with_auth,
        )
        return HostedayJobResponse.from_json(response)

    async def get_status(
        self,
        job_id: str,
        *,
        with_auth: bool = True,
    ) -> HostedayJobResponse:
        """Retrieves execution status and details of a queued job."""
        self._ensure_not_disposed()
        clean_id = job_id.strip()
        if not clean_id:
            raise HostedayException("A valid job ID is required.")

        response = await self.http.get(
            self.config.jobs_path,
            id=clean_id,
            with_auth=with_auth,
        )
        return HostedayJobResponse.from_json(response)

    async def list_jobs(
        self,
        *,
        page: int | None = None,
        per_page: int | None = None,
        status: str | None = None,
        with_auth: bool = True,
    ) -> dict[str, Any]:
        """Lists scheduled, running, or completed background jobs."""
        self._ensure_not_disposed()
        query_params: dict[str, Any] = {}
        if page is not None:
            query_params["page"] = page
        if per_page is not None:
            query_params["per_page"] = per_page
        if status and status.strip():
            query_params["status"] = status.strip()

        return await self.http.get(
            self.config.jobs_path,
            query_parameters=query_params or None,
            with_auth=with_auth,
        )

    async def dispose(self) -> None:
        self._disposed = True

    def _ensure_not_disposed(self) -> None:
        if self._disposed:
            raise HostedayException("HostedayJobsClient is disposed.")
