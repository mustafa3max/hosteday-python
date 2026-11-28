"""Consumer Live Auctions view backed by real HosteDay server data and realtime updates."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from hosteday import (
    Hosteday,
    HostedayChannelType,
    HostedayException,
    HostedayRealtimeEvent,
)
from hosteday_desktop.i18n import tr
from hosteday_desktop.state.app_controller import AppController


class LiveBiddingView(QWidget):
    """Live Auctions screen with instant bidding, countdown, participants by name, and clean bid feed."""

    AUCTIONS_PATH = "/auctions"
    AUCTION_BIDS_PATH = "/auction_bids"
    EVENT_AUCTION_BID_PLACED = "AuctionBidPlaced"
    EVENT_CLIENT_NEW_BID = "client-new-bid"
    PLATFORM_PYTHON = "python"

    def __init__(self, controller: AppController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller

        self._auctions: list[dict[str, Any]] = []
        self._active_auction: dict[str, Any] | None = None
        self._subscribed_presence_channel: str | None = None
        self._current_price: float = 0.0
        self._highest_bidder_name: str = "—"
        self._ends_at_utc: datetime | None = None
        self._presence_members: dict[str, dict[str, Any]] = {}
        self._activity_entries: list[tuple[str, str]] = []  # (time_str, display_text)
        self._initialized: bool = False
        self._bid_buttons: list[QPushButton] = []
        self._is_ws_connected: bool = False

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(14)

        # Header Row
        header = QHBoxLayout()
        self._page_title = QLabel("", self)
        self._page_title.setObjectName("PageTitle")
        header.addWidget(self._page_title)
        header.addStretch(1)

        self._auction_combo = QComboBox(self)
        self._auction_combo.setMinimumWidth(250)
        self._auction_combo.currentIndexChanged.connect(self._on_auction_selected)

        self._refresh_btn = QPushButton("", self)
        self._refresh_btn.setObjectName("IconButton")
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(lambda: asyncio.create_task(self.load_auctions()))

        self._ws_badge = QLabel("", self)
        self._ws_badge.setObjectName("StatusOffline")

        header.addWidget(self._auction_combo)
        header.addWidget(self._refresh_btn)
        header.addWidget(self._ws_badge)
        root.addLayout(header)

        # Hero Auction Summary Card
        hero_card = QFrame(self)
        hero_card.setObjectName("DashboardCard")
        hero_layout = QHBoxLayout(hero_card)
        hero_layout.setContentsMargins(24, 20, 24, 20)
        hero_layout.setSpacing(20)

        item_col = QVBoxLayout()
        item_col.setSpacing(6)
        self._auction_title = QLabel("", hero_card)
        self._auction_title.setObjectName("PageTitle")
        self._auction_title.setWordWrap(True)
        self._highest_bidder_label = QLabel("", hero_card)
        self._highest_bidder_label.setObjectName("MutedText")
        item_col.addWidget(self._auction_title)
        item_col.addWidget(self._highest_bidder_label)
        hero_layout.addLayout(item_col, 2)

        # Price Tile (HosteDay Emerald Accent)
        price_tile = QFrame(hero_card)
        price_tile.setObjectName("AccentTile")
        p_layout = QVBoxLayout(price_tile)
        p_layout.setContentsMargins(20, 14, 20, 14)
        self._price_lbl = QLabel("", price_tile)
        self._price_lbl.setObjectName("FieldLabel")
        self._price_value = QLabel("—", price_tile)
        self._price_value.setObjectName("PriceLabel")
        p_layout.addWidget(self._price_lbl)
        p_layout.addWidget(self._price_value)
        hero_layout.addWidget(price_tile)

        # Countdown Tile
        timer_tile = QFrame(hero_card)
        timer_tile.setObjectName("InfoTile")
        tm_layout = QVBoxLayout(timer_tile)
        tm_layout.setContentsMargins(20, 14, 20, 14)
        self._timer_lbl = QLabel("", timer_tile)
        self._timer_lbl.setObjectName("FieldLabel")
        self._timer_value = QLabel("--:--", timer_tile)
        self._timer_value.setStyleSheet("font-size: 26px; font-weight: 700;")
        tm_layout.addWidget(self._timer_lbl)
        tm_layout.addWidget(self._timer_value)
        hero_layout.addWidget(timer_tile)

        root.addWidget(hero_card)

        # Quick Bid & Custom Bid Card
        bid_card = QFrame(self)
        bid_card.setObjectName("DashboardCard")
        b_layout = QHBoxLayout(bid_card)
        b_layout.setContentsMargins(18, 14, 18, 14)
        b_layout.setSpacing(10)

        for inc in (50.0, 100.0, 250.0):
            btn = QPushButton(f"+${int(inc)}", bid_card)
            btn.setObjectName("PrimaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setEnabled(False)
            btn.clicked.connect(
                lambda _checked=False, step=inc: asyncio.create_task(self.place_bid(increment=step))
            )
            self._bid_buttons.append(btn)
            b_layout.addWidget(btn)

        self._custom_bid_input = QLineEdit(bid_card)
        self._custom_bid_input.setEnabled(False)
        self._custom_bid_input.returnPressed.connect(self._handle_custom_bid)
        self._custom_bid_btn = QPushButton("", bid_card)
        self._custom_bid_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._custom_bid_btn.setEnabled(False)
        self._custom_bid_btn.clicked.connect(self._handle_custom_bid)
        self._bid_buttons.append(self._custom_bid_btn)

        b_layout.addWidget(self._custom_bid_input, 1)
        b_layout.addWidget(self._custom_bid_btn)
        root.addWidget(bid_card)

        # Bottom Splitter: Active Participants + Recent Bids Feed
        splitter = QSplitter(Qt.Orientation.Horizontal, self)

        bidders_card = QFrame(splitter)
        bidders_card.setObjectName("DashboardCard")
        bd_layout = QVBoxLayout(bidders_card)
        bd_layout.setContentsMargins(16, 16, 16, 16)
        bd_layout.setSpacing(10)
        self._bidders_title = QLabel("", bidders_card)
        self._bidders_title.setObjectName("SectionTitle")
        self._bidders_list = QListWidget(bidders_card)
        bd_layout.addWidget(self._bidders_title)
        bd_layout.addWidget(self._bidders_list, 1)

        activity_card = QFrame(splitter)
        activity_card.setObjectName("DashboardCard")
        ac_layout = QVBoxLayout(activity_card)
        ac_layout.setContentsMargins(16, 16, 16, 16)
        ac_layout.setSpacing(10)
        self._activity_title = QLabel("", activity_card)
        self._activity_title.setObjectName("SectionTitle")
        self._activity_list = QListWidget(activity_card)
        ac_layout.addWidget(self._activity_title)
        ac_layout.addWidget(self._activity_list, 1)

        splitter.addWidget(bidders_card)
        splitter.addWidget(activity_card)
        splitter.setSizes([320, 600])
        root.addWidget(splitter, 1)

        # Live countdown timer calculated strictly from auction `ends_at`
        self._countdown = QTimer(self)
        self._countdown.timeout.connect(self._tick_countdown)
        self._countdown.start(1000)

        self._controller.realtime_state_changed.connect(self._on_realtime_state_changed)
        self._controller.language_changed.connect(self._apply_language)
        self._apply_language(self._controller.language)

    def _apply_language(self, lang: str) -> None:
        self._page_title.setText(tr(lang, "auctions_title"))
        self._refresh_btn.setText(tr(lang, "auctions_refresh"))
        self._price_lbl.setText(tr(lang, "auctions_highest_price"))
        self._timer_lbl.setText(tr(lang, "auctions_time_left"))
        self._custom_bid_input.setPlaceholderText(tr(lang, "auctions_custom_bid_placeholder"))
        self._custom_bid_btn.setText(tr(lang, "auctions_place_bid_btn"))
        self._activity_title.setText(tr(lang, "auctions_activity_title"))
        self._highest_bidder_label.setText(
            tr(lang, "auctions_highest_bidder", name=self._highest_bidder_name)
        )
        if self._active_auction is None and not self._auctions:
            self._auction_title.setText(
                tr(lang, "auctions_loading" if not self._initialized else "auctions_empty")
            )
        self._on_realtime_state_changed(self._is_ws_connected, "")
        self._render_bidders()
        self._render_activity()

    def ensure_started(self) -> None:
        """Triggers initial load of real auctions from server."""
        if self._initialized or not Hosteday.is_initialized:
            return
        self._initialized = True
        self._on_realtime_state_changed(
            Hosteday.realtime.is_connected,
            Hosteday.realtime.socket_id or "",
        )
        asyncio.create_task(self.load_auctions())

    def _set_bidding_enabled(self, enabled: bool) -> None:
        self._custom_bid_input.setEnabled(enabled)
        for btn in self._bid_buttons:
            btn.setEnabled(enabled)

    def _on_realtime_state_changed(self, connected: bool, _socket_id: str) -> None:
        self._is_ws_connected = connected
        lang = self._controller.language
        if connected:
            self._ws_badge.setText(tr(lang, "auctions_status_live"))
            self._ws_badge.setObjectName("StatusOnline")
        else:
            self._ws_badge.setText(tr(lang, "auctions_status_paused"))
            self._ws_badge.setObjectName("StatusOffline")
        self._ws_badge.style().unpolish(self._ws_badge)
        self._ws_badge.style().polish(self._ws_badge)

    def _tick_countdown(self) -> None:
        if self._ends_at_utc is None:
            self._timer_value.setText("--:--")
            return
        delta = int((self._ends_at_utc - datetime.now(timezone.utc)).total_seconds())
        if delta <= 0:
            self._timer_value.setText(tr(self._controller.language, "auctions_ended"))
            return
        hours, rem = divmod(delta, 3600)
        mins, secs = divmod(rem, 60)
        if hours > 0:
            self._timer_value.setText(f"{hours:02d}:{mins:02d}:{secs:02d}")
        else:
            self._timer_value.setText(f"{mins:02d}:{secs:02d}")

    def _append_activity(self, message: str) -> None:
        ts = datetime.now().strftime("%H:%M")
        self._activity_entries.insert(0, (ts, message))
        if len(self._activity_entries) > 50:
            self._activity_entries.pop()
        self._render_activity()

    def _render_activity(self) -> None:
        self._activity_list.clear()
        if not self._activity_entries:
            self._activity_list.addItem(tr(self._controller.language, "auctions_activity_empty"))
            return
        for ts, msg in self._activity_entries:
            self._activity_list.addItem(f"{msg}   ·   {ts}")

    def _format_price(self, amount: float) -> str:
        return f"${amount:,.0f}" if amount.is_integer() else f"${amount:,.2f}"

    def _update_price_ui(self, amount: float, bidder_name: str | None = None) -> None:
        self._current_price = amount
        self._price_value.setText(self._format_price(amount))
        if bidder_name:
            self._highest_bidder_name = bidder_name
            self._highest_bidder_label.setText(
                tr(self._controller.language, "auctions_highest_bidder", name=bidder_name)
            )

    @staticmethod
    def _parse_iso_utc(raw: Any) -> datetime | None:
        if not raw:
            return None
        text = str(raw).strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = f"{text[:-1]}+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)

    @staticmethod
    def _to_float(value: Any, default: float = 0.0) -> float:
        if value is None:
            return default
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    async def load_auctions(self) -> None:
        """Fetches real auctions via standard ``Hosteday.client.index('/auctions')``."""
        if not Hosteday.is_initialized:
            return
        lang = self._controller.language
        self._auction_title.setText(tr(lang, "auctions_loading"))
        self._set_bidding_enabled(False)

        try:
            page = await Hosteday.client.index(
                self.AUCTIONS_PATH,
                with_auth=Hosteday.auth.current_user is not None,
            )
            items = list(page.items)

            valid_items = [
                item
                for item in items
                if str(item.get("id", "")).strip() not in {"", "0"}
            ]
            self._auctions = sorted(
                valid_items,
                key=lambda x: int(str(x["id"])) if str(x["id"]).isdigit() else 999999,
            )

            self._auction_combo.blockSignals(True)
            self._auction_combo.clear()
            for item in self._auctions:
                label = str(item.get("title") or f"Auction #{item.get('id')}")
                self._auction_combo.addItem(label, item)
            self._auction_combo.blockSignals(False)

            if not self._auctions:
                self._active_auction = None
                self._ends_at_utc = None
                self._auction_title.setText(tr(lang, "auctions_empty"))
                self._highest_bidder_name = "—"
                self._highest_bidder_label.setText(
                    tr(lang, "auctions_highest_bidder", name="—")
                )
                self._price_value.setText("—")
                self._timer_value.setText("--:--")
                self._set_bidding_enabled(False)
                return

            current_id = str(self._active_auction.get("id")) if self._active_auction else None
            selected = next(
                (a for a in self._auctions if str(a.get("id")) == current_id),
                self._auctions[0],
            )
            await self._select_auction(selected)
        except HostedayException as exc:
            self._active_auction = None
            self._auction_title.setText(tr(lang, "auctions_load_error"))
            self._set_bidding_enabled(False)
            self._controller.toast_requested.emit("error", exc.display_message)

    def _on_auction_selected(self, index: int) -> None:
        if index < 0 or index >= len(self._auctions):
            return
        asyncio.create_task(self._select_auction(self._auctions[index]))

    async def _select_auction(self, auction: dict[str, Any]) -> None:
        auction_id = str(auction["id"]).strip()
        room_name = f"auction.{auction_id}"

        if (
            self._subscribed_presence_channel
            and self._subscribed_presence_channel != room_name
            and Hosteday.is_initialized
        ):
            await Hosteday.realtime.unsubscribe(
                self._subscribed_presence_channel,
                channel_type=HostedayChannelType.PRESENCE,
            )
            self._subscribed_presence_channel = None
            await asyncio.sleep(0.1)

        self._active_auction = dict(auction)
        self._presence_members.clear()
        self._activity_entries.clear()
        self._render_bidders()
        self._render_activity()

        title = str(auction.get("title") or f"Auction #{auction_id}")
        starting_price = self._to_float(auction.get("starting_price"), 0.0)
        current_price = max(self._to_float(auction.get("current_price"), starting_price), starting_price)
        winner_name = str(auction.get("winner_name") or "—")

        self._auction_title.setText(title)
        self._ends_at_utc = self._parse_iso_utc(auction.get("ends_at"))
        self._tick_countdown()
        self._update_price_ui(current_price, winner_name)
        self._set_bidding_enabled(True)

        await self._subscribe_to_auction_room(room_name)
        await self._load_auction_bids(auction_id, baseline_price=current_price)

    async def _load_auction_bids(self, auction_id: str, *, baseline_price: float) -> None:
        """Loads real bid history via standard ``Hosteday.client.index('/auction_bids')``."""
        try:
            page = await Hosteday.client.index(
                self.AUCTION_BIDS_PATH,
                filters={"auction_id": auction_id},
                query_parameters={"sort": "-id"},
                with_auth=Hosteday.auth.current_user is not None,
            )
            rows = list(page.items)

            if not self._active_auction or str(self._active_auction.get("id")) != auction_id:
                return

            parsed = sorted(
                rows,
                key=lambda r: (
                    self._to_float(r.get("amount"), 0.0),
                    int(str(r["id"])) if str(r.get("id", "")).isdigit() else 0,
                ),
                reverse=True,
            )

            max_amount = baseline_price
            top_bidder: str | None = None
            lang = self._controller.language
            for row in reversed(parsed[:20]):
                amt = self._to_float(row.get("amount"), 0.0)
                bidder = str(row.get("bidder_name") or "—")
                self._append_activity(
                    tr(lang, "auctions_bid_row", bidder=bidder, amount=self._format_price(amt))
                )
                if amt >= max_amount:
                    max_amount = amt
                    top_bidder = bidder

            if max_amount > self._current_price or top_bidder:
                self._update_price_ui(max_amount, top_bidder)
        except HostedayException:
            pass

    async def _subscribe_to_auction_room(self, room_name: str) -> None:
        """Subscribes silently to ``presence-auction.{id}`` in the background."""
        if not Hosteday.is_initialized or not Hosteday.config.has_realtime:
            return
        try:
            if not Hosteday.realtime.is_connected:
                await Hosteday.connect_realtime()

            self._subscribed_presence_channel = room_name

            await Hosteday.realtime.listen_presence(
                channel=room_name,
                event=room_name,
                on_event=self._on_bid_event,
            )
            await Hosteday.realtime.listen_presence(
                channel=room_name,
                event=self.EVENT_AUCTION_BID_PLACED,
                on_event=self._on_bid_event,
            )
            await Hosteday.realtime.listen_presence(
                channel=room_name,
                event=self.EVENT_CLIENT_NEW_BID,
                on_event=self._on_bid_event,
            )
            await Hosteday.realtime.listen_presence_members_list(
                channel=room_name,
                on_event=self._on_presence_here,
            )
            await Hosteday.realtime.listen_presence_member_added(
                channel=room_name,
                on_event=self._on_presence_added,
            )
            await Hosteday.realtime.listen_presence_member_removed(
                channel=room_name,
                on_event=self._on_presence_removed,
            )
        except (HostedayException, ValueError):
            pass

    @staticmethod
    def _unwrap_bid_payload(raw_payload: dict[str, Any]) -> dict[str, Any]:
        for key in ("payload", "data"):
            nested = raw_payload.get(key)
            if isinstance(nested, dict):
                return nested
            if isinstance(nested, str):
                try:
                    parsed = json.loads(nested)
                    if isinstance(parsed, dict):
                        return parsed
                except json.JSONDecodeError:
                    pass
        return raw_payload

    def _on_bid_event(self, event: HostedayRealtimeEvent) -> None:
        if self._active_auction is None:
            return
        payload = self._unwrap_bid_payload(event.payload)
        active_id = str(self._active_auction.get("id"))
        event_auction_id = payload.get("auction_id")
        if event_auction_id is not None and str(event_auction_id).strip() not in {"", active_id}:
            return

        amount = self._to_float(payload.get("amount") or payload.get("current_price"), 0.0)
        bidder = str(payload.get("bidder_name") or payload.get("winner_name") or "—")
        lang = self._controller.language

        if amount > self._current_price:
            self._update_price_ui(amount, bidder)
            self._controller.record_in_app_notification(
                title=tr(lang, "auctions_new_bid_title"),
                body=tr(lang, "auctions_new_bid_body", bidder=bidder, amount=self._format_price(amount)),
                level="info",
            )
        self._append_activity(
            tr(lang, "auctions_bid_row", bidder=bidder, amount=self._format_price(amount))
        )

    def _on_presence_here(self, event: HostedayRealtimeEvent) -> None:
        self._presence_members.clear()
        if self._subscribed_presence_channel and Hosteday.is_initialized:
            ch = Hosteday.realtime.presence_channel(self._subscribed_presence_channel)
            if ch.members:
                self._presence_members.update(ch.members)

        if not self._presence_members:
            presence_obj = event.payload.get("presence")
            source = presence_obj if isinstance(presence_obj, dict) else event.payload
            member_hash = source.get("hash")
            if isinstance(member_hash, dict):
                for uid, info in member_hash.items():
                    self._presence_members[str(uid)] = (
                        info if isinstance(info, dict) else {"id": str(uid)}
                    )
        self._render_bidders()

    def _on_presence_added(self, event: HostedayRealtimeEvent) -> None:
        uid = event.payload.get("id") or event.payload.get("user_id")
        if uid is not None:
            info = event.payload.get("info")
            member = info if isinstance(info, dict) else {"id": str(uid)}
            self._presence_members[str(uid)] = member
            self._render_bidders()
            name = self._member_display_name(member)
            if name:
                self._append_activity(tr(self._controller.language, "auctions_joined", name=name))

    def _on_presence_removed(self, event: HostedayRealtimeEvent) -> None:
        uid = event.payload.get("id") or event.payload.get("user_id")
        if uid is not None:
            removed = self._presence_members.pop(str(uid), None)
            self._render_bidders()
            if removed is not None:
                name = self._member_display_name(removed)
                if name:
                    self._append_activity(tr(self._controller.language, "auctions_left", name=name))

    @staticmethod
    def _member_display_name(info: dict[str, Any]) -> str:
        for key in ("name", "display_name", "username", "email"):
            val = info.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return ""

    def _render_bidders(self) -> None:
        lang = self._controller.language
        self._bidders_list.clear()
        self._bidders_title.setText(
            tr(lang, "auctions_participants_title", count=len(self._presence_members))
        )
        if not self._presence_members:
            self._bidders_list.addItem(tr(lang, "auctions_participants_empty"))
            return
        for _uid, info in self._presence_members.items():
            name = self._member_display_name(info) or ("عضو" if lang == "ar" else "Guest")
            self._bidders_list.addItem(f"●  {name}")

    def _handle_custom_bid(self) -> None:
        lang = self._controller.language
        raw = self._custom_bid_input.text().strip()
        try:
            target = float(raw)
        except ValueError:
            self._controller.toast_requested.emit("error", tr(lang, "auctions_invalid_number"))
            return
        if target <= self._current_price:
            self._controller.toast_requested.emit(
                "error",
                tr(lang, "auctions_bid_too_low", price=self._format_price(self._current_price)),
            )
            return
        self._custom_bid_input.clear()
        asyncio.create_task(self.place_bid(exact_amount=target))

    async def place_bid(
        self,
        *,
        increment: float | None = None,
        exact_amount: float | None = None,
    ) -> None:
        """Executes the 4-step live bid flow transparently in the background."""
        lang = self._controller.language
        if not Hosteday.is_initialized or self._active_auction is None:
            self._controller.toast_requested.emit("error", tr(lang, "auctions_no_active"))
            return

        user = Hosteday.auth.current_user
        if user is None:
            self._controller.toast_requested.emit("error", tr(lang, "auctions_login_required"))
            return

        auction_id = str(self._active_auction["id"]).strip()
        room_name = f"auction.{auction_id}"
        inc_val = (
            (exact_amount - self._current_price)
            if exact_amount is not None
            else float(increment or 50.0)
        )
        new_amount = exact_amount if exact_amount is not None else (self._current_price + inc_val)
        bidder_name = (user.display_name or user.email or "HosteDay").strip()
        iso_timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

        # 1) Optimistic UI update
        self._update_price_ui(new_amount, bidder_name)
        self._append_activity(
            tr(lang, "auctions_bid_row", bidder=bidder_name, amount=self._format_price(new_amount))
        )

        # 2) POST /api/auction_bids
        bid_record: dict[str, Any] = {
            "auction_id": auction_id,
            "room_id": room_name,
            "bidder_id": user.id,
            "bidder_name": bidder_name,
            "amount": float(new_amount),
            "increment": float(inc_val),
            "platform": self.PLATFORM_PYTHON,
        }
        try:
            await Hosteday.client.create(self.AUCTION_BIDS_PATH, body=bid_record)
        except HostedayException as exc:
            self._controller.toast_requested.emit("error", exc.display_message)
            return

        # 3) Broadcast immediately via presence event + whisper
        bid_payload: dict[str, Any] = {
            "auction_id": auction_id,
            "bidder_id": user.id,
            "bidder_name": bidder_name,
            "amount": float(new_amount),
            "increment": float(inc_val),
            "platform": self.PLATFORM_PYTHON,
            "timestamp": iso_timestamp,
        }
        try:
            await Hosteday.client.publish_presence_event(
                channel=room_name,
                event=self.EVENT_AUCTION_BID_PLACED,
                payload=bid_payload,
            )
        except HostedayException:
            pass

        if Hosteday.realtime.is_connected:
            try:
                ch = Hosteday.realtime.presence_channel(room_name)
                if ch.is_subscribed:
                    await ch.whisper(self.EVENT_CLIENT_NEW_BID, bid_payload)
            except (HostedayException, ValueError):
                pass

        # 4) Update auction current_price & winner (SDK auto-falls back PATCH -> PUT on 404/405)
        try:
            await Hosteday.client.update(
                self.AUCTIONS_PATH,
                id=auction_id,
                body={
                    "current_price": float(new_amount),
                    "winner_id": user.id,
                    "winner_name": bidder_name,
                },
            )
        except HostedayException:
            pass

        self._controller.toast_requested.emit(
            "success",
            tr(lang, "auctions_bid_success", amount=self._format_price(new_amount)),
        )
