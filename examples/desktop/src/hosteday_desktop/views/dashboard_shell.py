"""Authenticated consumer workspace shell with RTL/LTR sidebar across 5 clean end-user pages."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from hosteday import HostedayUser
from hosteday_desktop.i18n import tr
from hosteday_desktop.state.app_controller import AppController
from hosteday_desktop.views.live_bidding_view import LiveBiddingView
from hosteday_desktop.views.marketplace_view import MarketplaceView
from hosteday_desktop.views.notifications_view import NotificationsView
from hosteday_desktop.views.profile_view import ProfileView
from hosteday_desktop.views.settings_view import SettingsView
from hosteday_desktop.widgets.avatar_widget import CircularAvatarWidget


class DashboardShell(QWidget):
    """Sidebar + content stack hosting Live Auctions, Marketplace, Notifications, Profile, and Settings."""

    def __init__(self, controller: AppController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._current_user: HostedayUser | None = None

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Sidebar
        sidebar = QFrame(self)
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(240)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(12, 16, 12, 16)
        sb_layout.setSpacing(6)

        self._section_lbl = QLabel("", sidebar)
        self._section_lbl.setObjectName("SidebarSection")
        sb_layout.addWidget(self._section_lbl)

        self._stack = QStackedWidget(self)
        self.live_bidding_view = LiveBiddingView(controller, self._stack)
        self.marketplace_view = MarketplaceView(controller, self._stack)
        self.notifications_view = NotificationsView(controller, self._stack)
        self.profile_view = ProfileView(controller, self._stack)
        self.settings_view = SettingsView(controller, self._stack)

        self._nav_specs: list[tuple[str, str, QWidget]] = [
            ("🔨", "nav_auctions", self.live_bidding_view),
            ("🛍", "nav_marketplace", self.marketplace_view),
            ("🔔", "nav_notifications", self.notifications_view),
            ("👤", "nav_profile", self.profile_view),
            ("⚙", "nav_settings", self.settings_view),
        ]

        self._nav_buttons: list[tuple[QPushButton, str, str, QWidget]] = []
        for icon, i18n_key, page in self._nav_specs:
            self._stack.addWidget(page)
            btn = QPushButton("", sidebar)
            btn.setObjectName("NavButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, p=page: self.select_page(p))
            sb_layout.addWidget(btn)
            self._nav_buttons.append((btn, icon, i18n_key, page))

        sb_layout.addStretch(1)

        # Sidebar User Footer with mini circular avatar
        user_box = QFrame(sidebar)
        user_box.setObjectName("InfoTile")
        ub_layout = QHBoxLayout(user_box)
        ub_layout.setContentsMargins(10, 10, 10, 10)
        ub_layout.setSpacing(10)

        self._sidebar_avatar = CircularAvatarWidget(size=36, clickable=False, parent=user_box)
        ub_layout.addWidget(self._sidebar_avatar)

        u_text_col = QVBoxLayout()
        u_text_col.setSpacing(1)
        self._signed_in_lbl = QLabel("", user_box)
        self._signed_in_lbl.setObjectName("FieldLabel")
        self._user_name_lbl = QLabel("—", user_box)
        self._user_name_lbl.setObjectName("SectionTitle")
        self._user_name_lbl.setWordWrap(True)
        u_text_col.addWidget(self._signed_in_lbl)
        u_text_col.addWidget(self._user_name_lbl)
        ub_layout.addLayout(u_text_col, 1)

        sb_layout.addWidget(user_box)

        root.addWidget(sidebar)
        root.addWidget(self._stack, 1)

        controller.language_changed.connect(self._apply_language)
        self._apply_language(controller.language)
        self.select_page(self.live_bidding_view)

    def _apply_language(self, lang: str) -> None:
        self._section_lbl.setText(tr(lang, "nav_section"))
        self._signed_in_lbl.setText(tr(lang, "sidebar_signed_in_as"))
        for btn, icon, key, _page in self._nav_buttons:
            btn.setText(f"{icon}  {tr(lang, key)}")

    def select_page(self, target: QWidget) -> None:
        self._stack.setCurrentWidget(target)
        for btn, _icon, _key, page in self._nav_buttons:
            btn.setProperty("active", "true" if page is target else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if target is self.live_bidding_view:
            self.live_bidding_view.ensure_started()
        elif target is self.marketplace_view:
            self.marketplace_view.ensure_started()

    def bind_user(self, user: HostedayUser | None) -> None:
        self._current_user = user
        self.profile_view.bind_user(user)
        if user is not None:
            name = user.display_name or user.email or "HosteDay"
            self._user_name_lbl.setText(name)
            avatar_url = self._controller.resolve_user_avatar_url(user)
            self._sidebar_avatar.set_user_avatar(display_name=name, photo_url=avatar_url)
            if self._stack.currentWidget() is self.live_bidding_view:
                self.live_bidding_view.ensure_started()
        else:
            self._user_name_lbl.setText("—")
            self._sidebar_avatar.set_user_avatar(display_name="U", photo_url=None)
