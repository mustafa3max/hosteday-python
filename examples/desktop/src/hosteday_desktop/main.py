"""Entry point integrating PySide6 (RTL/LTR), ``qasync``, and ``Hosteday.initialize_app()``."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QStackedWidget,
    QStyle,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)
from qasync import QEventLoop

from hosteday import HostedayUser
from hosteday_desktop.i18n import tr
from hosteday_desktop.state.app_controller import AppController
from hosteday_desktop.theme import ThemeMode, build_stylesheet, get_palette
from hosteday_desktop.views import (
    DashboardShell,
    ForgotPasswordView,
    LoginView,
    RegisterView,
)
from hosteday_desktop.widgets import BrandHeader, ToastBanner


def _resolve_project_root() -> Path:
    """Locates ``examples/desktop/`` containing ``hosteday_config.json`` and ``assets/logo.png``."""
    return Path(__file__).resolve().parents[2]


def _resolve_firebase_config_path(project_root: Path) -> Path | None:
    """Locates an optional ``firebase-config.json`` next to ``hosteday_config.json`` or in ``web/``."""
    for candidate in (
        project_root / "firebase-config.json",
        project_root / "web" / "firebase-config.json",
    ):
        if candidate.is_file():
            return candidate
    return None


class MainWindow(QMainWindow):
    """Primary desktop window coordinating header, toasts, auth flow, and HosteDay Auctions app."""

    def __init__(self, controller: AppController, *, logo_path: Path) -> None:
        super().__init__()
        self._controller = controller
        self._shutdown_started = False

        self.setWindowTitle(tr(controller.language, "app_window_title"))
        self.resize(1240, 800)
        self.setMinimumSize(940, 650)

        root = QWidget(self)
        root.setObjectName("RootWindow")
        self.setCentralWidget(root)

        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._header = BrandHeader(logo_path=logo_path, parent=root)
        layout.addWidget(self._header)

        toast_wrapper = QVBoxLayout()
        toast_wrapper.setContentsMargins(20, 10, 20, 0)
        self._toast = ToastBanner(root)
        toast_wrapper.addWidget(self._toast)
        layout.addLayout(toast_wrapper)

        self._stack = QStackedWidget(root)
        self._login_view = LoginView(controller, self._stack)
        self._register_view = RegisterView(controller, self._stack)
        self._forgot_view = ForgotPasswordView(controller, self._stack)
        self._dashboard_shell = DashboardShell(controller, self._stack)

        self._stack.addWidget(self._login_view)
        self._stack.addWidget(self._register_view)
        self._stack.addWidget(self._forgot_view)
        self._stack.addWidget(self._dashboard_shell)
        layout.addWidget(self._stack, 1)

        # Auth navigation
        self._login_view.navigate_register.connect(
            lambda: self._stack.setCurrentWidget(self._register_view)
        )
        self._login_view.navigate_forgot_password.connect(
            lambda: self._stack.setCurrentWidget(self._forgot_view)
        )
        self._register_view.navigate_login.connect(
            lambda: self._stack.setCurrentWidget(self._login_view)
        )
        self._forgot_view.navigate_login.connect(
            lambda: self._stack.setCurrentWidget(self._login_view)
        )

        # Controller signals
        self._header.theme_toggle_requested.connect(controller.toggle_theme)
        self._header.language_toggle_requested.connect(controller.toggle_language)
        self._header.connectivity_check_requested.connect(
            lambda: asyncio.create_task(controller.check_connectivity())
        )
        controller.theme_changed.connect(self._apply_theme)
        controller.language_changed.connect(self._apply_language)
        controller.connectivity_changed.connect(self._header.set_online)
        controller.toast_requested.connect(self._toast.show_toast)
        controller.desktop_notification_requested.connect(self._show_system_notification)
        controller.user_changed.connect(self._on_user_changed)

        self._tray_icon: QSystemTrayIcon | None = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            tray_icon = (
                QIcon(str(logo_path))
                if logo_path.is_file()
                else self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxInformation)
            )
            self._tray_icon = QSystemTrayIcon(tray_icon, self)
            self._tray_icon.setToolTip("HosteDay Auctions")
            self._tray_icon.show()

        self._apply_language(controller.language)
        self._apply_theme(controller.theme)

    def _show_system_notification(self, title: str, body: str) -> None:
        if self._tray_icon is not None and QSystemTrayIcon.isSystemTrayAvailable():
            self._tray_icon.showMessage(
                title or "HosteDay",
                body,
                QSystemTrayIcon.MessageIcon.Information,
                5000,
            )

    def _apply_theme(self, mode: ThemeMode) -> None:
        palette = get_palette(mode)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(build_stylesheet(palette, is_rtl=self._controller.is_rtl))
        self._header.set_theme_mode(mode)

    def _apply_language(self, lang: str) -> None:
        direction = (
            Qt.LayoutDirection.RightToLeft if lang == "ar" else Qt.LayoutDirection.LeftToRight
        )
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setLayoutDirection(direction)
            app.setStyleSheet(
                build_stylesheet(get_palette(self._controller.theme), is_rtl=(lang == "ar"))
            )
        self.setLayoutDirection(direction)
        self.setWindowTitle(tr(lang, "app_window_title"))
        self._header.set_language(lang)

    def _on_user_changed(self, user: HostedayUser | None) -> None:
        if user is not None:
            self._dashboard_shell.bind_user(user)
            self._stack.setCurrentWidget(self._dashboard_shell)
        else:
            self._dashboard_shell.bind_user(None)
            if self._stack.currentWidget() is self._dashboard_shell:
                self._stack.setCurrentWidget(self._login_view)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._tray_icon is not None:
            self._tray_icon.hide()
        if not self._shutdown_started:
            self._shutdown_started = True
            asyncio.create_task(self._controller.shutdown())
        super().closeEvent(event)


def main() -> int:
    """Launches the PySide6 + qasync HosteDay Auctions desktop application."""
    app = QApplication(sys.argv)
    app.setApplicationName("HosteDay Auctions")

    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)

    project_root = _resolve_project_root()
    config_path = project_root / "hosteday_config.json"
    firebase_config_path = _resolve_firebase_config_path(project_root)
    session_path = project_root / ".hosteday_session.json"
    logo_path = project_root / "assets" / "logo.png"

    controller = AppController(
        config_path=config_path,
        session_path=session_path,
        firebase_config_path=firebase_config_path,
    )
    window = MainWindow(controller, logo_path=logo_path)
    window.show()

    with loop:
        loop.create_task(controller.bootstrap())
        return int(loop.run_forever())


if __name__ == "__main__":
    raise SystemExit(main())
