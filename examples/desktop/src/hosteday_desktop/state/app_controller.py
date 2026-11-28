"""Central controller connecting HosteDay SDK (Auth, Notifications, Realtime, Connectivity) to PySide6."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from hosteday import (
    ChannelSubscription,
    Hosteday,
    HostedayAuthException,
    HostedayException,
    HostedayRealtimeEvent,
    HostedayUser,
    JsonFileHostedayAuthStorage,
)
from hosteday_desktop.i18n import tr
from hosteday_desktop.theme.palette import ThemeMode


class AppController(QObject):
    """Reactive bridge between HosteDay SDK and PySide6 views with persisted preferences."""

    user_changed = Signal(object)  # HostedayUser | None
    connectivity_changed = Signal(bool)
    realtime_state_changed = Signal(bool, str)  # (connected, socket_id)
    theme_changed = Signal(object)  # ThemeMode
    language_changed = Signal(str)  # "ar" | "en"
    busy_changed = Signal(bool)
    toast_requested = Signal(str, str)  # (level: success|error|info, message)
    desktop_notification_requested = Signal(str, str)  # (title, body) for OS system tray
    notification_recorded = Signal(dict)  # in-app notification history item
    notifications_cleared = Signal()
    notification_channels_changed = Signal()  # emitted when realtime notif channels change
    sdk_ready = Signal(str)  # host domain

    def __init__(
        self,
        *,
        config_path: Path,
        session_path: Path,
        firebase_config_path: Path | None = None,
        prefs_path: Path | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._config_path = config_path
        self._firebase_config_path = firebase_config_path
        self._session_path = session_path
        self._prefs_path = prefs_path or (config_path.parent / ".hosteday_prefs.json")

        self._prefs: dict[str, Any] = self._load_prefs()
        self._theme: ThemeMode = (
            ThemeMode.LIGHT if self._prefs.get("theme") == "light" else ThemeMode.DARK
        )
        self._language: str = "en" if self._prefs.get("language") == "en" else "ar"
        self._notifications_enabled: bool = bool(self._prefs.get("notifications_enabled", True))
        self._auto_realtime: bool = bool(self._prefs.get("auto_realtime", True))

        self._is_busy: bool = False
        self._notifications_history: list[dict[str, Any]] = []
        self._stream_tasks: list[asyncio.Task[None]] = []
        self._notif_subscriptions: dict[str, list[ChannelSubscription]] = {}
        self._notif_channel_status: dict[str, str] = {}
        self._bound_user_channel_id: str | None = None
        self._seen_notif_keys: set[str] = set()
        self._last_realtime_error: str | None = None

    # ------------------------------------------------------------------
    # Properties & Persisted Preferences
    # ------------------------------------------------------------------

    @property
    def theme(self) -> ThemeMode:
        return self._theme

    @property
    def language(self) -> str:
        return self._language

    @property
    def is_rtl(self) -> bool:
        return self._language == "ar"

    def t(self, key: str, **kwargs: Any) -> str:
        """Translates ``key`` in the active UI language."""
        return tr(self._language, key, **kwargs)

    @staticmethod
    def resolve_user_avatar_url(user: HostedayUser | None) -> str | None:
        """Extracts and resolves the best available avatar URL for ``user``."""
        if user is None:
            return None
        candidates: list[str] = []
        if user.photo_url:
            candidates.append(str(user.photo_url).strip())
        raw = getattr(user, "raw_data", None)
        if isinstance(raw, dict):
            for field in ("avatar_url", "photo_url", "avatar", "photo", "profile_photo_url"):
                val = raw.get(field)
                if isinstance(val, str) and val.strip():
                    candidates.append(val.strip())
        for candidate in candidates:
            if not candidate:
                continue
            if candidate.startswith(("http://", "https://")):
                return candidate
            if Hosteday.is_initialized:
                try:
                    return Hosteday.client.storage_url(candidate)
                except Exception:
                    return candidate
            return candidate
        return None

    def clear_notifications(self) -> None:
        self._notifications_history.clear()
        self._seen_notif_keys.clear()
        self.notifications_cleared.emit()
        self.toast_requested.emit("info", self.t("notif_cleared_toast"))

    @property
    def notifications_enabled(self) -> bool:
        return self._notifications_enabled

    @property
    def auto_realtime(self) -> bool:
        return self._auto_realtime

    @property
    def active_notification_channels(self) -> list[str]:
        return [
            name
            for name, status in self._notif_channel_status.items()
            if "مشترك" in status or "متصل" in status
        ]

    @property
    def notification_channel_statuses(self) -> dict[str, str]:
        return dict(self._notif_channel_status)

    @property
    def last_realtime_error(self) -> str | None:
        return self._last_realtime_error

    @property
    def notifications_history(self) -> list[dict[str, Any]]:
        return list(self._notifications_history)

    @property
    def current_user(self) -> HostedayUser | None:
        if not Hosteday.is_initialized:
            return None
        return Hosteday.auth.current_user

    @property
    def is_online(self) -> bool:
        if not Hosteday.is_initialized:
            return False
        return Hosteday.is_online

    @property
    def has_firebase_config(self) -> bool:
        if not Hosteday.is_initialized:
            return False
        return Hosteday.config.has_firebase_config

    @property
    def firebase_project_id(self) -> str | None:
        if not Hosteday.is_initialized:
            return None
        return Hosteday.config.firebase_project_id

    def _load_prefs(self) -> dict[str, Any]:
        if not self._prefs_path.exists():
            return {}
        try:
            raw = json.loads(self._prefs_path.read_text(encoding="utf-8"))
            return dict(raw) if isinstance(raw, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_prefs(self) -> None:
        try:
            self._prefs_path.parent.mkdir(parents=True, exist_ok=True)
            self._prefs_path.write_text(
                json.dumps(self._prefs, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass

    def set_theme(self, mode: ThemeMode) -> None:
        if self._theme is mode:
            return
        self._theme = mode
        self._prefs["theme"] = mode.value
        self._save_prefs()
        self.theme_changed.emit(self._theme)

    def toggle_theme(self) -> None:
        self.set_theme(ThemeMode.LIGHT if self._theme is ThemeMode.DARK else ThemeMode.DARK)

    def set_language(self, lang: str) -> None:
        normalized = "en" if lang.lower().startswith("en") else "ar"
        if self._language == normalized:
            return
        self._language = normalized
        self._prefs["language"] = normalized
        self._save_prefs()
        self.language_changed.emit(self._language)

    def toggle_language(self) -> None:
        self.set_language("en" if self._language == "ar" else "ar")

    def record_in_app_notification(
        self,
        *,
        title: str,
        body: str,
        level: str = "info",
        data: dict[str, Any] | None = None,
        show_system_tray: bool = False,
    ) -> None:
        """Records an in-app notification in history and displays a live ToastBanner + optional OS tray alert."""
        entry: dict[str, Any] = {
            "id": uuid.uuid4().hex[:8],
            "title": title,
            "body": body,
            "data": data or {},
            "received_at": datetime.now().strftime("%H:%M:%S"),
        }
        self._notifications_history.insert(0, entry)
        self.notification_recorded.emit(entry)
        self.toast_requested.emit(level, f"{title}: {body}" if body else title)
        if show_system_tray:
            self.desktop_notification_requested.emit(title, body)

    def _set_busy(self, busy: bool) -> None:
        if self._is_busy != busy:
            self._is_busy = busy
            self.busy_changed.emit(busy)

    # ------------------------------------------------------------------
    # Bootstrap & Auto-Activated Notifications Lifecycle
    # ------------------------------------------------------------------

    async def bootstrap(self) -> None:
        """Initializes HosteDay SDK, starts reactive streams, and auto-syncs desktop device token."""
        self._set_busy(True)
        try:
            await Hosteday.initialize_app(
                config_path=self._config_path,
                firebase_config_path=self._firebase_config_path,
                auth_storage=JsonFileHostedayAuthStorage(self._session_path),
                connect_realtime=self._auto_realtime,
                enable_active_probe=True,
            )
            self.sdk_ready.emit(Hosteday.client.host)
            self.user_changed.emit(Hosteday.auth.current_user)
            self.connectivity_changed.emit(Hosteday.is_online)
            self.realtime_state_changed.emit(
                Hosteday.realtime.is_connected,
                Hosteday.realtime.socket_id or "",
            )
            self._start_stream_listeners()

            # Subscribe to live platform notification channels (announcements & private-user.{id})
            if self._notifications_enabled:
                asyncio.create_task(self._bind_notification_channels())
        except HostedayException as exc:
            self.toast_requested.emit("error", exc.display_message)
        except Exception as exc:
            self.toast_requested.emit("error", f"فشلت تهيئة حزمة HosteDay: {exc}")
        finally:
            self._set_busy(False)

    async def set_notifications_enabled(self, enabled: bool) -> None:
        self._notifications_enabled = enabled
        self._prefs["notifications_enabled"] = enabled
        self._save_prefs()
        if not Hosteday.is_initialized:
            self.notification_channels_changed.emit()
            return
        if enabled:
            await self._bind_notification_channels()
            self.toast_requested.emit("success", self.t("toast_notif_enabled"))
        else:
            await self._teardown_all_notif_channels()
            self.toast_requested.emit("info", self.t("toast_notif_disabled"))

    async def reconnect_notification_channels(self) -> None:
        """Forces a fresh WebSocket check and re-binds all platform notification channels."""
        if not self._ensure_sdk_ready():
            return
        self._last_realtime_error = None
        await self._teardown_all_notif_channels()
        await self._bind_notification_channels(force_connect=True)
        self.toast_requested.emit("info", "تمت إعادة محاولة ربط قنوات إشعارات المنصة.")

    async def set_realtime_enabled(self, enabled: bool) -> None:
        self._auto_realtime = enabled
        self._prefs["auto_realtime"] = enabled
        self._save_prefs()
        if not Hosteday.is_initialized:
            return
        try:
            if enabled:
                await Hosteday.connect_realtime()
                self.toast_requested.emit("success", "تم تفعيل اتصال البث الفوري (Realtime).")
            else:
                await Hosteday.disconnect_realtime()
                self.toast_requested.emit("info", "تم إيقاف اتصال البث الفوري.")
        except HostedayException as exc:
            self.toast_requested.emit("error", exc.display_message)

    def _start_stream_listeners(self) -> None:
        self._stream_tasks.append(asyncio.create_task(self._watch_user_changes()))
        self._stream_tasks.append(asyncio.create_task(self._watch_connectivity()))
        self._stream_tasks.append(asyncio.create_task(self._watch_realtime_state()))
        self._stream_tasks.append(asyncio.create_task(self._watch_realtime_errors()))

    async def _watch_user_changes(self) -> None:
        try:
            async for user in Hosteday.auth.user_changes():
                self.user_changed.emit(user)
                if self._notifications_enabled:
                    asyncio.create_task(self._bind_notification_channels())
        except asyncio.CancelledError:
            return

    async def _watch_connectivity(self) -> None:
        try:
            async for online in Hosteday.connectivity.on_status_change():
                self.connectivity_changed.emit(online)
        except asyncio.CancelledError:
            return

    async def _watch_realtime_state(self) -> None:
        try:
            async for connected in Hosteday.realtime.on_connection_state_changed():
                self.realtime_state_changed.emit(
                    connected,
                    Hosteday.realtime.socket_id or "",
                )
                if connected and self._notifications_enabled:
                    asyncio.create_task(self._bind_notification_channels())
                elif not connected:
                    for key in list(self._notif_channel_status.keys()):
                        self._notif_channel_status[key] = "غير متصل"
                    self.notification_channels_changed.emit()
        except asyncio.CancelledError:
            return

    async def _watch_realtime_errors(self) -> None:
        try:
            async for err in Hosteday.realtime.on_error():
                if not err:
                    continue
                self._last_realtime_error = err
                for ch_key in list(self._notif_channel_status.keys()):
                    if ch_key in err:
                        self._notif_channel_status[ch_key] = f"error: {err}"
                self.notification_channels_changed.emit()
        except asyncio.CancelledError:
            return

    # ------------------------------------------------------------------
    # Realtime Push Notification Bridge (private-user.{id} + announcements)
    # ------------------------------------------------------------------

    async def _ensure_realtime_connected(self, *, timeout: float = 8.0) -> bool:
        """Ensures the Reverb WebSocket handshake completes and ``socket_id`` is ready."""
        if not Hosteday.is_initialized or not Hosteday.config.has_realtime:
            return False
        if not Hosteday.realtime.is_connected or not Hosteday.realtime.socket_id:
            try:
                await Hosteday.realtime.connect()
            except Exception as exc:
                self._last_realtime_error = str(exc)
                self.notification_channels_changed.emit()
                return False

        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            if Hosteday.realtime.is_connected and Hosteday.realtime.socket_id:
                return True
            await asyncio.sleep(0.05)
        return bool(Hosteday.realtime.is_connected and Hosteday.realtime.socket_id)

    async def _bind_notification_channels(self, *, force_connect: bool = False) -> None:
        """Subscribes to ``announcements`` and ``private-user.{id}`` for ``NotificationReceived``."""
        if not Hosteday.is_initialized or not Hosteday.config.has_realtime:
            return

        if force_connect or not Hosteday.realtime.is_connected or not Hosteday.realtime.socket_id:
            connected = await self._ensure_realtime_connected()
            if not connected:
                self._notif_channel_status["announcements"] = "غير متصل"
                user = Hosteday.auth.current_user
                if user is not None and user.id:
                    self._notif_channel_status[f"private-user.{user.id}"] = "غير متصل"
                self.notification_channels_changed.emit()
                return

        event_names = (
            "NotificationReceived",
            "notification.received",
            "NotificationSent",
            "notification",
            "AnnouncementCreated",
            "Illuminate\\Notifications\\Events\\BroadcastNotificationCreated",
        )

        # 1) Public channel: announcements
        if "announcements" not in self._notif_subscriptions:
            try:
                self._notif_channel_status["announcements"] = "جاري الاشتراك..."
                pub_ch = Hosteday.realtime.public_channel("announcements")
                subs: list[ChannelSubscription] = [
                    pub_ch.bind(
                        "pusher:subscription_succeeded",
                        lambda _ev: self._mark_channel_subscribed("announcements"),
                    )
                ]
                for ev_name in event_names:
                    subs.append(pub_ch.bind(ev_name, self._handle_realtime_notification_event))
                self._notif_subscriptions["announcements"] = subs
                await Hosteday.realtime.subscribe_public("announcements")
                if pub_ch.is_subscribed:
                    self._notif_channel_status["announcements"] = "مشترك ✓"
            except Exception as exc:
                msg = exc.display_message if isinstance(exc, HostedayException) else str(exc)
                self._notif_channel_status["announcements"] = f"error: {msg}"
                self._notif_subscriptions.pop("announcements", None)

        # 2) Private user channel: private-user.{user_id}
        user = Hosteday.auth.current_user
        target_user_id = str(user.id).strip() if user is not None and user.id else None

        if self._bound_user_channel_id and self._bound_user_channel_id != target_user_id:
            await self._teardown_notif_channel(f"private-user.{self._bound_user_channel_id}")
            self._bound_user_channel_id = None

        if target_user_id:
            priv_key = f"private-user.{target_user_id}"
            if priv_key not in self._notif_subscriptions:
                try:
                    self._notif_channel_status[priv_key] = "connecting"
                    priv_ch = Hosteday.realtime.private_channel(f"user.{target_user_id}")
                    priv_subs: list[ChannelSubscription] = [
                        priv_ch.bind(
                            "pusher:subscription_succeeded",
                            lambda _ev, k=priv_key: self._mark_channel_subscribed(k),
                        )
                    ]
                    for ev_name in event_names:
                        priv_subs.append(
                            priv_ch.bind(ev_name, self._handle_realtime_notification_event)
                        )
                    self._notif_subscriptions[priv_key] = priv_subs
                    await Hosteday.realtime.subscribe_private(f"user.{target_user_id}")
                    self._bound_user_channel_id = target_user_id
                    if priv_ch.is_subscribed:
                        self._notif_channel_status[priv_key] = "مشترك ✓"
                except Exception as exc:
                    msg = exc.display_message if isinstance(exc, HostedayException) else str(exc)
                    self._notif_channel_status[priv_key] = f"error: {msg}"
                    for sub in self._notif_subscriptions.pop(priv_key, ()):
                        sub.cancel()

        self.notification_channels_changed.emit()

    def _mark_channel_subscribed(self, channel_key: str) -> None:
        self._notif_channel_status[channel_key] = "مشترك ✓"
        self.notification_channels_changed.emit()

    async def _teardown_notif_channel(self, channel_key: str) -> None:
        for sub in self._notif_subscriptions.pop(channel_key, ()):
            sub.cancel()
        self._notif_channel_status.pop(channel_key, None)
        if Hosteday.is_initialized:
            try:
                await Hosteday.realtime.unsubscribe(channel_key)
            except Exception:
                pass

    async def _teardown_all_notif_channels(self) -> None:
        for key in list(self._notif_subscriptions.keys()):
            await self._teardown_notif_channel(key)
        self._notif_channel_status.clear()
        self._bound_user_channel_id = None
        self.notification_channels_changed.emit()

    def _handle_realtime_notification_event(self, event: HostedayRealtimeEvent) -> None:
        channel_name = event.channel_name
        event_name = event.name
        payload: dict[str, Any] = dict(event.payload) if isinstance(event.payload, dict) else {}

        nested_data = payload.get("data")
        if isinstance(nested_data, str) and nested_data.strip():
            try:
                parsed_nested = json.loads(nested_data)
                if isinstance(parsed_nested, dict):
                    nested_data = parsed_nested
            except json.JSONDecodeError:
                pass

        if isinstance(nested_data, dict):
            merged_payload: dict[str, Any] = {**nested_data, **payload}
        else:
            merged_payload = payload

        title = str(
            merged_payload.get("title")
            or merged_payload.get("subject")
            or f"إشعار جديد ({channel_name})"
        ).strip()
        body = str(
            merged_payload.get("body")
            or merged_payload.get("message")
            or merged_payload.get("text")
            or ""
        ).strip()

        dedup_id = str(
            merged_payload.get("notification_id")
            or merged_payload.get("id")
            or f"{channel_name}:{event_name}:{title}:{body}"
        )
        if dedup_id in self._seen_notif_keys:
            return
        self._seen_notif_keys.add(dedup_id)
        if len(self._seen_notif_keys) > 200:
            self._seen_notif_keys.clear()

        self.record_in_app_notification(
            title=title,
            body=body,
            level="info",
            data={"channel": channel_name, "event": event_name, **merged_payload},
            show_system_tray=True,
        )

    async def check_connectivity(self) -> None:
        if not Hosteday.is_initialized:
            return
        online = await Hosteday.connectivity.check_now()
        self.connectivity_changed.emit(online)
        self.toast_requested.emit(
            "success" if online else "error",
            self.t("toast_online") if online else self.t("toast_offline"),
        )

    # ------------------------------------------------------------------
    # Authentication Flows
    # ------------------------------------------------------------------

    async def sign_in(self, *, email: str, password: str) -> bool:
        if not self._ensure_sdk_ready():
            return False
        self._set_busy(True)
        try:
            cred = await Hosteday.auth.sign_in_with_email_and_password(
                email=email,
                password=password,
            )
            name = cred.user.display_name or cred.user.email or ""
            self.record_in_app_notification(
                title=self.t("toast_signed_in_title"),
                body=self.t("toast_signed_in_body", name=name),
                level="success",
            )
            return True
        except (HostedayAuthException, HostedayException) as exc:
            self.toast_requested.emit("error", exc.display_message)
            return False
        finally:
            self._set_busy(False)

    async def register(self, *, name: str, email: str, password: str) -> bool:
        if not self._ensure_sdk_ready():
            return False
        self._set_busy(True)
        try:
            additional = {"name": name.strip()} if name.strip() else None
            cred = await Hosteday.auth.create_user_with_email_and_password(
                email=email,
                password=password,
                additional_data=additional,
            )
            display = cred.user.display_name or cred.user.email or ""
            self.record_in_app_notification(
                title=self.t("toast_registered_title"),
                body=self.t("toast_registered_body", name=display),
                level="success",
            )
            return True
        except (HostedayAuthException, HostedayException) as exc:
            self.toast_requested.emit("error", exc.display_message)
            return False
        finally:
            self._set_busy(False)

    async def send_password_reset(self, *, email: str) -> bool:
        if not self._ensure_sdk_ready():
            return False
        self._set_busy(True)
        try:
            await Hosteday.auth.send_password_reset_email(email=email)
            self.toast_requested.emit("success", self.t("toast_reset_sent"))
            return True
        except (HostedayAuthException, HostedayException) as exc:
            self.toast_requested.emit("error", exc.display_message)
            return False
        finally:
            self._set_busy(False)

    async def reload_user(self) -> None:
        if not self._ensure_sdk_ready():
            return
        self._set_busy(True)
        try:
            await Hosteday.auth.reload()
            self.user_changed.emit(Hosteday.auth.current_user)
            self.toast_requested.emit("info", self.t("toast_profile_reloaded"))
        except (HostedayAuthException, HostedayException) as exc:
            self.toast_requested.emit("error", exc.display_message)
        finally:
            self._set_busy(False)

    async def update_profile(self, *, name: str) -> bool:
        if not self._ensure_sdk_ready():
            return False
        self._set_busy(True)
        try:
            user = await Hosteday.auth.update_profile(name=name)
            self.user_changed.emit(user)
            self.toast_requested.emit(
                "success",
                self.t("toast_name_updated", name=user.display_name or name),
            )
            return True
        except (HostedayAuthException, HostedayException) as exc:
            self.toast_requested.emit("error", exc.display_message)
            return False
        finally:
            self._set_busy(False)

    async def update_avatar(self, *, file_path: Path) -> bool:
        if not self._ensure_sdk_ready():
            return False
        self._set_busy(True)
        try:
            raw_bytes = await asyncio.to_thread(file_path.read_bytes)
            ext = file_path.suffix.lstrip(".")
            await Hosteday.auth.update_avatar(data=raw_bytes, extension=ext)
            await Hosteday.auth.reload()
            self.user_changed.emit(Hosteday.auth.current_user)
            self.toast_requested.emit("success", self.t("toast_avatar_updated"))
            return True
        except (OSError, HostedayAuthException, HostedayException) as exc:
            msg = exc.display_message if isinstance(exc, HostedayException) else str(exc)
            self.toast_requested.emit("error", msg)
            return False
        finally:
            self._set_busy(False)

    async def send_email_verification(self) -> None:
        if not self._ensure_sdk_ready():
            return
        self._set_busy(True)
        try:
            await Hosteday.auth.send_email_verification()
            self.toast_requested.emit("success", self.t("toast_verify_sent"))
        except (HostedayAuthException, HostedayException) as exc:
            self.toast_requested.emit("error", exc.display_message)
        finally:
            self._set_busy(False)

    async def send_current_user_password_reset(self) -> None:
        if not self._ensure_sdk_ready():
            return
        self._set_busy(True)
        try:
            await Hosteday.auth.send_current_user_password_reset_email()
            self.toast_requested.emit("success", self.t("toast_pwd_reset_sent"))
        except (HostedayAuthException, HostedayException) as exc:
            self.toast_requested.emit("error", exc.display_message)
        finally:
            self._set_busy(False)

    async def sign_out(self) -> None:
        if not self._ensure_sdk_ready():
            return
        self._set_busy(True)
        try:
            await Hosteday.auth.sign_out()
            self.toast_requested.emit("info", self.t("toast_signed_out"))
        except (HostedayAuthException, HostedayException) as exc:
            self.toast_requested.emit("info", f"{self.t('toast_signed_out')} ({exc.display_message})")
        finally:
            self._set_busy(False)

    async def delete_account(self) -> None:
        if not self._ensure_sdk_ready():
            return
        self._set_busy(True)
        try:
            await Hosteday.auth.delete_user()
            self.toast_requested.emit("info", self.t("toast_account_deleted"))
        except (HostedayAuthException, HostedayException) as exc:
            self.toast_requested.emit("error", exc.display_message)
        finally:
            self._set_busy(False)

    async def shutdown(self) -> None:
        await self._teardown_all_notif_channels()
        for task in self._stream_tasks:
            if not task.done():
                task.cancel()
        if self._stream_tasks:
            await asyncio.gather(*self._stream_tasks, return_exceptions=True)
        self._stream_tasks.clear()
        if Hosteday.is_initialized:
            await Hosteday.dispose()

    def _ensure_sdk_ready(self) -> bool:
        if not Hosteday.is_initialized:
            self.toast_requested.emit(
                "error",
                "حزمة HosteDay غير مهيأة. تحقق من ملف hosteday_config.json.",
            )
            return False
        return True
