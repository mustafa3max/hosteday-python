"""Typed configuration, zero-config parsing, and platform-owned fixed routes for HosteDay."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from hosteday.config.hosteday_option_keys import HostedayOptionKeys
from hosteday.config.hosteday_url_resolver import HostedayUrlResolver
from hosteday.exceptions import HostedayException
from hosteday.features.hosteday_features import HostedayFeatures

# Platform-owned fixed routes (intentionally not overridable via config options)
_SIGN_IN_PATH = "/api/auth/login"
_SIGN_UP_PATH = "/api/auth/register"
_SEND_PASSWORD_RESET_EMAIL_PATH = "/api/auth/forgot-password"
_SEND_CURRENT_USER_PASSWORD_RESET_EMAIL_PATH = "/api/user/password-reset-email"
_CURRENT_USER_PATH = "/api/user"
_UPDATE_USER_PATH = "/api/user"
_UPDATE_USER_AVATAR_PATH = "/api/user/avatar"
_DELETE_USER_PATH = "/api/user"
_SIGN_OUT_PATH = "/api/logout"
_SEND_EMAIL_VERIFICATION_NOTIFICATION_PATH = "/api/email/verification-notification"

_PUBLIC_EVENTS_PATH = "/api/realtime/events/public"
_PRIVATE_EVENTS_PATH = "/api/realtime/events/private"
_PRESENCE_EVENTS_PATH = "/api/realtime/events/presence"
_BROADCASTING_AUTH_PATH = "/api/broadcasting/auth-manual"

_DEFAULT_REGISTER_DEVICE_TOKEN_PATH = "/api/notifications/devices/register"
_DEFAULT_UNREGISTER_DEVICE_TOKEN_PATH = "/api/notifications/devices/unregister"
_DEFAULT_SEND_NOTIFICATION_PATH = "/api/notifications/send"
_DEFAULT_REGISTERED_DEVICES_PATH = "/api/notifications/devices"


@dataclass(frozen=True)
class HostedayConfig:
    """Immutable configuration used by HosteDay clients."""

    base_url: str = ""
    project_domain: str = ""
    app_name: str | None = None
    slug: str | None = None
    environment_id: str | None = None
    realtime_channel: str | None = None
    api_token: str | None = None
    api_token_header: str = "X-Api-Token"
    pusher_key: str = ""
    realtime_host: str = ""
    realtime_scheme: str = "wss"
    realtime_port: int = 443
    notifications_enabled: bool = True
    default_notification_topic: str | None = None
    firebase_api_key: str | None = None
    firebase_app_id: str | None = None
    firebase_messaging_sender_id: str | None = None
    firebase_project_id: str | None = None
    firebase_vapid_key: str | None = None
    firebase_auth_domain: str | None = None
    firebase_storage_bucket: str | None = None
    firebase_measurement_id: str | None = None
    jobs_enabled: bool = True
    jobs_path: str = "/api/jobs"
    register_device_token_path: str = _DEFAULT_REGISTER_DEVICE_TOKEN_PATH
    unregister_device_token_path: str = _DEFAULT_UNREGISTER_DEVICE_TOKEN_PATH
    send_notification_path: str = _DEFAULT_SEND_NOTIFICATION_PATH
    registered_devices_path: str = _DEFAULT_REGISTERED_DEVICES_PATH
    features: HostedayFeatures = field(default_factory=HostedayFeatures)

    def __post_init__(self) -> None:
        raw_domain = self.project_domain.strip()
        raw_base = self.base_url.strip()

        if not raw_base and not raw_domain:
            raise ValueError(
                f'Either "{HostedayOptionKeys.PROJECT_DOMAIN}" or '
                f'"{HostedayOptionKeys.BASE_URL}" is required.'
            )

        effective_base = raw_base or HostedayUrlResolver.root(raw_domain)
        parsed = urlsplit(effective_base)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            raise ValueError("A valid HTTP or HTTPS URL is required.")

        effective_domain = raw_domain or parsed.hostname

        normalized_scheme = self.realtime_scheme.strip().lower() or "wss"
        if normalized_scheme not in {"ws", "wss"}:
            raise ValueError("Only ws or wss are supported for realtime_scheme.")

        if self.realtime_port <= 0 or self.realtime_port > 65535:
            raise ValueError("A valid TCP port between 1 and 65535 is required.")

        # Validate URL policy eagerly
        HostedayUrlResolver(project_domain=effective_domain, api_base_url=effective_base)

        object.__setattr__(self, "base_url", effective_base)
        object.__setattr__(self, "project_domain", effective_domain)
        object.__setattr__(self, "realtime_scheme", normalized_scheme)

    @classmethod
    def from_options(
        cls,
        options: Mapping[str, Any],
        *,
        firebase_config_path: str | Path | None = None,
    ) -> HostedayConfig:
        """Creates a typed ``HostedayConfig`` from a dictionary of canonical or legacy options."""
        effective_options: dict[str, Any] = dict(options)
        fb_path_arg = firebase_config_path or _string_option(
            effective_options, ("firebase_config_path", "firebaseConfigPath")
        )
        fb_overrides = _load_firebase_config_options(
            explicit_path=fb_path_arg,
            search_dir=None if fb_path_arg is not None else Path.cwd(),
        )
        for key, value in fb_overrides.items():
            if not effective_options.get(key):
                effective_options[key] = value
        options = effective_options

        raw_domain = _string_option(options, (HostedayOptionKeys.PROJECT_DOMAIN, "domain"))
        raw_base = _string_option(
            options,
            (HostedayOptionKeys.API_BASE_URL, HostedayOptionKeys.BASE_URL),
        )
        base_url = raw_base or (
            HostedayUrlResolver.root(raw_domain) if raw_domain is not None else None
        )
        if base_url is None:
            raise ValueError(
                f'Either "{HostedayOptionKeys.PROJECT_DOMAIN}" or '
                f'"{HostedayOptionKeys.BASE_URL}" is required.'
            )

        parsed_base = urlsplit(base_url)
        if parsed_base.scheme.lower() not in {"http", "https"} or not parsed_base.hostname:
            raise ValueError("A valid HTTP or HTTPS URL is required.")

        project_domain = raw_domain or parsed_base.hostname

        realtime_scheme = (
            _string_option(options, (HostedayOptionKeys.REALTIME_SCHEME,)) or "wss"
        ).lower()
        if realtime_scheme not in {"ws", "wss"}:
            raise ValueError("Only ws or wss are supported for realtime_scheme.")

        realtime_port = _int_option(options, (HostedayOptionKeys.REALTIME_PORT,))
        if realtime_port is None:
            realtime_port = 443 if realtime_scheme == "wss" else 80
        if realtime_port <= 0 or realtime_port > 65535:
            raise ValueError("A valid TCP port between 1 and 65535 is required.")

        raw_features = options.get("features")
        if isinstance(raw_features, HostedayFeatures):
            features = raw_features
        elif isinstance(raw_features, Mapping):
            features = HostedayFeatures.from_dict(raw_features)
        else:
            features = HostedayFeatures()

        notifications_enabled_opt = _bool_option(
            options, (HostedayOptionKeys.NOTIFICATIONS_ENABLED,)
        )
        jobs_enabled_opt = _bool_option(
            options,
            (HostedayOptionKeys.JOBS_ENABLED, HostedayOptionKeys.BACKGROUND_JOBS_ENABLED),
        )

        return cls(
            project_domain=project_domain,
            base_url=base_url,
            app_name=_string_option(options, ("app_name", "appName", "project_name")),
            slug=_string_option(options, ("slug",)),
            environment_id=_string_option(options, ("environment_id", "environmentId")),
            realtime_channel=_string_option(
                options,
                (HostedayOptionKeys.REALTIME_CHANNEL, "ws_channel", "wsChannel"),
            ),
            api_token=_string_option(
                options,
                (HostedayOptionKeys.PROJECT_API_KEY, HostedayOptionKeys.LEGACY_API_TOKEN),
            ),
            api_token_header=_string_option(options, (HostedayOptionKeys.API_TOKEN_HEADER,))
            or "X-Api-Token",
            pusher_key=_string_option(options, (HostedayOptionKeys.REALTIME_APP_KEY,)) or "",
            realtime_host=_string_option(options, (HostedayOptionKeys.REALTIME_HOST,)) or "",
            realtime_scheme=realtime_scheme,
            realtime_port=realtime_port,
            notifications_enabled=(
                notifications_enabled_opt if notifications_enabled_opt is not None else True
            ),
            default_notification_topic=_string_option(
                options, (HostedayOptionKeys.DEFAULT_NOTIFICATION_TOPIC,)
            ),
            firebase_api_key=_string_option(
                options, (HostedayOptionKeys.FIREBASE_API_KEY, HostedayOptionKeys.FCM_API_KEY)
            ),
            firebase_app_id=_string_option(
                options, (HostedayOptionKeys.FIREBASE_APP_ID, HostedayOptionKeys.FCM_APP_ID)
            ),
            firebase_messaging_sender_id=_string_option(
                options,
                (HostedayOptionKeys.FIREBASE_MESSAGING_SENDER_ID, HostedayOptionKeys.FCM_SENDER_ID),
            ),
            firebase_project_id=_string_option(
                options,
                (HostedayOptionKeys.FIREBASE_PROJECT_ID, HostedayOptionKeys.FCM_PROJECT_ID),
            ),
            firebase_vapid_key=_string_option(
                options,
                (
                    HostedayOptionKeys.FIREBASE_VAPID_KEY,
                    HostedayOptionKeys.FCM_VAPID_KEY,
                    HostedayOptionKeys.WEB_PUSH_VAPID_KEY,
                ),
            ),
            firebase_auth_domain=_string_option(
                options, (HostedayOptionKeys.FIREBASE_AUTH_DOMAIN,)
            ),
            firebase_storage_bucket=_string_option(
                options, (HostedayOptionKeys.FIREBASE_STORAGE_BUCKET,)
            ),
            firebase_measurement_id=_string_option(
                options, (HostedayOptionKeys.FIREBASE_MEASUREMENT_ID,)
            ),
            jobs_enabled=jobs_enabled_opt if jobs_enabled_opt is not None else True,
            jobs_path=_string_option(options, (HostedayOptionKeys.JOBS_PATH,)) or "/api/jobs",
            register_device_token_path=_string_option(
                options, (HostedayOptionKeys.REGISTER_DEVICE_TOKEN_PATH,)
            )
            or _DEFAULT_REGISTER_DEVICE_TOKEN_PATH,
            unregister_device_token_path=_string_option(
                options, (HostedayOptionKeys.UNREGISTER_DEVICE_TOKEN_PATH,)
            )
            or _DEFAULT_UNREGISTER_DEVICE_TOKEN_PATH,
            send_notification_path=_string_option(
                options, (HostedayOptionKeys.SEND_NOTIFICATION_PATH,)
            )
            or _DEFAULT_SEND_NOTIFICATION_PATH,
            registered_devices_path=_string_option(
                options, (HostedayOptionKeys.REGISTERED_DEVICES_PATH,)
            )
            or _DEFAULT_REGISTERED_DEVICES_PATH,
            features=features,
        )

    @classmethod
    def from_file(
        cls,
        path: str | Path = "hosteday_config.json",
        *,
        overrides: Mapping[str, Any] | None = None,
        firebase_config_path: str | Path | None = None,
    ) -> HostedayConfig:
        """Loads ``HostedayConfig`` from a JSON configuration file.

        Automatically discovers and merges a sibling ``firebase-config.json`` (in the same
        directory as ``path`` or in a ``web/`` subdirectory) unless ``firebase_config_path``
        points to a specific file.
        """
        file_path = Path(path)
        try:
            raw_text = file_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise HostedayException(
                f'Missing configuration file "{file_path}". '
                "Please download hosteday_config.json from your HosteDay dashboard "
                "or run `hosteday-setup`.",
                error=exc,
            ) from exc

        try:
            decoded = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise HostedayException(
                f'Invalid JSON in "{file_path}". '
                "Please download a valid hosteday_config.json from your HosteDay dashboard.",
                error=exc,
            ) from exc

        if not isinstance(decoded, Mapping):
            raise HostedayException(
                f'Invalid configuration format in "{file_path}": expected a JSON object.'
            )

        fb_options = _load_firebase_config_options(
            explicit_path=firebase_config_path,
            search_dir=file_path.parent,
        )
        merged: dict[str, Any] = {
            HostedayOptionKeys.JOBS_PATH: "/api/jobs",
            **fb_options,
            **decoded,
        }
        if overrides:
            merged.update(overrides)

        try:
            return cls.from_options(merged)
        except ValueError as exc:
            raise HostedayException(
                f'Invalid or incomplete configuration in "{file_path}": {exc}',
                error=exc,
            ) from exc

    @classmethod
    def from_env(
        cls,
        *,
        prefix: str = "HOSTEDAY_",
        environ: Mapping[str, str] | None = None,
    ) -> HostedayConfig:
        """Loads ``HostedayConfig`` from environment variables (e.g. ``HOSTEDAY_PROJECT_DOMAIN``)."""
        env = environ if environ is not None else os.environ
        options: dict[str, Any] = {}
        key_names = (
            HostedayOptionKeys.PROJECT_DOMAIN,
            HostedayOptionKeys.API_BASE_URL,
            HostedayOptionKeys.BASE_URL,
            HostedayOptionKeys.PROJECT_API_KEY,
            HostedayOptionKeys.API_TOKEN_HEADER,
            HostedayOptionKeys.REALTIME_APP_KEY,
            HostedayOptionKeys.REALTIME_HOST,
            HostedayOptionKeys.REALTIME_SCHEME,
            HostedayOptionKeys.REALTIME_PORT,
            HostedayOptionKeys.REALTIME_CHANNEL,
            HostedayOptionKeys.NOTIFICATIONS_ENABLED,
            HostedayOptionKeys.DEFAULT_NOTIFICATION_TOPIC,
            HostedayOptionKeys.REGISTER_DEVICE_TOKEN_PATH,
            HostedayOptionKeys.UNREGISTER_DEVICE_TOKEN_PATH,
            HostedayOptionKeys.SEND_NOTIFICATION_PATH,
            HostedayOptionKeys.REGISTERED_DEVICES_PATH,
            HostedayOptionKeys.JOBS_ENABLED,
            HostedayOptionKeys.JOBS_PATH,
            "app_name",
            "slug",
            "environment_id",
        )
        for key in key_names:
            env_key = f"{prefix}{key.upper()}"
            if env_key in env:
                options[key] = env[env_key]

        features_raw = env.get(f"{prefix}FEATURES")
        if features_raw:
            try:
                parsed_features = json.loads(features_raw)
                if isinstance(parsed_features, Mapping):
                    options["features"] = parsed_features
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON in {prefix}FEATURES.") from exc

        return cls.from_options(options)

    # ------------------------------------------------------------------
    # Platform-Owned Fixed Routes (read-only properties)
    # ------------------------------------------------------------------

    @property
    def sign_in_path(self) -> str:
        return _SIGN_IN_PATH

    @property
    def sign_up_path(self) -> str:
        return _SIGN_UP_PATH

    @property
    def send_password_reset_email_path(self) -> str:
        return _SEND_PASSWORD_RESET_EMAIL_PATH

    @property
    def send_current_user_password_reset_email_path(self) -> str:
        return _SEND_CURRENT_USER_PASSWORD_RESET_EMAIL_PATH

    @property
    def current_user_path(self) -> str:
        return _CURRENT_USER_PATH

    @property
    def update_user_path(self) -> str:
        return _UPDATE_USER_PATH

    @property
    def update_user_avatar_path(self) -> str:
        return _UPDATE_USER_AVATAR_PATH

    @property
    def delete_user_path(self) -> str:
        return _DELETE_USER_PATH

    @property
    def sign_out_path(self) -> str:
        return _SIGN_OUT_PATH

    @property
    def send_email_verification_notification_path(self) -> str:
        return _SEND_EMAIL_VERIFICATION_NOTIFICATION_PATH

    @property
    def public_events_path(self) -> str:
        return _PUBLIC_EVENTS_PATH

    @property
    def private_events_path(self) -> str:
        return _PRIVATE_EVENTS_PATH

    @property
    def presence_events_path(self) -> str:
        return _PRESENCE_EVENTS_PATH

    @property
    def broadcasting_auth_path(self) -> str:
        return _BROADCASTING_AUTH_PATH

    # ------------------------------------------------------------------
    # Derived URL & Header Properties
    # ------------------------------------------------------------------

    @property
    def urls(self) -> HostedayUrlResolver:
        return HostedayUrlResolver(
            project_domain=self.project_domain,
            api_base_url=self.base_url,
        )

    @property
    def host(self) -> str:
        return self.urls.host

    @property
    def api_base_url(self) -> str:
        return self.urls.api_base_url

    @property
    def default_headers(self) -> dict[str, str]:
        token = self.api_token.strip() if self.api_token else ""
        if not token:
            return {}
        return {self.api_token_header: token}

    @property
    def has_realtime(self) -> bool:
        return bool(self.pusher_key.strip() and self.realtime_host.strip())

    @property
    def has_firebase_config(self) -> bool:
        return bool(
            (self.firebase_api_key or "").strip()
            and (self.firebase_app_id or "").strip()
            and (self.firebase_project_id or "").strip()
        )

    @property
    def realtime_url(self) -> str:
        resolved_host = HostedayUrlResolver.normalize_realtime_host(self.realtime_host)
        resolved_port = HostedayUrlResolver.resolve_realtime_port(
            scheme=self.realtime_scheme,
            host=resolved_host,
            port=self.realtime_port,
        )
        return f"{self.realtime_scheme}://{resolved_host}:{resolved_port}/app/{self.pusher_key.strip()}"

    def uri(self, path: str) -> str:
        """Resolves a REST API path against the configured API base URL."""
        return self.urls.api(path)


_FIREBASE_JSON_FIELD_MAP: dict[str, str] = {
    "apiKey": HostedayOptionKeys.FIREBASE_API_KEY,
    "appId": HostedayOptionKeys.FIREBASE_APP_ID,
    "messagingSenderId": HostedayOptionKeys.FIREBASE_MESSAGING_SENDER_ID,
    "projectId": HostedayOptionKeys.FIREBASE_PROJECT_ID,
    "authDomain": HostedayOptionKeys.FIREBASE_AUTH_DOMAIN,
    "storageBucket": HostedayOptionKeys.FIREBASE_STORAGE_BUCKET,
    "measurementId": HostedayOptionKeys.FIREBASE_MEASUREMENT_ID,
    "vapidKey": HostedayOptionKeys.FIREBASE_VAPID_KEY,
}


def _load_firebase_config_options(
    *,
    explicit_path: str | Path | None,
    search_dir: Path | None,
) -> dict[str, str]:
    """Reads an optional Web ``firebase-config.json`` and maps its fields to ``HostedayOptionKeys``."""
    target: Path | None = None
    if explicit_path is not None:
        candidate = Path(explicit_path)
        if not candidate.is_file():
            raise HostedayException(
                f'Missing Firebase configuration file "{candidate}".'
            )
        target = candidate
    elif search_dir is not None:
        for candidate in (
            search_dir / "firebase-config.json",
            search_dir / "web" / "firebase-config.json",
        ):
            if candidate.is_file():
                target = candidate
                break

    if target is None:
        return {}

    try:
        decoded = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        if explicit_path is not None:
            raise HostedayException(
                f'Invalid Firebase configuration file "{target}": {exc}',
                error=exc,
            ) from exc
        return {}

    if not isinstance(decoded, Mapping):
        if explicit_path is not None:
            raise HostedayException(
                f'Invalid Firebase configuration format in "{target}": expected a JSON object.'
            )
        return {}

    mapped: dict[str, str] = {}
    for json_key, option_key in _FIREBASE_JSON_FIELD_MAP.items():
        value = decoded.get(json_key)
        if value is not None:
            text = str(value).strip()
            if text:
                mapped[option_key] = text
    return mapped


def _string_option(options: Mapping[str, Any], keys: Sequence[str]) -> str | None:
    for key in keys:
        value = options.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return None


def _int_option(options: Mapping[str, Any], keys: Sequence[str]) -> int | None:
    for key in keys:
        value = options.get(key)
        if value is None or isinstance(value, bool):
            continue
        if isinstance(value, int):
            return value
        try:
            return int(str(value).strip())
        except ValueError:
            continue
    return None


def _bool_option(options: Mapping[str, Any], keys: Sequence[str]) -> bool | None:
    for key in keys:
        value = options.get(key)
        if value is None:
            continue
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in {"true", "1"}:
            return True
        if text in {"false", "0"}:
            return False
    return None
