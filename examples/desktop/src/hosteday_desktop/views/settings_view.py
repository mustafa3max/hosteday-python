"""Clean end-user Settings view for theme, language, desktop notifications, and sign-out."""

from __future__ import annotations

import asyncio

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from hosteday_desktop.i18n import tr
from hosteday_desktop.state.app_controller import AppController
from hosteday_desktop.theme.palette import ThemeMode


class SettingsView(QWidget):
    """End-user preferences for appearance (HosteDay Dark/Light), language (AR/EN), and alerts."""

    def __init__(self, controller: AppController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller

        outer_root = QVBoxLayout(self)
        outer_root.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        outer_root.addWidget(scroll)

        container = QWidget(scroll)
        scroll.setWidget(container)
        root = QVBoxLayout(container)
        root.setContentsMargins(24, 20, 24, 28)
        root.setSpacing(16)

        self._title = QLabel("", container)
        self._title.setObjectName("PageTitle")
        self._subtitle = QLabel("", container)
        self._subtitle.setObjectName("MutedText")
        root.addWidget(self._title)
        root.addWidget(self._subtitle)

        # 1) Appearance & Language Card
        appearance_card = QFrame(container)
        appearance_card.setObjectName("DashboardCard")
        ap_layout = QVBoxLayout(appearance_card)
        ap_layout.setContentsMargins(22, 18, 22, 18)
        ap_layout.setSpacing(14)

        self._ap_title = QLabel("", appearance_card)
        self._ap_title.setObjectName("SectionTitle")
        ap_layout.addWidget(self._ap_title)

        theme_row = QHBoxLayout()
        self._theme_label = QLabel("", appearance_card)
        self._dark_btn = QPushButton("", appearance_card)
        self._dark_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._dark_btn.clicked.connect(lambda: self._controller.set_theme(ThemeMode.DARK))
        self._light_btn = QPushButton("", appearance_card)
        self._light_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._light_btn.clicked.connect(lambda: self._controller.set_theme(ThemeMode.LIGHT))
        theme_row.addWidget(self._theme_label)
        theme_row.addStretch(1)
        theme_row.addWidget(self._dark_btn)
        theme_row.addWidget(self._light_btn)
        ap_layout.addLayout(theme_row)

        lang_row = QHBoxLayout()
        self._lang_label = QLabel("", appearance_card)
        self._ar_btn = QPushButton("", appearance_card)
        self._ar_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ar_btn.clicked.connect(lambda: self._controller.set_language("ar"))
        self._en_btn = QPushButton("", appearance_card)
        self._en_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._en_btn.clicked.connect(lambda: self._controller.set_language("en"))
        lang_row.addWidget(self._lang_label)
        lang_row.addStretch(1)
        lang_row.addWidget(self._ar_btn)
        lang_row.addWidget(self._en_btn)
        ap_layout.addLayout(lang_row)
        root.addWidget(appearance_card)

        # 2) Desktop Notifications Card
        notif_card = QFrame(container)
        notif_card.setObjectName("DashboardCard")
        nt_layout = QVBoxLayout(notif_card)
        nt_layout.setContentsMargins(22, 18, 22, 18)
        nt_layout.setSpacing(12)

        self._nt_title = QLabel("", notif_card)
        self._nt_title.setObjectName("SectionTitle")
        nt_layout.addWidget(self._nt_title)

        self._notif_toggle = QCheckBox("", notif_card)
        self._notif_toggle.setChecked(controller.notifications_enabled)
        self._notif_toggle.toggled.connect(
            lambda checked: asyncio.create_task(self._controller.set_notifications_enabled(checked))
        )
        nt_layout.addWidget(self._notif_toggle)
        root.addWidget(notif_card)

        # 3) Account Sign Out Card
        account_card = QFrame(container)
        account_card.setObjectName("DashboardCard")
        ac_layout = QHBoxLayout(account_card)
        ac_layout.setContentsMargins(22, 18, 22, 18)

        self._ac_title = QLabel("", account_card)
        self._ac_title.setObjectName("SectionTitle")
        self._sign_out_btn = QPushButton("", account_card)
        self._sign_out_btn.setObjectName("DangerButton")
        self._sign_out_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sign_out_btn.clicked.connect(
            lambda: asyncio.create_task(self._controller.sign_out())
        )
        ac_layout.addWidget(self._ac_title)
        ac_layout.addStretch(1)
        ac_layout.addWidget(self._sign_out_btn)
        root.addWidget(account_card)

        root.addStretch(1)

        controller.language_changed.connect(self._apply_language)
        controller.theme_changed.connect(lambda _mode: self._refresh_active_buttons())
        self._apply_language(controller.language)

    def _apply_language(self, lang: str) -> None:
        self._title.setText(tr(lang, "settings_title"))
        self._subtitle.setText(tr(lang, "settings_subtitle"))
        self._ap_title.setText(tr(lang, "settings_appearance_section"))
        self._theme_label.setText(tr(lang, "settings_theme_label"))
        self._dark_btn.setText(tr(lang, "settings_theme_dark"))
        self._light_btn.setText(tr(lang, "settings_theme_light"))
        self._lang_label.setText(tr(lang, "settings_language_label"))
        self._ar_btn.setText(tr(lang, "settings_lang_ar"))
        self._en_btn.setText(tr(lang, "settings_lang_en"))
        self._nt_title.setText(tr(lang, "settings_notif_section"))
        self._notif_toggle.setText(tr(lang, "settings_notif_toggle"))
        self._ac_title.setText(tr(lang, "settings_account_section"))
        self._sign_out_btn.setText(tr(lang, "settings_sign_out_btn"))
        self._refresh_active_buttons()

    def _refresh_active_buttons(self) -> None:
        is_dark = self._controller.theme is ThemeMode.DARK
        self._dark_btn.setObjectName("PrimaryButton" if is_dark else "")
        self._light_btn.setObjectName("PrimaryButton" if not is_dark else "")
        is_ar = self._controller.language == "ar"
        self._ar_btn.setObjectName("PrimaryButton" if is_ar else "")
        self._en_btn.setObjectName("PrimaryButton" if not is_ar else "")
        for btn in (self._dark_btn, self._light_btn, self._ar_btn, self._en_btn):
            btn.style().unpolish(btn)
            btn.style().polish(btn)
