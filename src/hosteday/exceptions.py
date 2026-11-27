"""Unified exception hierarchy for the HosteDay Python SDK."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class HostedayException(Exception):
    """Represents an error returned while communicating with HosteDay services."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        validation_errors: Mapping[str, list[str]] | None = None,
        response: Mapping[str, Any] | None = None,
        error: BaseException | None = None,
    ) -> None:
        super().__init__(message)
        self.message: str = message
        self.status_code: int | None = status_code
        self.validation_errors: dict[str, list[str]] = (
            {str(k): list(v) for k, v in validation_errors.items()}
            if validation_errors
            else {}
        )
        self.response: dict[str, Any] | None = dict(response) if response is not None else None
        self.error: BaseException | None = error

    @classmethod
    def from_response(
        cls,
        response: Mapping[str, Any],
        *,
        status_code: int | None = None,
        error: BaseException | None = None,
    ) -> HostedayException:
        """Creates a ``HostedayException`` from a decoded API response mapping."""
        message = cls._extract_message(response)
        if message is None:
            if status_code == 429:
                message = "Too many requests (HTTP 429)."
            else:
                message = f"Hosteday request failed (HTTP {status_code})."

        validation_errors = cls._extract_validation_errors(response)
        return cls(
            message,
            status_code=status_code,
            validation_errors=validation_errors,
            response=response,
            error=error,
        )

    @property
    def has_validation_errors(self) -> bool:
        return bool(self.validation_errors)

    @property
    def is_validation_error(self) -> bool:
        return self.status_code == 422

    @property
    def is_unauthenticated(self) -> bool:
        return self.status_code == 401

    @property
    def is_forbidden(self) -> bool:
        return self.status_code == 403

    @property
    def is_not_found(self) -> bool:
        return self.status_code == 404

    @property
    def is_server_error(self) -> bool:
        return self.status_code is not None and self.status_code >= 500

    def first_error_for(self, field: str) -> str | None:
        """Returns the first validation error for ``field``, when available."""
        errors = self.validation_errors.get(field)
        if not errors:
            return None
        return errors[0]

    @property
    def first_validation_error(self) -> str | None:
        """Returns the first validation error from any field, when available."""
        for errors in self.validation_errors.values():
            if errors:
                return errors[0]
        return None

    @property
    def display_message(self) -> str:
        """Returns the first validation error when present, otherwise ``message``."""
        return self.first_validation_error or self.message

    def __str__(self) -> str:
        parts: list[str] = [f"message: {self.message}"]
        if self.status_code is not None:
            parts.append(f"status_code: {self.status_code}")
        if self.validation_errors:
            parts.append(f"validation_errors: {self.validation_errors}")
        if self.error is not None:
            parts.append(f"error: {self.error}")
        return f"HostedayException({', '.join(parts)})"

    @staticmethod
    def _extract_message(response: Mapping[str, Any]) -> str | None:
        raw_message = response.get("message")
        if isinstance(raw_message, str) and raw_message.strip():
            return raw_message.strip()

        raw_error = response.get("error")
        if isinstance(raw_error, str) and raw_error.strip():
            return raw_error.strip()

        if isinstance(raw_error, Mapping):
            nested = raw_error.get("message")
            if isinstance(nested, str) and nested.strip():
                return nested.strip()

        return None

    @staticmethod
    def _extract_validation_errors(response: Mapping[str, Any]) -> dict[str, list[str]]:
        raw_errors = response.get("errors")
        if not isinstance(raw_errors, Mapping):
            return {}

        result: dict[str, list[str]] = {}
        for key, value in raw_errors.items():
            field = str(key)
            if isinstance(value, list):
                result[field] = [str(item) for item in value]
            elif isinstance(value, str):
                result[field] = [value]
            else:
                result[field] = [str(value)]
        return result


class HostedayAuthException(HostedayException):
    """Represents an authentication-specific HosteDay error with a machine-readable code."""

    def __init__(
        self,
        message: str,
        *,
        code: str,
        status_code: int | None = None,
        validation_errors: Mapping[str, list[str]] | None = None,
        response: Mapping[str, Any] | None = None,
        error: BaseException | None = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status_code,
            validation_errors=validation_errors,
            response=response,
            error=error,
        )
        self.code: str = code

    @classmethod
    def from_hosteday_exception(cls, exception: HostedayException) -> HostedayAuthException:
        """Converts a general ``HostedayException`` into a ``HostedayAuthException``."""
        raw_error: Any = None
        if exception.response is not None:
            raw_error = exception.response.get("error", exception.response)

        server_code: str | None = None
        if isinstance(raw_error, Mapping):
            raw_code = raw_error.get("code") or raw_error.get("error_code")
            if raw_code is not None and str(raw_code).strip():
                server_code = str(raw_code).strip()

        return cls(
            exception.message,
            code=server_code or cls._code_from_status(exception.status_code),
            status_code=exception.status_code,
            validation_errors=exception.validation_errors,
            response=exception.response,
            error=exception.error,
        )

    @staticmethod
    def _code_from_status(status_code: int | None) -> str:
        mapping: dict[int, str] = {
            400: "invalid-argument",
            401: "invalid-credentials",
            403: "permission-denied",
            409: "email-already-in-use",
            422: "validation-failed",
        }
        if status_code is None:
            return "auth-request-failed"
        return mapping.get(status_code, "auth-request-failed")

    def __str__(self) -> str:
        return (
            f"HostedayAuthException("
            f"code: {self.code}, "
            f"message: {self.message}, "
            f"status_code: {self.status_code}, "
            f"error: {self.error}"
            f")"
        )


class HostedayRealtimeAuthorizationException(HostedayException):
    """Exception thrown when broadcasting channel authorization fails."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = 401,
        response: Mapping[str, Any] | None = None,
        error: BaseException | None = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status_code,
            response=response,
            error=error,
        )

    def __str__(self) -> str:
        return f"HostedayRealtimeAuthorizationException: {self.message}"
