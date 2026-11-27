"""Firebase-style authentication service for HosteDay with reactive state streams."""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from hosteday.auth.hosteday_auth_storage import (
    HostedayAuthStorage,
    HostedayAuthStorageKeys,
)
from hosteday.auth.hosteday_session import HostedaySession
from hosteday.auth.hosteday_user import HostedayUser
from hosteday.config.hosteday_config import HostedayConfig
from hosteday.exceptions import HostedayAuthException, HostedayException
from hosteday.http.hosteday_http_client import HostedayHttpClient
from hosteday.reactive.observable_state import ObservableState

_SUPPORTED_AVATAR_EXTENSIONS = frozenset({"jpg", "jpeg", "png", "webp"})


@dataclass(frozen=True)
class HostedayUserCredential:
    """Result returned after signing in or creating a new HosteDay user account."""

    user: HostedayUser
    session: HostedaySession
    is_new_user: bool = False


class HostedayAuth:
    """Authentication and session lifecycle manager for HosteDay."""

    def __init__(
        self,
        *,
        config: HostedayConfig,
        http: HostedayHttpClient,
        storage: HostedayAuthStorage,
        on_session_cleared: Callable[[], Awaitable[None]] | None = None,
        on_before_sign_out: Callable[[], Awaitable[None]] | None = None,
        on_session_activated: Callable[[HostedayUser], Awaitable[None]] | None = None,
    ) -> None:
        self.config = config
        self.http = http
        self.storage = storage
        self._on_session_cleared = on_session_cleared
        self._on_before_sign_out = on_before_sign_out
        self._on_session_activated = on_session_activated

        self._auth_state: ObservableState[HostedayUser | None] = ObservableState(None)
        self._id_token_state: ObservableState[HostedayUser | None] = ObservableState(None)
        self._user_state: ObservableState[HostedayUser | None] = ObservableState(None)

        self._current_session: HostedaySession | None = None
        self._initialized: bool = False
        self._disposed: bool = False

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    @property
    def current_user(self) -> HostedayUser | None:
        return self._current_session.user if self._current_session is not None else None

    @property
    def current_session(self) -> HostedaySession | None:
        return self._current_session

    async def initialize(self) -> None:
        """Restores any persisted session; automatically purges expired or corrupted data."""
        if self._initialized:
            return

        serialized = await self.storage.read(HostedayAuthStorageKeys.SESSION)
        if serialized and serialized.strip():
            try:
                decoded = json.loads(serialized)
                if not isinstance(decoded, Mapping):
                    raise ValueError("Stored Hosteday session is not a JSON object.")
                session = HostedaySession.from_json(decoded)
                if session.is_expired:
                    await self._remove_persisted_session()
                else:
                    self._current_session = session
                    self._auth_state.emit(session.user)
                    self._id_token_state.emit(session.user)
                    self._user_state.emit(session.user)
            except (ValueError, json.JSONDecodeError):
                await self._remove_persisted_session()

        self._initialized = True

    def auth_state_changes(self) -> AsyncIterator[HostedayUser | None]:
        """Emits current auth state immediately, then on sign-in, sign-out, or account deletion."""
        return self._auth_state.stream(replay_current=True)

    def id_token_changes(self) -> AsyncIterator[HostedayUser | None]:
        """Emits current user immediately, then on auth or token changes."""
        return self._id_token_state.stream(replay_current=True)

    def user_changes(self) -> AsyncIterator[HostedayUser | None]:
        """Emits current user immediately, then on auth, profile update, or reload."""
        return self._user_state.stream(replay_current=True)

    async def get_access_token(self) -> str | None:
        await self._ensure_initialized()
        return self._current_session.access_token if self._current_session is not None else None

    async def sign_in_with_email_and_password(
        self,
        *,
        email: str,
        password: str,
    ) -> HostedayUserCredential:
        self._validate_email_and_password(email=email, password=password)
        return await self._authenticate(
            path=self.config.sign_in_path,
            body={"email": email.strip(), "password": password},
            is_new_user=False,
        )

    async def create_user_with_email_and_password(
        self,
        *,
        email: str,
        password: str,
        additional_data: Mapping[str, Any] | None = None,
    ) -> HostedayUserCredential:
        self._validate_email_and_password(email=email, password=password)
        body: dict[str, Any] = dict(additional_data) if additional_data else {}
        body.update(
            {
                "email": email.strip(),
                "password": password,
                "password_confirmation": password,
            }
        )
        return await self._authenticate(
            path=self.config.sign_up_path,
            body=body,
            is_new_user=True,
        )

    async def send_password_reset_email(
        self,
        *,
        email: str,
        additional_data: Mapping[str, Any] | None = None,
    ) -> None:
        if not email.strip():
            raise HostedayAuthException(
                "An email address is required.",
                code="invalid-email",
            )
        body: dict[str, Any] = dict(additional_data) if additional_data else {}
        body["email"] = email.strip()
        try:
            await self.http.post(self.config.send_password_reset_email_path, body=body)
        except HostedayException as exc:
            raise HostedayAuthException.from_hosteday_exception(exc) from exc

    async def send_current_user_password_reset_email(self) -> None:
        await self._ensure_initialized()
        self._require_signed_in_user()
        try:
            await self.http.post(
                self.config.send_current_user_password_reset_email_path,
                with_auth=True,
            )
        except HostedayException as exc:
            raise HostedayAuthException.from_hosteday_exception(exc) from exc

    async def reload(self) -> HostedayUser:
        await self._ensure_initialized()
        self._require_signed_in_user()
        try:
            response = await self.http.get(self.config.current_user_path, with_auth=True)
            user_payload = self._extract_user_payload(response)
            user = HostedayUser.from_json(user_payload)
            await self._replace_current_user(user)
            return user
        except HostedayException as exc:
            raise HostedayAuthException.from_hosteday_exception(exc) from exc
        except ValueError as exc:
            raise HostedayAuthException(
                str(exc),
                code="malformed-auth-response",
                error=exc,
            ) from exc

    async def update_profile(self, *, name: str) -> HostedayUser:
        await self._ensure_initialized()
        self._require_signed_in_user()
        normalized_name = name.strip()
        if not normalized_name:
            raise HostedayAuthException(
                "The user name cannot be empty.",
                code="invalid-name",
            )
        try:
            response = await self.http.put(
                self.config.update_user_path,
                with_auth=True,
                body={"name": normalized_name},
            )
            user_payload = self._try_extract_user_payload(response)
            if user_payload is None:
                return await self.reload()
            user = HostedayUser.from_json(user_payload)
            await self._replace_current_user(user)
            return user
        except HostedayException as exc:
            raise HostedayAuthException.from_hosteday_exception(exc) from exc

    async def update_avatar(self, *, data: bytes, extension: str) -> HostedayUser:
        await self._ensure_initialized()
        self._require_signed_in_user()
        if not data:
            raise HostedayAuthException(
                "Avatar image bytes cannot be empty.",
                code="invalid-avatar-bytes",
            )
        normalized_ext = self._normalize_avatar_extension(extension)
        encoded = base64.b64encode(data).decode("ascii")
        try:
            response = await self.http.post(
                self.config.update_user_avatar_path,
                with_auth=True,
                body={"bytes": encoded, "extension": normalized_ext},
            )
            user_payload = self._try_extract_user_payload(response)
            if user_payload is not None:
                user = HostedayUser.from_json(user_payload)
                await self._replace_current_user(user)
                return user
            return await self.reload()
        except HostedayException as exc:
            raise HostedayAuthException.from_hosteday_exception(exc) from exc

    async def send_email_verification(self) -> None:
        await self._ensure_initialized()
        self._require_signed_in_user()
        try:
            await self.http.post(
                self.config.send_email_verification_notification_path,
                with_auth=True,
            )
        except HostedayException as exc:
            raise HostedayAuthException.from_hosteday_exception(exc) from exc

    async def delete_user(self) -> None:
        await self._ensure_initialized()
        self._require_signed_in_user()
        try:
            await self.http.request(
                method="DELETE",
                path=self.config.delete_user_path,
                with_auth=True,
            )
            await self._clear_local_session(emit_events=True)
        except HostedayException as exc:
            raise HostedayAuthException.from_hosteday_exception(exc) from exc

    async def sign_out(self) -> None:
        """Signs out remotely and ALWAYS clears the local session even if remote logout fails."""
        await self._ensure_initialized()

        if self._on_before_sign_out is not None:
            try:
                await self._on_before_sign_out()
            except Exception:
                pass

        remote_error: BaseException | None = None
        if self._current_session is not None:
            try:
                await self.http.post(self.config.sign_out_path, with_auth=True)
            except BaseException as exc:
                remote_error = exc

        await self._clear_local_session(emit_events=True)

        if isinstance(remote_error, HostedayException):
            raise HostedayAuthException.from_hosteday_exception(remote_error) from remote_error
        if remote_error is not None:
            raise remote_error

    async def dispose(self) -> None:
        """Releases reactive stream resources without deleting persisted storage."""
        if self._disposed:
            return
        self._disposed = True
        await self._auth_state.close()
        await self._id_token_state.close()
        await self._user_state.close()

    async def _authenticate(
        self,
        *,
        path: str,
        body: Mapping[str, Any],
        is_new_user: bool,
    ) -> HostedayUserCredential:
        await self._ensure_initialized()
        try:
            response = await self.http.post(path, body=body, with_auth=False)
            session = HostedaySession.from_auth_response(response)
            await self._activate_session(session)
            return HostedayUserCredential(
                user=session.user,
                session=session,
                is_new_user=is_new_user,
            )
        except HostedayException as exc:
            raise HostedayAuthException.from_hosteday_exception(exc) from exc
        except ValueError as exc:
            raise HostedayAuthException(
                str(exc),
                code="malformed-auth-response",
                error=exc,
            ) from exc

    async def _activate_session(self, session: HostedaySession) -> None:
        await self._persist_session(session)
        self._current_session = session
        self._auth_state.emit(session.user)
        self._id_token_state.emit(session.user)
        self._user_state.emit(session.user)

        if self._on_session_activated is not None:
            try:
                await self._on_session_activated(session.user)
            except Exception:
                pass

    async def _replace_current_user(self, user: HostedayUser) -> None:
        if self._current_session is None:
            raise HostedayAuthException(
                "No authenticated user is available.",
                code="no-current-user",
            )
        updated = self._current_session.copy_with(user=user)
        await self._persist_session(updated)
        self._current_session = updated
        self._user_state.emit(user)

    async def _clear_local_session(self, *, emit_events: bool) -> None:
        had_session = self._current_session is not None
        await self._remove_persisted_session()
        self._current_session = None

        if emit_events and had_session:
            self._auth_state.emit(None)
            self._id_token_state.emit(None)
            self._user_state.emit(None)

        if had_session and self._on_session_cleared is not None:
            try:
                await self._on_session_cleared()
            except Exception:
                pass

    async def _persist_session(self, session: HostedaySession) -> None:
        await self.storage.write(
            HostedayAuthStorageKeys.SESSION,
            json.dumps(session.to_json()),
        )
        await self.storage.write(
            HostedayAuthStorageKeys.ACCESS_TOKEN,
            session.access_token,
        )

    async def _remove_persisted_session(self) -> None:
        await self.storage.delete(HostedayAuthStorageKeys.SESSION)
        await self.storage.delete(HostedayAuthStorageKeys.ACCESS_TOKEN)

    async def _ensure_initialized(self) -> None:
        if not self._initialized:
            await self.initialize()

    def _require_signed_in_user(self) -> None:
        if self._current_session is None:
            raise HostedayAuthException(
                "This operation requires an authenticated user.",
                code="no-current-user",
            )

    @staticmethod
    def _validate_email_and_password(*, email: str, password: str) -> None:
        if not email.strip():
            raise HostedayAuthException(
                "An email address is required.",
                code="invalid-email",
            )
        if not password:
            raise HostedayAuthException(
                "A password is required.",
                code="wrong-password",
            )

    @classmethod
    def _extract_user_payload(cls, response: Mapping[str, Any]) -> dict[str, Any]:
        payload = cls._try_extract_user_payload(response)
        if payload is None:
            raise ValueError("User response does not include a user object.")
        return payload

    @classmethod
    def _try_extract_user_payload(cls, response: Mapping[str, Any]) -> dict[str, Any] | None:
        root = dict(response)
        data = root.get("data")
        data_dict = dict(data) if isinstance(data, Mapping) else None

        if isinstance(root.get("user"), Mapping):
            return dict(root["user"])
        if data_dict is not None and isinstance(data_dict.get("user"), Mapping):
            return dict(data_dict["user"])
        if data_dict is not None and cls._looks_like_user(data_dict):
            return data_dict
        if cls._looks_like_user(root):
            return root
        return None

    @staticmethod
    def _looks_like_user(value: Mapping[str, Any]) -> bool:
        return "id" in value or "user_id" in value or "uuid" in value

    @staticmethod
    def _normalize_avatar_extension(extension: str) -> str:
        normalized = extension.strip().lower()
        if normalized.startswith("."):
            normalized = normalized[1:]
        if normalized not in _SUPPORTED_AVATAR_EXTENSIONS:
            raise HostedayAuthException(
                f"Unsupported avatar extension: {extension}. "
                "Supported extensions are jpg, jpeg, png, and webp.",
                code="invalid-avatar-extension",
            )
        return normalized
