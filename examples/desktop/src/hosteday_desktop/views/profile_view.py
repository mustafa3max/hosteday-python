"""Full-width responsive Profile view with real HTTP avatar loading and lightbox zoom preview."""

from __future__ import annotations

import asyncio
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from hosteday import HostedayUser
from hosteday_desktop.i18n import tr
from hosteday_desktop.state.app_controller import AppController
from hosteday_desktop.widgets.avatar_widget import AvatarLightboxDialog, CircularAvatarWidget


class ProfileView(QWidget):
    """Consumer profile page using full-width 2-column responsive layout and clickable avatar zoom."""

    def __init__(self, controller: AppController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._current_user: HostedayUser | None = None

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        root_layout.addWidget(scroll)

        container = QWidget(scroll)
        scroll.setWidget(container)

        outer = QVBoxLayout(container)
        outer.setContentsMargins(24, 20, 24, 28)
        outer.setSpacing(18)

        # Page Title Row
        header_row = QHBoxLayout()
        self._page_title = QLabel("", container)
        self._page_title.setObjectName("PageTitle")
        self._refresh_btn = QPushButton("", container)
        self._refresh_btn.setObjectName("IconButton")
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(lambda: asyncio.create_task(self._controller.reload_user()))
        header_row.addWidget(self._page_title)
        header_row.addStretch(1)
        header_row.addWidget(self._refresh_btn)
        outer.addLayout(header_row)

        # 1) Full-Width Hero Card
        hero_card = QFrame(container)
        hero_card.setObjectName("DashboardCard")
        hero_layout = QHBoxLayout(hero_card)
        hero_layout.setContentsMargins(28, 24, 28, 24)
        hero_layout.setSpacing(22)

        self._avatar = CircularAvatarWidget(size=96, clickable=True, parent=hero_card)
        self._avatar.clicked.connect(self._open_avatar_lightbox)
        hero_layout.addWidget(self._avatar, alignment=Qt.AlignmentFlag.AlignVCenter)

        info_col = QVBoxLayout()
        info_col.setSpacing(6)
        self._name_display = QLabel("—", hero_card)
        self._name_display.setObjectName("PageTitle")
        self._email_display = QLabel("—", hero_card)
        self._email_display.setObjectName("MutedText")

        badge_row = QHBoxLayout()
        badge_row.setSpacing(10)
        self._verified_badge = QLabel("", hero_card)
        self._verified_badge.setObjectName("BadgeUnverified")
        self._zoom_hint = QLabel("", hero_card)
        self._zoom_hint.setObjectName("MutedText")
        badge_row.addWidget(self._verified_badge)
        badge_row.addWidget(self._zoom_hint)
        badge_row.addStretch(1)

        info_col.addWidget(self._name_display)
        info_col.addWidget(self._email_display)
        info_col.addLayout(badge_row)
        hero_layout.addLayout(info_col, 1)

        outer.addWidget(hero_card)

        # 2) Balanced 2-Column Responsive Cards Grid
        grid = QGridLayout()
        grid.setSpacing(18)

        # Column 1: Personal Info & Profile Photo Card
        edit_card = QFrame(container)
        edit_card.setObjectName("DashboardCard")
        edit_layout = QVBoxLayout(edit_card)
        edit_layout.setContentsMargins(24, 22, 24, 22)
        edit_layout.setSpacing(14)

        self._info_section_title = QLabel("", edit_card)
        self._info_section_title.setObjectName("SectionTitle")
        edit_layout.addWidget(self._info_section_title)

        self._name_lbl = QLabel("", edit_card)
        self._name_lbl.setObjectName("FieldLabel")
        edit_layout.addWidget(self._name_lbl)

        name_row = QHBoxLayout()
        name_row.setSpacing(10)
        self._name_input = QLineEdit(edit_card)
        self._save_name_btn = QPushButton("", edit_card)
        self._save_name_btn.setObjectName("PrimaryButton")
        self._save_name_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_name_btn.clicked.connect(self._handle_save_name)
        name_row.addWidget(self._name_input, 1)
        name_row.addWidget(self._save_name_btn)
        edit_layout.addLayout(name_row)

        divider = QFrame(edit_card)
        divider.setObjectName("Divider")
        edit_layout.addWidget(divider)

        self._avatar_section_title = QLabel("", edit_card)
        self._avatar_section_title.setObjectName("SectionTitle")
        edit_layout.addWidget(self._avatar_section_title)

        self._avatar_hint = QLabel("", edit_card)
        self._avatar_hint.setObjectName("MutedText")
        self._avatar_hint.setWordWrap(True)
        edit_layout.addWidget(self._avatar_hint)

        self._upload_avatar_btn = QPushButton("", edit_card)
        self._upload_avatar_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._upload_avatar_btn.clicked.connect(self._handle_upload_avatar)
        edit_layout.addWidget(self._upload_avatar_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        edit_layout.addStretch(1)

        # Column 2: Security & Account Actions Card
        actions_card = QFrame(container)
        actions_card.setObjectName("DashboardCard")
        actions_layout = QVBoxLayout(actions_card)
        actions_layout.setContentsMargins(24, 22, 24, 22)
        actions_layout.setSpacing(14)

        self._sec_title = QLabel("", actions_card)
        self._sec_title.setObjectName("SectionTitle")
        actions_layout.addWidget(self._sec_title)

        self._verify_btn = QPushButton("", actions_card)
        self._verify_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._verify_btn.clicked.connect(
            lambda: asyncio.create_task(self._controller.send_email_verification())
        )
        actions_layout.addWidget(self._verify_btn)

        self._reset_pwd_btn = QPushButton("", actions_card)
        self._reset_pwd_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reset_pwd_btn.clicked.connect(
            lambda: asyncio.create_task(self._controller.send_current_user_password_reset())
        )
        actions_layout.addWidget(self._reset_pwd_btn)

        divider2 = QFrame(actions_card)
        divider2.setObjectName("Divider")
        actions_layout.addWidget(divider2)

        actions_layout.addStretch(1)

        danger_row = QHBoxLayout()
        danger_row.setSpacing(10)

        self._sign_out_btn = QPushButton("", actions_card)
        self._sign_out_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sign_out_btn.clicked.connect(
            lambda: asyncio.create_task(self._controller.sign_out())
        )

        self._delete_btn = QPushButton("", actions_card)
        self._delete_btn.setObjectName("DangerButton")
        self._delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._delete_btn.clicked.connect(self._handle_delete_account)

        danger_row.addWidget(self._sign_out_btn)
        danger_row.addStretch(1)
        danger_row.addWidget(self._delete_btn)
        actions_layout.addLayout(danger_row)

        grid.addWidget(edit_card, 0, 0)
        grid.addWidget(actions_card, 0, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        outer.addLayout(grid)
        outer.addStretch(1)

        self._controller.busy_changed.connect(self._on_busy_changed)
        self._controller.language_changed.connect(self._apply_language)
        self._apply_language(self._controller.language)

    def _apply_language(self, lang: str) -> None:
        self._page_title.setText(tr(lang, "profile_title"))
        self._refresh_btn.setText(tr(lang, "profile_refresh"))
        self._zoom_hint.setText(tr(lang, "profile_zoom_hint"))
        self._info_section_title.setText(tr(lang, "profile_info_section"))
        self._name_lbl.setText(tr(lang, "profile_display_name"))
        self._name_input.setPlaceholderText(tr(lang, "profile_display_name_placeholder"))
        self._save_name_btn.setText(tr(lang, "profile_save_name"))
        self._avatar_section_title.setText(tr(lang, "profile_avatar_section"))
        self._avatar_hint.setText(tr(lang, "profile_avatar_hint"))
        self._upload_avatar_btn.setText(tr(lang, "profile_change_avatar"))
        self._sec_title.setText(tr(lang, "profile_security_section"))
        self._verify_btn.setText(tr(lang, "profile_verify_email_btn"))
        self._reset_pwd_btn.setText(tr(lang, "profile_change_password_btn"))
        self._sign_out_btn.setText(tr(lang, "profile_sign_out_btn"))
        self._delete_btn.setText(tr(lang, "profile_delete_account_btn"))
        if self._current_user is not None:
            self._update_verification_badge(self._current_user)

    def bind_user(self, user: HostedayUser | None, *, force_avatar: bool = False) -> None:
        """Updates displayed profile fields and loads the user's real avatar photo."""
        self._current_user = user
        if user is None:
            return
        display = user.display_name or user.email or "HosteDay"
        self._name_display.setText(display)
        self._email_display.setText(user.email or "—")
        self._name_input.setText(user.display_name or "")
        self._update_verification_badge(user)

        avatar_url = self._controller.resolve_user_avatar_url(user)
        self._avatar.set_user_avatar(
            display_name=display,
            photo_url=avatar_url,
            force=force_avatar,
        )

    def _update_verification_badge(self, user: HostedayUser) -> None:
        lang = self._controller.language
        if user.is_email_verified:
            self._verified_badge.setText(tr(lang, "profile_verified"))
            self._verified_badge.setObjectName("BadgeVerified")
            self._verify_btn.setVisible(False)
        else:
            self._verified_badge.setText(tr(lang, "profile_unverified"))
            self._verified_badge.setObjectName("BadgeUnverified")
            self._verify_btn.setVisible(True)
        self._verified_badge.style().unpolish(self._verified_badge)
        self._verified_badge.style().polish(self._verified_badge)

    def _open_avatar_lightbox(self) -> None:
        pix = self._avatar.raw_pixmap or self._avatar.pixmap()
        if pix is None or pix.isNull():
            return
        lang = self._controller.language
        dialog = AvatarLightboxDialog(
            pix,
            title=tr(lang, "profile_lightbox_title"),
            close_text=tr(lang, "profile_close"),
            parent=self,
        )
        dialog.exec()

    def _on_busy_changed(self, busy: bool) -> None:
        for btn in (
            self._save_name_btn,
            self._upload_avatar_btn,
            self._verify_btn,
            self._reset_pwd_btn,
            self._sign_out_btn,
            self._delete_btn,
        ):
            btn.setDisabled(busy)

    def _handle_save_name(self) -> None:
        asyncio.create_task(self._controller.update_profile(name=self._name_input.text()))

    def _handle_upload_avatar(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            tr(self._controller.language, "profile_select_avatar_dialog"),
            "",
            "Images (*.png *.jpg *.jpeg *.webp)",
        )
        if selected:
            asyncio.create_task(self._upload_and_refresh(Path(selected)))

    async def _upload_and_refresh(self, path: Path) -> None:
        ok = await self._controller.update_avatar(file_path=path)
        if ok and self._controller.current_user is not None:
            self.bind_user(self._controller.current_user, force_avatar=True)

    def _handle_delete_account(self) -> None:
        lang = self._controller.language
        reply = QMessageBox.warning(
            self,
            tr(lang, "profile_delete_title"),
            tr(lang, "profile_delete_confirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply == QMessageBox.StandardButton.Yes:
            asyncio.create_task(self._controller.delete_account())
