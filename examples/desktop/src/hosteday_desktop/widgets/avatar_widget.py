"""High-DPI circular avatar widget with async HTTP loading, hover zoom indicator, and lightbox preview."""

from __future__ import annotations

import asyncio

import httpx
from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def _render_circular_pixmap(source: QPixmap, size: int) -> QPixmap:
    """Crops and scales ``source`` into a crisp, antialiased circular ``QPixmap``."""
    scaled = source.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    x_off = max(0, (scaled.width() - size) // 2)
    y_off = max(0, (scaled.height() - size) // 2)
    cropped = scaled.copy(x_off, y_off, size, size)

    canvas = QPixmap(size, size)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    clip = QPainterPath()
    clip.addEllipse(QRectF(0, 0, size, size))
    painter.setClipPath(clip)
    painter.drawPixmap(0, 0, cropped)

    painter.setClipping(False)
    painter.setPen(QPen(QColor("#10B981"), 2.0))
    painter.drawEllipse(QRectF(1, 1, size - 2, size - 2))
    painter.end()
    return canvas


def _render_monogram_pixmap(letter: str, size: int) -> QPixmap:
    """Draws an emerald circular fallback monogram when no avatar photo is loaded."""
    canvas = QPixmap(size, size)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setBrush(QColor("#10B981"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(QRectF(0, 0, size, size))

    painter.setPen(QColor("#FFFFFF"))
    font = QFont("Inter", max(12, int(size * 0.38)), QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, letter[:1].upper() or "U")
    painter.end()
    return canvas


class AvatarLightboxDialog(QDialog):
    """Dark translucent overlay dialog displaying the user's avatar in high resolution."""

    def __init__(
        self,
        pixmap: QPixmap,
        *,
        title: str = "Profile Photo",
        close_text: str = "Close",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)

        if parent is not None and parent.window() is not None:
            self.setGeometry(parent.window().geometry())
        else:
            self.resize(840, 620)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._card = QFrame(self)
        self._card.setStyleSheet(
            "QFrame { background-color: #1A1D21; border: 1px solid #2E343D; border-radius: 18px; }"
        )
        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(24, 20, 24, 22)
        card_layout.setSpacing(16)

        header = QHBoxLayout()
        title_lbl = QLabel(title, self._card)
        title_lbl.setStyleSheet("color: #F4F4F5; font-size: 16px; font-weight: 700; border: none;")
        close_btn = QPushButton(f"✕  {close_text}", self._card)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(
            "QPushButton { background-color: #23272D; color: #F4F4F5; border: 1px solid #3F4652; "
            "border-radius: 8px; padding: 6px 14px; font-weight: 600; }"
            "QPushButton:hover { border-color: #10B981; color: #10B981; }"
        )
        close_btn.clicked.connect(self.accept)
        header.addWidget(title_lbl)
        header.addStretch(1)
        header.addWidget(close_btn)
        card_layout.addLayout(header)

        preview = QLabel(self._card)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview.setStyleSheet("border: none; background: transparent;")
        preview_size = 380
        scaled = pixmap.scaled(
            preview_size,
            preview_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        preview.setPixmap(scaled)
        card_layout.addWidget(preview, alignment=Qt.AlignmentFlag.AlignCenter)

        outer.addWidget(self._card)

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 175))
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if not self._card.geometry().contains(event.pos()):
            self.accept()
            return
        super().mousePressEvent(event)


class CircularAvatarWidget(QLabel):
    """High-DPI circular avatar with async HTTP image fetching and optional hover zoom + click."""

    clicked = Signal()

    def __init__(
        self,
        *,
        size: int = 84,
        clickable: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._size = size
        self._clickable = clickable
        self._hovered = False
        self._initial = "U"
        self._loaded_url: str | None = None
        self._raw_pixmap: QPixmap | None = None
        self._fetch_task: asyncio.Task[None] | None = None

        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setMouseTracking(True)
        self._redraw()

    @property
    def raw_pixmap(self) -> QPixmap | None:
        return self._raw_pixmap

    def set_user_avatar(self, *, display_name: str, photo_url: str | None, force: bool = False) -> None:
        """Sets the monogram fallback and asynchronously fetches ``photo_url`` if provided."""
        self._initial = (display_name.strip()[:1] or "U").upper()
        cleaned_url = (photo_url or "").strip() or None

        if not cleaned_url:
            self._loaded_url = None
            self._raw_pixmap = None
            self._redraw()
            return

        if not force and cleaned_url == self._loaded_url and self._raw_pixmap is not None:
            return

        self._loaded_url = cleaned_url
        self._redraw()
        if self._fetch_task is not None and not self._fetch_task.done():
            self._fetch_task.cancel()
        self._fetch_task = asyncio.create_task(self._fetch_image(cleaned_url))

    def set_pixmap_directly(self, pixmap: QPixmap) -> None:
        if not pixmap.isNull():
            self._raw_pixmap = pixmap
            self._redraw()

    async def _fetch_image(self, url: str) -> None:
        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                resp = await client.get(url)
                if resp.status_code != 200 or not resp.content:
                    return
                pix = QPixmap()
                if pix.loadFromData(resp.content) and not pix.isNull():
                    self._raw_pixmap = pix
                    self._redraw()
        except Exception:
            return

    def _redraw(self) -> None:
        base = (
            _render_circular_pixmap(self._raw_pixmap, self._size)
            if self._raw_pixmap is not None and not self._raw_pixmap.isNull()
            else _render_monogram_pixmap(self._initial, self._size)
        )
        if self._clickable and self._hovered:
            overlay = QPixmap(base)
            painter = QPainter(overlay)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            clip = QPainterPath()
            clip.addEllipse(QRectF(0, 0, self._size, self._size))
            painter.setClipPath(clip)
            painter.fillRect(0, 0, self._size, self._size, QColor(0, 0, 0, 105))
            painter.setPen(QColor("#FFFFFF"))
            font = QFont("Inter", max(14, int(self._size * 0.24)), QFont.Weight.Bold)
            painter.setFont(font)
            painter.drawText(QRectF(0, 0, self._size, self._size), Qt.AlignmentFlag.AlignCenter, "🔍")
            painter.end()
            self.setPixmap(overlay)
        else:
            self.setPixmap(base)

    def enterEvent(self, event: QEnterEvent) -> None:
        if self._clickable:
            self._hovered = True
            self._redraw()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        if self._clickable:
            self._hovered = False
            self._redraw()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._clickable and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)
