"""Clean consumer Notifications center displaying live alerts as readable cards."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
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


class NotificationsView(QWidget):
    """Consumer notification feed with clean cards and Clear All action."""

    def __init__(self, controller: AppController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(14)

        # Header
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self._title = QLabel("", self)
        self._title.setObjectName("PageTitle")
        self._subtitle = QLabel("", self)
        self._subtitle.setObjectName("MutedText")
        title_col.addWidget(self._title)
        title_col.addWidget(self._subtitle)
        header.addLayout(title_col)
        header.addStretch(1)

        self._clear_btn = QPushButton("", self)
        self._clear_btn.setObjectName("IconButton")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.clicked.connect(self._controller.clear_notifications)
        header.addWidget(self._clear_btn)
        root.addLayout(header)

        # Scrollable feed
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        root.addWidget(scroll, 1)

        self._feed_container = QWidget(scroll)
        scroll.setWidget(self._feed_container)
        self._feed_layout = QVBoxLayout(self._feed_container)
        self._feed_layout.setContentsMargins(0, 4, 0, 16)
        self._feed_layout.setSpacing(12)

        # Empty state card
        self._empty_card = QFrame(self._feed_container)
        self._empty_card.setObjectName("DashboardCard")
        empty_layout = QVBoxLayout(self._empty_card)
        empty_layout.setContentsMargins(28, 36, 28, 36)
        empty_layout.setSpacing(8)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_icon = QLabel("🔔", self._empty_card)
        empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_icon.setStyleSheet("font-size: 32px;")
        self._empty_title = QLabel("", self._empty_card)
        self._empty_title.setObjectName("SectionTitle")
        self._empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_body = QLabel("", self._empty_card)
        self._empty_body.setObjectName("MutedText")
        self._empty_body.setWordWrap(True)
        self._empty_body.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_layout.addWidget(empty_icon)
        empty_layout.addWidget(self._empty_title)
        empty_layout.addWidget(self._empty_body)
        self._feed_layout.addWidget(self._empty_card)

        self._cards_holder = QVBoxLayout()
        self._cards_holder.setSpacing(10)
        self._feed_layout.addLayout(self._cards_holder)
        self._feed_layout.addStretch(1)

        controller.notification_recorded.connect(self._on_notification_recorded)
        controller.notifications_cleared.connect(self._rebuild_cards)
        controller.language_changed.connect(self._apply_language)

        self._apply_language(controller.language)
        self._rebuild_cards()

    def _apply_language(self, lang: str) -> None:
        self._title.setText(tr(lang, "notif_title"))
        self._subtitle.setText(tr(lang, "notif_subtitle"))
        self._clear_btn.setText(tr(lang, "notif_clear_all"))
        self._empty_title.setText(tr(lang, "notif_empty_title"))
        self._empty_body.setText(tr(lang, "notif_empty_body"))

    def _on_notification_recorded(self, item: dict[str, Any]) -> None:
        self._empty_card.setVisible(False)
        card = self._build_card(item)
        self._cards_holder.insertWidget(0, card)

    def _rebuild_cards(self) -> None:
        while self._cards_holder.count():
            child = self._cards_holder.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.deleteLater()

        history = self._controller.notifications_history
        self._empty_card.setVisible(len(history) == 0)
        for item in history:
            self._cards_holder.addWidget(self._build_card(item))

    def _build_card(self, item: dict[str, Any]) -> QFrame:
        card = QFrame(self._feed_container)
        card.setObjectName("NotifCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(6)

        top = QHBoxLayout()
        title_lbl = QLabel(str(item.get("title") or ""), card)
        title_lbl.setObjectName("SectionTitle")
        title_lbl.setWordWrap(True)
        time_lbl = QLabel(str(item.get("received_at") or ""), card)
        time_lbl.setObjectName("MutedText")
        top.addWidget(title_lbl, 1)
        top.addWidget(time_lbl)
        layout.addLayout(top)

        body_text = str(item.get("body") or "").strip()
        if body_text:
            body_lbl = QLabel(body_text, card)
            body_lbl.setObjectName("MutedText")
            body_lbl.setWordWrap(True)
            layout.addWidget(body_lbl)

        return card
