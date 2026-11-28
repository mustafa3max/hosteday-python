"""Domain-specific routes (Live Auctions & Notes) using standard HosteDay CRUD."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from hosteday import Hosteday, HostedayException, HostedayWebApp, HostedayWebError


def register_domain_routes(web: HostedayWebApp) -> None:
    """Registers clean Live Auctions and Notes endpoints on ``web``."""

    @web.get("auctions")
    async def list_auctions() -> dict[str, Any]:
        page = await Hosteday.client.index(
            "auctions",
            with_auth=Hosteday.auth.current_user is not None,
        )
        valid = [i for i in page.items if str(i.get("id", "")).strip() not in {"", "0"}]
        valid.sort(key=lambda x: int(str(x["id"])) if str(x["id"]).isdigit() else 999999)
        return {"items": valid}

    @web.get("auctions/{auction_id}/bids")
    async def list_auction_bids(auction_id: str) -> dict[str, Any]:
        page = await Hosteday.client.index(
            "auction_bids",
            filters={"auction_id": auction_id},
            query_parameters={"sort": "-id"},
            with_auth=Hosteday.auth.current_user is not None,
        )
        return {"items": list(page.items)[:30]}

    @web.post("auctions/bid")
    async def place_bid(payload: dict[str, Any]) -> dict[str, Any]:
        user = Hosteday.auth.current_user
        if user is None:
            raise HostedayWebError(401, "Please sign in to place a bid.")

        auction_id = str(payload.get("auction_id") or "").strip()
        try:
            amount = float(payload["amount"])
            increment = float(payload.get("increment", 50.0))
        except (KeyError, TypeError, ValueError) as exc:
            raise HostedayWebError(422, "Valid auction_id and amount are required.") from exc

        if not auction_id or amount <= 0:
            raise HostedayWebError(422, "Valid auction_id and positive amount are required.")

        room_name = f"auction.{auction_id}"
        bidder_name = (user.display_name or user.email or "HosteDay").strip()
        iso_timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

        await Hosteday.client.create(
            "auction_bids",
            body={
                "auction_id": auction_id,
                "room_id": room_name,
                "bidder_id": user.id,
                "bidder_name": bidder_name,
                "amount": amount,
                "increment": increment,
                "platform": "web",
            },
        )

        bid_event_payload: dict[str, Any] = {
            "auction_id": auction_id,
            "bidder_id": user.id,
            "bidder_name": bidder_name,
            "amount": amount,
            "increment": increment,
            "platform": "web",
            "timestamp": iso_timestamp,
        }

        try:
            await Hosteday.client.publish_presence_event(
                channel=room_name,
                event="AuctionBidPlaced",
                payload=bid_event_payload,
            )
        except HostedayException:
            pass

        try:
            await Hosteday.client.update(
                "auctions",
                id=auction_id,
                body={
                    "current_price": amount,
                    "winner_id": user.id,
                    "winner_name": bidder_name,
                },
            )
        except HostedayException:
            pass

        return {"ok": True, "bid": bid_event_payload}

    # ------------------------------------------------------------------
    # Notes CRUD (id, data, user_id) — clean unwrapped records
    # ------------------------------------------------------------------

    @web.get("notes")
    async def list_notes(
        page: int = 1,
        per_page: int = 12,
        search: str | None = None,
    ) -> dict[str, Any]:
        with_auth = Hosteday.auth.current_user is not None
        clean_search = search.strip() if search and search.strip() else None
        safe_page = max(1, page)
        safe_per_page = max(1, min(50, per_page))

        try:
            result = await Hosteday.client.index(
                "notes",
                page=safe_page,
                per_page=safe_per_page,
                search=clean_search,
                with_auth=with_auth,
            )
        except HostedayException:
            result = await Hosteday.client.index(
                "notes",
                page=safe_page,
                per_page=safe_per_page,
                search=clean_search,
                with_auth=not with_auth,
            )

        items = [
            {
                "id": item.get("id"),
                "data": str(item.get("data") or ""),
                "user_id": str(item.get("user_id") or ""),
            }
            for item in result.items
        ]
        return {
            "items": items,
            "current_page": max(1, result.current_page),
            "last_page": max(1, result.last_page or 1),
            "total": result.total,
        }

    @web.post("notes")
    async def create_note(payload: dict[str, Any]) -> dict[str, Any]:
        user = Hosteday.auth.current_user
        if user is None:
            raise HostedayWebError(401, "Please sign in to create a note.")

        note_text = str(payload.get("data") or "").strip()
        if not note_text:
            raise HostedayWebError(422, "Note text is required.")

        note = await Hosteday.client.create(
            "notes",
            body={"data": note_text, "user_id": user.id},
        )
        return {"ok": True, "note": note}

    @web.put("notes/{note_id}")
    async def update_note(note_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        user = Hosteday.auth.current_user
        if user is None:
            raise HostedayWebError(401, "Please sign in to update a note.")

        note_text = str(payload.get("data") or "").strip()
        if not note_text:
            raise HostedayWebError(422, "Note text is required.")

        note = await Hosteday.client.update(
            "notes",
            id=note_id,
            body={"data": note_text, "user_id": user.id},
        )
        return {"ok": True, "note": note}

    @web.delete("notes/{note_id}")
    async def delete_note(note_id: str) -> dict[str, Any]:
        if Hosteday.auth.current_user is None:
            raise HostedayWebError(401, "Please sign in to delete a note.")
        result = await Hosteday.client.delete("notes", id=note_id)
        return {"ok": True, **result}
