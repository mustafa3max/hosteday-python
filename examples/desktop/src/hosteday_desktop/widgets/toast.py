"""Auto-dismissing inline toast banner for success, error, and info notifications."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget


class ToastBanner(QFrame):
    """Non-blocking notification banner displayed at the top of the workspace."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ToastInfo")
        self.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 12, 10)
        layout.setSpacing(10)

        self._message_label = QLabel("", self)
        self._message_label.setWordWrap(True)
        layout.addWidget(self._message_label, 1)

        close_btn = QPushButton("✕", self)
        close_btn.setObjectName("GhostButton")
        close_btn.setFixedSize(26, 26)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.hide)
        layout.addWidget(close_btn)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_toast(self, level: str, message: str, *, duration_ms: int = 4500) -> None:
        """Displays a styled toast message and schedules automatic dismissal."""
        normalized = level.strip().lower()
        if normalized == "success":
            self.setObjectName("ToastSuccess")
            prefix = "✓  "
        elif normalized == "error":
            self.setObjectName("ToastError")
            prefix = "⚠  "
        else:
            self.setObjectName("ToastInfo")
            prefix = "ℹ  "

        self._message_label.setText(f"{prefix}{message}")
        self.style().unpolish(self)
        self.style().polish(self)
        self.setVisible(True)
        self._timer.start(duration_ms)
