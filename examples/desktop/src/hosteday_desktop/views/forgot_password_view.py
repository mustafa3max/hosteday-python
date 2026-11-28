"""Consumer-grade password recovery view with full Arabic/English i18n."""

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


class ForgotPasswordView(QWidget):
    """Requests a password reset email via HosteDay."""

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
        layout.setSpacing(14)

        self._title = QLabel("", card)
        self._title.setObjectName("PageTitle")
        self._subtitle = QLabel("", card)
        self._subtitle.setObjectName("MutedText")
        self._subtitle.setWordWrap(True)

        self._email_lbl = QLabel("", card)
        self._email_lbl.setObjectName("FieldLabel")
        self._email_input = QLineEdit(card)
        self._email_input.returnPressed.connect(self._handle_submit)

        self._submit_btn = QPushButton("", card)
        self._submit_btn.setObjectName("PrimaryButton")
        self._submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._submit_btn.clicked.connect(self._handle_submit)

        footer = QHBoxLayout()
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._back_btn = QPushButton("", card)
        self._back_btn.setObjectName("GhostButton")
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.clicked.connect(self.navigate_login.emit)
        footer.addWidget(self._back_btn)

        layout.addWidget(self._title)
        layout.addWidget(self._subtitle)
        layout.addSpacing(4)
        layout.addWidget(self._email_lbl)
        layout.addWidget(self._email_input)
        layout.addWidget(self._submit_btn)
        layout.addLayout(footer)

        outer.addWidget(card)
        self._controller.busy_changed.connect(self._on_busy_changed)
        self._controller.language_changed.connect(self._apply_language)
        self._apply_language(self._controller.language)

    def _apply_language(self, lang: str) -> None:
        self._title.setText(tr(lang, "forgot_title"))
        self._subtitle.setText(tr(lang, "forgot_subtitle"))
        self._email_lbl.setText(tr(lang, "email_label"))
        self._email_input.setPlaceholderText(tr(lang, "email_placeholder"))
        self._submit_btn.setText(tr(lang, "sending_btn" if self._is_busy else "send_reset_btn"))
        self._back_btn.setText(tr(lang, "back_to_login"))

    def _on_busy_changed(self, busy: bool) -> None:
        self._is_busy = busy
        self._submit_btn.setDisabled(busy)
        self._submit_btn.setText(
            tr(self._controller.language, "sending_btn" if busy else "send_reset_btn")
        )

    def _handle_submit(self) -> None:
        email = self._email_input.text().strip()
        asyncio.create_task(self._controller.send_password_reset(email=email))
