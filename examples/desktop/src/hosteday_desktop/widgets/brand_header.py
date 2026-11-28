"""Top navigation header showing HosteDay logo, connection status, language switcher, and theme toggle."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from hosteday_desktop.i18n import tr
from hosteday_desktop.theme.palette import ThemeMode


class _LogoBadge(QLabel):
    """Renders ``assets/logo.png`` scaled crisply, or draws a vector-style HosteDay emerald emblem."""

    def __init__(self, logo_path: Path, size: int = 38, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

        pixmap = QPixmap(str(logo_path)) if logo_path.exists() else QPixmap()
        if not pixmap.isNull():
            scaled = pixmap.scaled(
                size,
                size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.setPixmap(scaled)
        else:
            self.setPixmap(self._render_fallback_emblem(size))

    @staticmethod
    def _render_fallback_emblem(size: int) -> QPixmap:
        canvas = QPixmap(size, size)
        canvas.fill(Qt.GlobalColor.transparent)

        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        gradient = QLinearGradient(0, 0, size, size)
        gradient.setColorAt(0.0, QColor("#10B981"))
        gradient.setColorAt(1.0, QColor("#047857"))

        painter.setBrush(gradient)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), 10.0, 10.0)

        painter.setPen(QColor("#FFFFFF"))
        font = QFont("Inter", int(size * 0.45), QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, "H")
        painter.end()
        return canvas


class BrandHeader(QFrame):
    """Persistent top bar displaying logo, brand title, connection indicator, language, and theme switcher."""

    theme_toggle_requested = Signal()
    language_toggle_requested = Signal()
    connectivity_check_requested = Signal()

    def __init__(self, *, logo_path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BrandHeader")
        self.setFixedHeight(64)
        self._lang = "ar"
        self._is_online = True
        self._theme_mode = ThemeMode.DARK

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 10, 20, 10)
        layout.setSpacing(12)

        self._logo = _LogoBadge(logo_path=logo_path, size=38, parent=self)
        layout.addWidget(self._logo)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(1)

        self._title_label = QLabel("", self)
        self._title_label.setObjectName("BrandTitle")
        self._subtitle_label = QLabel("", self)
        self._subtitle_label.setObjectName("BrandSubtitle")

        title_col.addWidget(self._title_label)
        title_col.addWidget(self._subtitle_label)
        layout.addLayout(title_col)
        layout.addStretch(1)

        self._status_badge = QLabel("", self)
        self._status_badge.setObjectName("StatusOnline")
        self._status_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self._status_badge.mousePressEvent = self._on_status_clicked  # type: ignore[method-assign]
        layout.addWidget(self._status_badge)

        self._lang_button = QPushButton("EN", self)
        self._lang_button.setObjectName("IconButton")
        self._lang_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lang_button.clicked.connect(self.language_toggle_requested.emit)
        layout.addWidget(self._lang_button)

        self._theme_button = QPushButton("", self)
        self._theme_button.setObjectName("IconButton")
        self._theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_button.clicked.connect(self.theme_toggle_requested.emit)
        layout.addWidget(self._theme_button)

        self.set_language("ar")

    def _on_status_clicked(self, _event: object) -> None:
        self.connectivity_check_requested.emit()

    def set_language(self, lang: str) -> None:
        self._lang = lang
        self._title_label.setText(tr(lang, "brand_title"))
        self._subtitle_label.setText(tr(lang, "brand_subtitle"))
        self._status_badge.setToolTip(tr(lang, "status_tooltip"))
        self._lang_button.setText(tr(lang, "lang_switch_btn"))
        self.set_online(self._is_online)
        self.set_theme_mode(self._theme_mode)

    def set_online(self, is_online: bool) -> None:
        self._is_online = is_online
        if is_online:
            self._status_badge.setText(tr(self._lang, "status_connected"))
            self._status_badge.setObjectName("StatusOnline")
        else:
            self._status_badge.setText(tr(self._lang, "status_offline"))
            self._status_badge.setObjectName("StatusOffline")
        self._status_badge.style().unpolish(self._status_badge)
        self._status_badge.style().polish(self._status_badge)

    def set_theme_mode(self, mode: ThemeMode) -> None:
        self._theme_mode = mode
        if mode is ThemeMode.DARK:
            self._theme_button.setText(tr(self._lang, "theme_to_light"))
        else:
            self._theme_button.setText(tr(self._lang, "theme_to_dark"))
