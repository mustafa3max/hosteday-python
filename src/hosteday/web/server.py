"""Embedded ``HostedayWebApp`` hiding FastAPI/Uvicorn behind a clean HosteDay BFF & SPA interface."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, TypeVar

import httpx
import uvicorn
from fastapi import FastAPI, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from hosteday.auth.hosteday_auth_storage import (
    HostedayAuthStorage,
    JsonFileHostedayAuthStorage,
)
from hosteday.auth.hosteday_user import HostedayUser
from hosteday.config.hosteday_config import HostedayConfig
from hosteday.exceptions import HostedayAuthException, HostedayException
from hosteday.realtime.hosteday_channel_auth import HostedayChannelAuthorizationDelegate
from hosteday.realtime.hosteday_channel_type import infer_channel_type

_HandlerT = TypeVar("_HandlerT", bound=Callable[..., Any])


class HostedayWebError(Exception):
    """High-level HTTP error raised by custom ``HostedayWebApp`` route handlers."""

    def __init__(
        self,
        status_code: int = 400,
        message: str = "Bad Request",
        *,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.details = details


def _serialize_user(user: HostedayUser | None) -> dict[str, Any] | None:
    if user is None:
        return None
    return {
        "id": user.id,
        "name": user.display_name or user.email or "HosteDay",
        "email": user.email or "",
        "is_email_verified": bool(user.is_email_verified),
        "avatar_url": _resolve_avatar_url(user),
    }


def _resolve_avatar_url(user: HostedayUser) -> str | None:
    from hosteday.hosteday import Hosteday

    candidates: list[str] = []
    if user.photo_url:
        candidates.append(str(user.photo_url).strip())
    raw = getattr(user, "raw_data", None)
    if isinstance(raw, Mapping):
        for field in ("avatar_url", "photo_url", "avatar", "photo", "profile_photo_url"):
            val = raw.get(field)
            if isinstance(val, str) and val.strip():
                candidates.append(val.strip())
    for candidate in candidates:
        if candidate.startswith(("http://", "https://")):
            return candidate
        if Hosteday.is_initialized:
            try:
                return Hosteday.client.storage_url(candidate)
            except Exception:
                return candidate
        return candidate
    return None


def _build_public_browser_config(config: HostedayConfig) -> dict[str, Any]:
    """Builds browser-safe public configuration (never exposes ``project_api_key``)."""
    firebase: dict[str, str] = {}
    if config.firebase_api_key:
        firebase["apiKey"] = config.firebase_api_key
    if config.firebase_auth_domain:
        firebase["authDomain"] = config.firebase_auth_domain
    if config.firebase_project_id:
        firebase["projectId"] = config.firebase_project_id
    if config.firebase_storage_bucket:
        firebase["storageBucket"] = config.firebase_storage_bucket
    if config.firebase_messaging_sender_id:
        firebase["messagingSenderId"] = config.firebase_messaging_sender_id
    if config.firebase_app_id:
        firebase["appId"] = config.firebase_app_id
    if config.firebase_measurement_id:
        firebase["measurementId"] = config.firebase_measurement_id

    return {
        "appName": config.app_name or "HosteDay App",
        "realtime": {
            "enabled": bool(config.has_realtime and config.features.is_realtime_enabled),
            "wsUrl": config.realtime_url if config.has_realtime else "",
            "key": config.pusher_key,
            "host": config.urls.normalize_realtime_host(config.realtime_host)
            if config.realtime_host
            else "",
            "port": config.urls.resolve_realtime_port(
                scheme=config.realtime_scheme,
                host=config.realtime_host,
                port=config.realtime_port,
            )
            if config.realtime_host
            else 443,
            "scheme": config.realtime_scheme,
        },
        "firebase": firebase,
        "vapidKey": config.firebase_vapid_key or "",
        "hasFirebaseConfig": config.has_firebase_config,
    }


async def _read_json_body(request: Request) -> dict[str, Any]:
    try:
        parsed = await request.json()
    except Exception as exc:
        raise HostedayWebError(400, "Invalid JSON request body.") from exc
    if not isinstance(parsed, Mapping):
        raise HostedayWebError(400, "Request body must be a JSON object.")
    return dict(parsed)


class HostedayWebApp:
    """High-level embedded web server & BFF powered by ``hosteday_python``."""

    def __init__(
        self,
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
    ) -> None:
        self._title = title
        self._config = config
        self._options = options
        self._config_path = Path(config_path) if config_path is not None else None
        self._firebase_config_path = (
            Path(firebase_config_path) if firebase_config_path is not None else None
        )
        self._auth_storage = auth_storage or (
            JsonFileHostedayAuthStorage(Path(session_path)) if session_path is not None else None
        )
        self._static_dir = Path(static_dir) if static_dir is not None else None
        self._connect_realtime = connect_realtime
        self._enable_active_probe = enable_active_probe
        self._http_client = http_client
        self._auto_initialize = auto_initialize
        self._owned_sdk_lifecycle = False

        self._app = FastAPI(title=title, lifespan=self._lifespan)
        self._register_error_handlers()
        self._register_builtin_routes()
        self._mount_static_assets()

    @property
    def asgi_app(self) -> Any:
        """Exposes the underlying ASGI callable for testing or custom ASGI runners."""
        return self._app

    @property
    def app(self) -> Any:
        """Alias for :attr:`asgi_app`."""
        return self._app

    @asynccontextmanager
    async def _lifespan(self, _app: FastAPI) -> AsyncIterator[None]:
        from hosteday.hosteday import Hosteday

        if self._auto_initialize and not Hosteday.is_initialized:
            await Hosteday.initialize_app(
                config=self._config,
                options=self._options,
                config_path=self._config_path,
                firebase_config_path=self._firebase_config_path,
                auth_storage=self._auth_storage,
                connect_realtime=self._connect_realtime,
                enable_active_probe=self._enable_active_probe,
                http_client=self._http_client,
            )
            self._owned_sdk_lifecycle = True
        try:
            yield
        finally:
            if self._owned_sdk_lifecycle and Hosteday.is_initialized:
                self._owned_sdk_lifecycle = False
                await Hosteday.dispose()

    def _register_error_handlers(self) -> None:
        @self._app.exception_handler(HostedayWebError)
        async def _handle_web_error(_request: Request, exc: HostedayWebError) -> JSONResponse:
            payload: dict[str, Any] = {"detail": exc.message}
            if exc.details is not None:
                payload["details"] = exc.details
            return JSONResponse(status_code=exc.status_code, content=payload)

        @self._app.exception_handler(HostedayException)
        async def _handle_sdk_error(_request: Request, exc: HostedayException) -> JSONResponse:
            status = (
                exc.status_code
                if isinstance(exc.status_code, int) and 400 <= exc.status_code < 600
                else 400
            )
            return JSONResponse(status_code=status, content={"detail": exc.display_message})

    def _register_builtin_routes(self) -> None:
        from hosteday.hosteday import Hosteday

        async def _public_config() -> dict[str, Any]:
            if not Hosteday.is_initialized:
                raise HostedayWebError(503, "Service is initializing.")
            return {
                "config": _build_public_browser_config(Hosteday.config),
                "online": Hosteday.is_online,
                "user": _serialize_user(Hosteday.auth.current_user),
            }

        self._app.add_api_route("/bff/config/public", _public_config, methods=["GET"])
        self._app.add_api_route("/bff/public-config", _public_config, methods=["GET"])

        @self._app.get("/bff/connectivity")
        async def _connectivity() -> dict[str, Any]:
            if not Hosteday.is_initialized:
                return {"online": False}
            return {"online": await Hosteday.connectivity.check_now()}

        @self._app.get("/bff/auth/me")
        async def _auth_me() -> dict[str, Any]:
            if not Hosteday.is_initialized:
                return {"user": None}
            return {"user": _serialize_user(Hosteday.auth.current_user)}

        @self._app.post("/bff/auth/login")
        async def _auth_login(request: Request) -> dict[str, Any]:
            body = await _read_json_body(request)
            email = str(body.get("email") or "").strip()
            password = str(body.get("password") or "")
            if not email or not password:
                raise HostedayWebError(422, "Email and password are required.")
            cred = await Hosteday.auth.sign_in_with_email_and_password(
                email=email,
                password=password,
            )
            return {"user": _serialize_user(cred.user)}

        @self._app.post("/bff/auth/register")
        async def _auth_register(request: Request) -> dict[str, Any]:
            body = await _read_json_body(request)
            email = str(body.get("email") or "").strip()
            password = str(body.get("password") or "")
            name = str(body.get("name") or "").strip()
            if not email or not password:
                raise HostedayWebError(422, "Email and password are required.")
            extra = {"name": name} if name else None
            cred = await Hosteday.auth.create_user_with_email_and_password(
                email=email,
                password=password,
                additional_data=extra,
            )
            return {"user": _serialize_user(cred.user)}

        @self._app.post("/bff/auth/logout")
        async def _auth_logout() -> dict[str, Any]:
            try:
                await Hosteday.auth.sign_out()
            except (HostedayAuthException, HostedayException):
                pass
            return {"ok": True}

        @self._app.post("/bff/auth/reload")
        async def _auth_reload() -> dict[str, Any]:
            await Hosteday.auth.reload()
            return {"user": _serialize_user(Hosteday.auth.current_user)}

        async def _update_profile(request: Request) -> dict[str, Any]:
            body = await _read_json_body(request)
            name = str(body.get("name") or "").strip()
            if not name:
                raise HostedayWebError(422, "Display name is required.")
            user = await Hosteday.auth.update_profile(name=name)
            return {"user": _serialize_user(user)}

        self._app.add_api_route("/bff/auth/profile", _update_profile, methods=["PATCH", "PUT"])

        @self._app.post("/bff/auth/avatar")
        async def _auth_avatar(request: Request) -> dict[str, Any]:
            form = await request.form()
            upload = form.get("file")
            if not isinstance(upload, UploadFile):
                raise HostedayWebError(422, "Avatar image file is required.")
            raw_bytes = await upload.read()
            filename = upload.filename or "avatar.png"
            ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "png"
            await Hosteday.auth.update_avatar(data=raw_bytes, extension=ext)
            await Hosteday.auth.reload()
            return {"user": _serialize_user(Hosteday.auth.current_user)}

        @self._app.post("/bff/auth/verify-email")
        async def _auth_verify_email() -> dict[str, Any]:
            await Hosteday.auth.send_email_verification()
            return {"ok": True}

        @self._app.post("/bff/auth/forgot-password")
        async def _auth_forgot_password(request: Request) -> dict[str, Any]:
            body = await _read_json_body(request)
            email = str(body.get("email") or "").strip()
            if not email:
                raise HostedayWebError(422, "Email is required.")
            await Hosteday.auth.send_password_reset_email(email=email)
            return {"ok": True}

        async def _auth_password_reset() -> dict[str, Any]:
            await Hosteday.auth.send_current_user_password_reset_email()
            return {"ok": True}

        self._app.add_api_route("/bff/auth/password-reset", _auth_password_reset, methods=["POST"])
        self._app.add_api_route("/bff/auth/change-password", _auth_password_reset, methods=["POST"])

        async def _auth_delete() -> dict[str, Any]:
            await Hosteday.auth.delete_user()
            return {"ok": True}

        self._app.add_api_route("/bff/auth/delete", _auth_delete, methods=["DELETE"])
        self._app.add_api_route("/bff/auth/account", _auth_delete, methods=["DELETE"])

        @self._app.post("/bff/realtime/auth")
        async def _realtime_auth(request: Request) -> dict[str, Any]:
            if not Hosteday.is_initialized:
                raise HostedayWebError(503, "Service unavailable.")
            body = await _read_json_body(request)
            socket_id = str(body.get("socket_id") or "").strip()
            channel_name = str(body.get("channel_name") or "").strip()
            if not socket_id or not channel_name:
                raise HostedayWebError(422, "socket_id and channel_name are required.")
            delegate = HostedayChannelAuthorizationDelegate(
                authorization_endpoint=Hosteday.config.uri(Hosteday.config.broadcasting_auth_path),
                headers_builder=Hosteday.realtime.build_authorization_headers,
                http_client=self._http_client,
            )
            auth_res = await delegate.authorize(
                socket_id=socket_id,
                channel_name=channel_name,
                channel_type=infer_channel_type(channel_name),
            )
            response: dict[str, Any] = {"auth": auth_res.auth}
            if auth_res.channel_data is not None:
                response["channel_data"] = auth_res.channel_data
            return response

        @self._app.post("/bff/notifications/register-device")
        async def _register_device(request: Request) -> dict[str, Any]:
            body = await _read_json_body(request)
            token = str(body.get("token") or "").strip()
            if not token:
                raise HostedayWebError(422, "Device token is required.")
            access_token = await Hosteday.auth.get_access_token()
            await Hosteday.notifications.sync_device_token(
                token=token,
                access_token=access_token,
                device_type=str(body.get("device_type") or "web"),
                device_id=str(body["device_id"]) if body.get("device_id") else None,
                device_name=str(body.get("device_name") or "Web Browser"),
            )
            return {"ok": True}

        @self._app.post("/bff/notifications/unregister-device")
        async def _unregister_device(request: Request) -> dict[str, Any]:
            body = await _read_json_body(request)
            token = str(body.get("token") or "").strip()
            if not token:
                raise HostedayWebError(422, "Device token is required.")
            await Hosteday.notifications.unregister_device_token(
                token=token,
                device_id=str(body["device_id"]) if body.get("device_id") else None,
                action="unlink",
            )
            return {"ok": True}

    def _mount_static_assets(self) -> None:
        if self._static_dir is None or not self._static_dir.is_dir():
            return

        static_root = self._static_dir
        sw_path = static_root / "firebase-messaging-sw.js"
        index_path = static_root / "index.html"

        if sw_path.is_file():

            @self._app.get("/firebase-messaging-sw.js", include_in_schema=False)
            async def _service_worker() -> FileResponse:
                return FileResponse(
                    sw_path,
                    media_type="application/javascript",
                    headers={"Service-Worker-Allowed": "/"},
                )

        if index_path.is_file():

            @self._app.get("/", include_in_schema=False)
            async def _spa_index() -> FileResponse:
                return FileResponse(index_path)

        self._app.mount("/static", StaticFiles(directory=str(static_root)), name="static")

    # ------------------------------------------------------------------
    # Clean Route Registration Helpers (Zero FastAPI Imports for Users)
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_route_path(path: str) -> str:
        """Normalizes clean relative paths (e.g. ``'notes'`` -> ``'/bff/notes'``) while preserving explicit leading ``/``."""
        cleaned = path.strip()
        if not cleaned:
            return "/bff"
        if cleaned.startswith("/"):
            return cleaned
        return f"/bff/{cleaned}"

    def group(self, prefix: str) -> _RouteGroup:
        """Creates a prefixed route group (e.g. ``bff = web.group('/bff')``)."""
        return _RouteGroup(self, prefix=prefix)

    def get(self, path: str) -> Callable[[_HandlerT], _HandlerT]:
        """Registers a custom HTTP GET endpoint on this HosteDay web app."""
        normalized = self._normalize_route_path(path)

        def _decorator(fn: _HandlerT) -> _HandlerT:
            self._app.add_api_route(normalized, fn, methods=["GET"])
            return fn

        return _decorator

    def post(self, path: str) -> Callable[[_HandlerT], _HandlerT]:
        """Registers a custom HTTP POST endpoint on this HosteDay web app."""
        normalized = self._normalize_route_path(path)

        def _decorator(fn: _HandlerT) -> _HandlerT:
            self._app.add_api_route(normalized, fn, methods=["POST"])
            return fn

        return _decorator

    def put(self, path: str) -> Callable[[_HandlerT], _HandlerT]:
        """Registers a custom HTTP PUT endpoint on this HosteDay web app."""
        normalized = self._normalize_route_path(path)

        def _decorator(fn: _HandlerT) -> _HandlerT:
            self._app.add_api_route(normalized, fn, methods=["PUT"])
            return fn

        return _decorator

    def patch(self, path: str) -> Callable[[_HandlerT], _HandlerT]:
        """Registers a custom HTTP PATCH endpoint on this HosteDay web app."""
        normalized = self._normalize_route_path(path)

        def _decorator(fn: _HandlerT) -> _HandlerT:
            self._app.add_api_route(normalized, fn, methods=["PATCH"])
            return fn

        return _decorator

    def delete(self, path: str) -> Callable[[_HandlerT], _HandlerT]:
        """Registers a custom HTTP DELETE endpoint on this HosteDay web app."""
        normalized = self._normalize_route_path(path)

        def _decorator(fn: _HandlerT) -> _HandlerT:
            self._app.add_api_route(normalized, fn, methods=["DELETE"])
            return fn

        return _decorator

    def crud(
        self,
        resource: str,
        *,
        require_auth_write: bool = True,
        owner_field: str | None = None,
    ) -> None:
        """Registers standard ``GET``, ``POST``, ``PUT``, and ``DELETE`` BFF routes for ``resource`` in one call."""
        from hosteday.hosteday import Hosteday

        clean = resource.strip().strip("/")
        if not clean:
            raise ValueError("resource name cannot be empty.")

        base_path = self._normalize_route_path(clean)
        item_path = f"{base_path}/{{item_id}}"

        async def _list_items(
            page: int = 1,
            per_page: int = 15,
            search: str | None = None,
        ) -> dict[str, Any]:
            with_auth = Hosteday.auth.current_user is not None
            clean_search = search.strip() if search and search.strip() else None
            safe_page = max(1, page)
            safe_per_page = max(1, min(100, per_page))
            try:
                result = await Hosteday.client.index(
                    clean,
                    page=safe_page,
                    per_page=safe_per_page,
                    search=clean_search,
                    with_auth=with_auth,
                )
            except HostedayException:
                result = await Hosteday.client.index(
                    clean,
                    page=safe_page,
                    per_page=safe_per_page,
                    search=clean_search,
                    with_auth=not with_auth,
                )
            return {
                "items": list(result.items),
                "current_page": max(1, result.current_page),
                "last_page": max(1, result.last_page or 1),
                "total": result.total,
            }

        async def _create_item(request: Request) -> dict[str, Any]:
            user = Hosteday.auth.current_user
            if require_auth_write and user is None:
                raise HostedayWebError(401, "Authentication required.")
            body = await _read_json_body(request)
            if owner_field and user is not None and owner_field not in body:
                body[owner_field] = user.id
            created = await Hosteday.client.create(
                clean,
                body=body,
                with_auth=require_auth_write or user is not None,
            )
            return {"ok": True, "item": created}

        async def _update_item(item_id: str, request: Request) -> dict[str, Any]:
            user = Hosteday.auth.current_user
            if require_auth_write and user is None:
                raise HostedayWebError(401, "Authentication required.")
            body = await _read_json_body(request)
            if owner_field and user is not None and owner_field not in body:
                body[owner_field] = user.id
            updated = await Hosteday.client.update(
                clean,
                id=item_id,
                body=body,
                with_auth=require_auth_write or user is not None,
            )
            return {"ok": True, "item": updated}

        async def _delete_item(item_id: str) -> dict[str, Any]:
            user = Hosteday.auth.current_user
            if require_auth_write and user is None:
                raise HostedayWebError(401, "Authentication required.")
            deleted = await Hosteday.client.delete(
                clean,
                id=item_id,
                with_auth=require_auth_write or user is not None,
            )
            return {"ok": True, **deleted}

        self._app.add_api_route(base_path, _list_items, methods=["GET"])
        self._app.add_api_route(base_path, _create_item, methods=["POST"])
        self._app.add_api_route(item_path, _update_item, methods=["PUT", "PATCH"])
        self._app.add_api_route(item_path, _delete_item, methods=["DELETE"])

    def serve(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 8000,
        log_level: str = "info",
    ) -> None:
        """Starts the embedded web server."""
        uvicorn.run(self._app, host=host, port=port, log_level=log_level)

    def run(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 8000,
        log_level: str = "info",
    ) -> None:
        """Alias for :meth:`serve`."""
        self.serve(host=host, port=port, log_level=log_level)


class _RouteGroup:
    """Prefixed route registration helper returned by ``HostedayWebApp.group(prefix)``."""

    def __init__(self, web: HostedayWebApp, *, prefix: str) -> None:
        self._web = web
        cleaned = prefix.strip().rstrip("/")
        self._prefix = cleaned if cleaned.startswith("/") or not cleaned else f"/{cleaned}"

    def _join(self, path: str) -> str:
        sub = path.strip()
        if not sub:
            return self._prefix or "/"
        if not sub.startswith("/"):
            sub = f"/{sub}"
        if self._prefix and (sub == self._prefix or sub.startswith(f"{self._prefix}/")):
            return sub
        return f"{self._prefix}{sub}"

    def get(self, path: str) -> Callable[[_HandlerT], _HandlerT]:
        return self._web.get(self._join(path))

    def post(self, path: str) -> Callable[[_HandlerT], _HandlerT]:
        return self._web.post(self._join(path))

    def put(self, path: str) -> Callable[[_HandlerT], _HandlerT]:
        return self._web.put(self._join(path))

    def patch(self, path: str) -> Callable[[_HandlerT], _HandlerT]:
        return self._web.patch(self._join(path))

    def delete(self, path: str) -> Callable[[_HandlerT], _HandlerT]:
        return self._web.delete(self._join(path))
