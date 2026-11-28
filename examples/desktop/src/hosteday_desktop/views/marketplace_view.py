"""Consumer Marketplace / Product Catalog view powered by ``Hosteday.client.index('/products')``."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from hosteday import Hosteday, HostedayException
from hosteday_desktop.i18n import tr
from hosteday_desktop.state.app_controller import AppController


class _ProductThumb(QLabel):
    """Loads a product thumbnail asynchronously with a clean fallback emblem."""

    def __init__(self, image_url: str | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(140)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setObjectName("InfoTile")
        self.setText("🛍")
        self.setStyleSheet("font-size: 32px; border-radius: 10px;")

        if image_url:
            asyncio.create_task(self._load(image_url))

    async def _load(self, url: str) -> None:
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                resp = await client.get(url)
                if resp.status_code != 200 or not resp.content:
                    return
                pix = QPixmap()
                if pix.loadFromData(resp.content) and not pix.isNull():
                    scaled = pix.scaled(
                        280,
                        140,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    self.setText("")
                    self.setPixmap(scaled)
        except Exception:
            return


class _ProductDetailDialog(QDialog):
    """Clean consumer dialog displaying full product information."""

    def __init__(self, product: dict[str, Any], *, lang: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(str(product.get("name") or product.get("title") or ""))
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)

        name = str(product.get("name") or product.get("title") or "—")
        title = QLabel(name, self)
        title.setObjectName("PageTitle")
        title.setWordWrap(True)
        layout.addWidget(title)

        price_raw = product.get("price")
        price_text = _format_price(price_raw, lang)
        price_lbl = QLabel(price_text, self)
        price_lbl.setObjectName("ProductPrice")
        layout.addWidget(price_lbl)

        desc = str(product.get("description") or "").strip() or tr(lang, "market_no_desc")
        desc_lbl = QLabel(desc, self)
        desc_lbl.setObjectName("MutedText")
        desc_lbl.setWordWrap(True)
        layout.addWidget(desc_lbl)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton(tr(lang, "market_close"), self)
        close_btn.setObjectName("PrimaryButton")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)


def _format_price(raw: Any, lang: str) -> str:
    if raw is None or str(raw).strip() == "":
        return tr(lang, "market_price_tbd")
    try:
        val = float(raw)
        return f"${val:,.0f}" if val.is_integer() else f"${val:,.2f}"
    except (TypeError, ValueError):
        return str(raw)


def _resolve_product_image(product: dict[str, Any]) -> str | None:
    for key in ("image_url", "photo_url", "thumbnail", "image", "photo"):
        val = product.get(key)
        if isinstance(val, str) and val.strip():
            cleaned = val.strip()
            if cleaned.startswith(("http://", "https://")):
                return cleaned
            if Hosteday.is_initialized:
                try:
                    return Hosteday.client.storage_url(cleaned)
                except Exception:
                    return None
    return None


class MarketplaceView(QWidget):
    """Product catalog grid with search, filter chips, pagination, and detail modal."""

    PRODUCTS_PATH = "/products"

    def __init__(self, controller: AppController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._products: list[dict[str, Any]] = []
        self._current_page = 1
        self._last_page = 1
        self._active_filter = "all"
        self._initialized = False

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

        self._refresh_btn = QPushButton("", self)
        self._refresh_btn.setObjectName("IconButton")
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(lambda: asyncio.create_task(self.load_products(page=1)))
        header.addWidget(self._refresh_btn)
        root.addLayout(header)

        # Search + Filter Chips bar
        bar = QHBoxLayout()
        bar.setSpacing(10)
        self._search_input = QLineEdit(self)
        self._search_input.returnPressed.connect(
            lambda: asyncio.create_task(self.load_products(page=1))
        )
        bar.addWidget(self._search_input, 1)

        self._filter_buttons: dict[str, QPushButton] = {}
        for key in ("all", "available", "featured"):
            btn = QPushButton("", self)
            btn.setObjectName("FilterChip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, k=key: self._select_filter(k))
            self._filter_buttons[key] = btn
            bar.addWidget(btn)
        root.addLayout(bar)

        # Scrollable Cards Grid
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        root.addWidget(scroll, 1)

        self._grid_container = QWidget(scroll)
        scroll.setWidget(self._grid_container)
        self._grid_outer = QVBoxLayout(self._grid_container)
        self._grid_outer.setContentsMargins(0, 4, 0, 12)
        self._grid_outer.setSpacing(14)

        self._status_label = QLabel("", self._grid_container)
        self._status_label.setObjectName("MutedText")
        self._status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._grid_outer.addWidget(self._status_label)

        self._grid_layout = QGridLayout()
        self._grid_layout.setSpacing(16)
        self._grid_outer.addLayout(self._grid_layout)
        self._grid_outer.addStretch(1)

        # Pagination Footer
        pager = QHBoxLayout()
        self._prev_btn = QPushButton("", self)
        self._prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._prev_btn.clicked.connect(
            lambda: asyncio.create_task(self.load_products(page=max(1, self._current_page - 1)))
        )
        self._page_label = QLabel("", self)
        self._page_label.setObjectName("MutedText")
        self._next_btn = QPushButton("", self)
        self._next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._next_btn.clicked.connect(
            lambda: asyncio.create_task(
                self.load_products(page=min(self._last_page, self._current_page + 1))
            )
        )
        pager.addStretch(1)
        pager.addWidget(self._prev_btn)
        pager.addSpacing(12)
        pager.addWidget(self._page_label)
        pager.addSpacing(12)
        pager.addWidget(self._next_btn)
        pager.addStretch(1)
        root.addLayout(pager)

        self._controller.language_changed.connect(self._apply_language)
        self._apply_language(self._controller.language)
        self._update_filter_styles()

    def ensure_started(self) -> None:
        if self._initialized or not Hosteday.is_initialized:
            return
        self._initialized = True
        asyncio.create_task(self.load_products(page=1))

    def _apply_language(self, lang: str) -> None:
        self._title.setText(tr(lang, "market_title"))
        self._subtitle.setText(tr(lang, "market_subtitle"))
        self._refresh_btn.setText(tr(lang, "market_refresh"))
        self._search_input.setPlaceholderText(tr(lang, "market_search_placeholder"))
        self._filter_buttons["all"].setText(tr(lang, "market_filter_all"))
        self._filter_buttons["available"].setText(tr(lang, "market_filter_available"))
        self._filter_buttons["featured"].setText(tr(lang, "market_filter_featured"))
        self._prev_btn.setText(tr(lang, "market_prev_page"))
        self._next_btn.setText(tr(lang, "market_next_page"))
        self._render_products()

    def _select_filter(self, key: str) -> None:
        self._active_filter = key
        self._update_filter_styles()
        asyncio.create_task(self.load_products(page=1))

    def _update_filter_styles(self) -> None:
        for key, btn in self._filter_buttons.items():
            btn.setProperty("active", "true" if key == self._active_filter else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    async def load_products(self, *, page: int = 1) -> None:
        if not Hosteday.is_initialized:
            return
        lang = self._controller.language
        self._status_label.setText(tr(lang, "market_loading"))
        self._status_label.setVisible(True)

        search_text = self._search_input.text().strip() or None
        filters: dict[str, Any] | None = None
        if self._active_filter == "available":
            filters = {"status": "active"}
        elif self._active_filter == "featured":
            filters = {"featured": 1}

        try:
            result = await Hosteday.client.index(
                self.PRODUCTS_PATH,
                page=page,
                search=search_text,
                filters=filters,
                query_parameters={"per_page": 9},
                with_auth=Hosteday.auth.current_user is not None,
            )
            self._products = list(result.items)
            self._current_page = max(1, result.current_page)
            self._last_page = max(1, result.last_page or 1)
            self._render_products()
        except HostedayException:
            # Fallback if filter column is not present on server schema
            if filters is not None:
                try:
                    result = await Hosteday.client.index(
                        self.PRODUCTS_PATH,
                        page=page,
                        search=search_text,
                        query_parameters={"per_page": 9},
                        with_auth=Hosteday.auth.current_user is not None,
                    )
                    self._products = list(result.items)
                    self._current_page = max(1, result.current_page)
                    self._last_page = max(1, result.last_page or 1)
                    self._render_products()
                    return
                except HostedayException:
                    pass
            self._products = []
            self._render_products(error=True)

    def _clear_grid(self) -> None:
        while self._grid_layout.count():
            item = self._grid_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _render_products(self, *, error: bool = False) -> None:
        lang = self._controller.language
        self._clear_grid()

        self._page_label.setText(
            tr(lang, "market_page_info", current=self._current_page, total=self._last_page)
        )
        self._prev_btn.setEnabled(self._current_page > 1)
        self._next_btn.setEnabled(self._current_page < self._last_page)

        if error:
            self._status_label.setText(tr(lang, "market_load_error"))
            self._status_label.setVisible(True)
            return

        if not self._products:
            self._status_label.setText(tr(lang, "market_empty"))
            self._status_label.setVisible(True)
            return

        self._status_label.setVisible(False)
        columns = 3
        for idx, product in enumerate(self._products):
            card = self._build_product_card(product, lang)
            self._grid_layout.addWidget(card, idx // columns, idx % columns)

        for col in range(columns):
            self._grid_layout.setColumnStretch(col, 1)

    def _build_product_card(self, product: dict[str, Any], lang: str) -> QFrame:
        card = QFrame(self._grid_container)
        card.setObjectName("ProductCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        thumb = _ProductThumb(_resolve_product_image(product), card)
        layout.addWidget(thumb)

        name = str(product.get("name") or product.get("title") or "—")
        name_lbl = QLabel(name, card)
        name_lbl.setObjectName("SectionTitle")
        name_lbl.setWordWrap(True)
        layout.addWidget(name_lbl)

        desc_raw = str(product.get("description") or "").strip()
        if len(desc_raw) > 80:
            desc_raw = f"{desc_raw[:77]}..."
        desc_lbl = QLabel(desc_raw or tr(lang, "market_no_desc"), card)
        desc_lbl.setObjectName("MutedText")
        desc_lbl.setWordWrap(True)
        layout.addWidget(desc_lbl)

        layout.addStretch(1)

        bottom = QHBoxLayout()
        price_lbl = QLabel(_format_price(product.get("price"), lang), card)
        price_lbl.setObjectName("ProductPrice")
        bottom.addWidget(price_lbl)
        bottom.addStretch(1)

        details_btn = QPushButton(tr(lang, "market_view_details"), card)
        details_btn.setObjectName("PrimaryButton")
        details_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        details_btn.clicked.connect(
            lambda _checked=False, p=dict(product): self._open_details(p)
        )
        bottom.addWidget(details_btn)
        layout.addLayout(bottom)
        return card

    def _open_details(self, product: dict[str, Any]) -> None:
        dlg = _ProductDetailDialog(product, lang=self._controller.language, parent=self)
        dlg.exec()
