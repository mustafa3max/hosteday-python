"""Consumer-grade registration view with full Arabic/English i18n."""

from __future__ import annotations

import asyncio

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hosteday_desktop.i18n import tr
from hosteday_desktop.state.app_controller import AppController


class RegisterView(QWidget):
    """Account registration card with password confirmation validation."""

    navigate_login = Signal()

    def __init__(self, controller: AppController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._is_busy = False

        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.setContentsMargins(24, 24, 24, 24)

        card = QFrame(self)
        card.setObjectName("AuthCard")
        card.setFixedWidth(430)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(12)

        self._title = QLabel("", card)
        self._title.setObjectName("PageTitle")
        self._subtitle = QLabel("", card)
        self._subtitle.setObjectName("MutedText")
        self._subtitle.setWordWrap(True)

        self._name_label = QLabel("", card)
        self._name_label.setObjectName("FieldLabel")
        self._name_input = QLineEdit(card)

        self._email_label = QLabel("", card)
        self._email_label.setObjectName("FieldLabel")
        self._email_input = QLineEdit(card)

        self._password_label = QLabel("", card)
        self._password_label.setObjectName("FieldLabel")
        self._password_input = QLineEdit(card)
        self._password_input.setEchoMode(QLineEdit.EchoMode.Password)

        self._confirm_label = QLabel("", card)
        self._confirm_label.setObjectName("FieldLabel")
        self._confirm_input = QLineEdit(card)
        self._confirm_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._confirm_input.returnPressed.connect(self._handle_submit)

        self._submit_btn = QPushButton("", card)
        self._submit_btn.setObjectName("PrimaryButton")
        self._submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._submit_btn.clicked.connect(self._handle_submit)

        footer = QHBoxLayout()
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._footer_lbl = QLabel("", card)
        self._footer_lbl.setObjectName("MutedText")
        self._login_btn = QPushButton("", card)
        self._login_btn.setObjectName("GhostButton")
        self._login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._login_btn.clicked.connect(self.navigate_login.emit)
        footer.addWidget(self._footer_lbl)
        footer.addWidget(self._login_btn)

        layout.addWidget(self._title)
        layout.addWidget(self._subtitle)
        layout.addSpacing(4)
        for lbl, widget in (
            (self._name_label, self._name_input),
            (self._email_label, self._email_input),
            (self._password_label, self._password_input),
            (self._confirm_label, self._confirm_input),
        ):
            layout.addWidget(lbl)
            layout.addWidget(widget)

        layout.addSpacing(4)
        layout.addWidget(self._submit_btn)
        layout.addLayout(footer)

        outer.addWidget(card)
        self._controller.busy_changed.connect(self._on_busy_changed)
        self._controller.language_changed.connect(self._apply_language)
        self._apply_language(self._controller.language)

    def _apply_language(self, lang: str) -> None:
        self._title.setText(tr(lang, "register_title"))
        self._subtitle.setText(tr(lang, "register_subtitle"))
        self._name_label.setText(tr(lang, "full_name_label"))
        self._name_input.setPlaceholderText(tr(lang, "full_name_placeholder"))
        self._email_label.setText(tr(lang, "email_label"))
        self._email_input.setPlaceholderText(tr(lang, "email_placeholder"))
        self._password_label.setText(tr(lang, "password_label"))
        self._password_input.setPlaceholderText(tr(lang, "password_choose_placeholder"))
        self._confirm_label.setText(tr(lang, "confirm_password_label"))
        self._confirm_input.setPlaceholderText(tr(lang, "confirm_password_placeholder"))
        self._submit_btn.setText(
            tr(lang, "creating_account_btn" if self._is_busy else "create_account_btn")
        )
        self._footer_lbl.setText(tr(lang, "have_account_prompt"))
        self._login_btn.setText(tr(lang, "sign_in_btn"))

    def _on_busy_changed(self, busy: bool) -> None:
        self._is_busy = busy
        self._submit_btn.setDisabled(busy)
        self._submit_btn.setText(
            tr(self._controller.language, "creating_account_btn" if busy else "create_account_btn")
        )

    def _handle_submit(self) -> None:
        password = self._password_input.text()
        confirm = self._confirm_input.text()
        if password != confirm:
            self._controller.toast_requested.emit(
                "error",
                tr(self._controller.language, "passwords_mismatch"),
            )
            return

        asyncio.create_task(
            self._controller.register(
                name=self._name_input.text(),
                email=self._email_input.text(),
                password=password,
            )
        )
