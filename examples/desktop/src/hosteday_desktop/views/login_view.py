"""Consumer-grade sign-in view with full Arabic/English i18n."""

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


class LoginView(QWidget):
    """Centered authentication card for signing in with email and password."""

    navigate_register = Signal()
    navigate_forgot_password = Signal()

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
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(30, 30, 30, 30)
        card_layout.setSpacing(14)

        self._title = QLabel("", card)
        self._title.setObjectName("PageTitle")
        self._subtitle = QLabel("", card)
        self._subtitle.setObjectName("MutedText")
        self._subtitle.setWordWrap(True)

        card_layout.addWidget(self._title)
        card_layout.addWidget(self._subtitle)
        card_layout.addSpacing(6)

        self._email_label = QLabel("", card)
        self._email_label.setObjectName("FieldLabel")
        self._email_input = QLineEdit(card)

        self._pwd_label = QLabel("", card)
        self._pwd_label.setObjectName("FieldLabel")
        pwd_row = QHBoxLayout()
        pwd_row.setSpacing(8)
        self._password_input = QLineEdit(card)
        self._password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._password_input.returnPressed.connect(self._handle_submit)

        self._toggle_pwd_btn = QPushButton("", card)
        self._toggle_pwd_btn.setObjectName("IconButton")
        self._toggle_pwd_btn.setFixedWidth(72)
        self._toggle_pwd_btn.clicked.connect(self._toggle_password_visibility)
        pwd_row.addWidget(self._password_input, 1)
        pwd_row.addWidget(self._toggle_pwd_btn)

        forgot_row = QHBoxLayout()
        forgot_row.addStretch(1)
        self._forgot_btn = QPushButton("", card)
        self._forgot_btn.setObjectName("GhostButton")
        self._forgot_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._forgot_btn.clicked.connect(self.navigate_forgot_password.emit)
        forgot_row.addWidget(self._forgot_btn)

        self._submit_btn = QPushButton("", card)
        self._submit_btn.setObjectName("PrimaryButton")
        self._submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._submit_btn.clicked.connect(self._handle_submit)

        footer = QHBoxLayout()
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._footer_lbl = QLabel("", card)
        self._footer_lbl.setObjectName("MutedText")
        self._register_btn = QPushButton("", card)
        self._register_btn.setObjectName("GhostButton")
        self._register_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._register_btn.clicked.connect(self.navigate_register.emit)
        footer.addWidget(self._footer_lbl)
        footer.addWidget(self._register_btn)

        card_layout.addWidget(self._email_label)
        card_layout.addWidget(self._email_input)
        card_layout.addWidget(self._pwd_label)
        card_layout.addLayout(pwd_row)
        card_layout.addLayout(forgot_row)
        card_layout.addWidget(self._submit_btn)
        card_layout.addSpacing(4)
        card_layout.addLayout(footer)

        outer.addWidget(card)
        self._controller.busy_changed.connect(self._on_busy_changed)
        self._controller.language_changed.connect(self._apply_language)
        self._apply_language(self._controller.language)

    def _apply_language(self, lang: str) -> None:
        self._title.setText(tr(lang, "login_title"))
        self._subtitle.setText(tr(lang, "login_subtitle"))
        self._email_label.setText(tr(lang, "email_label"))
        self._email_input.setPlaceholderText(tr(lang, "email_placeholder"))
        self._pwd_label.setText(tr(lang, "password_label"))
        self._password_input.setPlaceholderText(tr(lang, "password_placeholder"))
        is_hidden = self._password_input.echoMode() == QLineEdit.EchoMode.Password
        self._toggle_pwd_btn.setText(tr(lang, "show_pwd" if is_hidden else "hide_pwd"))
        self._forgot_btn.setText(tr(lang, "forgot_password_link"))
        self._submit_btn.setText(tr(lang, "signing_in_btn" if self._is_busy else "sign_in_btn"))
        self._footer_lbl.setText(tr(lang, "no_account_prompt"))
        self._register_btn.setText(tr(lang, "create_account_link"))

    def _toggle_password_visibility(self) -> None:
        is_hidden = self._password_input.echoMode() == QLineEdit.EchoMode.Password
        self._password_input.setEchoMode(
            QLineEdit.EchoMode.Normal if is_hidden else QLineEdit.EchoMode.Password
        )
        self._toggle_pwd_btn.setText(
            tr(self._controller.language, "hide_pwd" if is_hidden else "show_pwd")
        )

    def _on_busy_changed(self, busy: bool) -> None:
        self._is_busy = busy
        self._submit_btn.setDisabled(busy)
        self._submit_btn.setText(
            tr(self._controller.language, "signing_in_btn" if busy else "sign_in_btn")
        )

    def _handle_submit(self) -> None:
        email = self._email_input.text().strip()
        password = self._password_input.text()
        asyncio.create_task(self._controller.sign_in(email=email, password=password))
