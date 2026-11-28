"""Comprehensive example demonstrating all seven HosteDay Python SDK modules."""

from __future__ import annotations

import asyncio
from pathlib import Path

from hosteday import (
    Hosteday,
    HostedayAuthException,
    HostedayException,
    HostedayRealtimeEvent,
    JsonFileHostedayAuthStorage,
)


async def main() -> None:
    """Run an end-to-end demonstration of all seven HosteDay Python SDK modules."""
    await Hosteday.initialize_app(
        config_path=Path(__file__).resolve().parents[1] / "config" / "hosteday_config.json",
        auth_storage=JsonFileHostedayAuthStorage(Path(".hosteday_session.json")),
        connect_realtime=True,
    )

    try:
        print(f"Online: {Hosteday.is_online}")
        print(f"Realtime enabled: {Hosteday.features.is_realtime_enabled}")
        print(f"Static page: {Hosteday.client.static_pages['info']}")
        print(f"Storage URL: {Hosteday.client.storage_url('products/sample.png')}")

        credential = await Hosteday.auth.sign_in_with_email_and_password(
            email="dev@hosteday.com",
            password="StrongPassword!123",
        )
        print(f"Signed in as {credential.user.display_name} ({credential.user.id})")

        # Standard CRUD exclusively: index, show, create, update, delete
        page = await Hosteday.client.index(
            "/products",
            page=1,
            search="laptop",
            filters={"status": ["active", "featured"], "in_stock": True},
            relation_field="category_id",
            relation_value=5,
        )
        print(f"Fetched page {page.current_page} with {len(page.items)} items")

        if page.items:
            product = await Hosteday.client.show("/products", id=page.items[0]["id"])
            print(f"Product details: {product['name']}")

        created = await Hosteday.client.create(
            "/orders",
            body={"product_id": 10, "quantity": 2},
        )
        order_id = created.get("id") or created.get("data", {}).get("id")
        if order_id is not None:
            await Hosteday.client.update(
                "/orders",
                id=order_id,
                body={"quantity": 3},
            )
            await Hosteday.client.delete("/orders", id=order_id)

        # Realtime (Public + Presence + Whisper + REST Publish)
        def on_bid(event: HostedayRealtimeEvent) -> None:
            """Handle incoming bid events on the public auction channel."""
            print(f"[{event.channel_name}] {event.name}: {event.payload}")

        await Hosteday.realtime.listen_public(
            channel="auction-global",
            event="BidPlaced",
            on_event=on_bid,
        )

        presence = await Hosteday.realtime.subscribe_presence("auction.room.1")
        await Hosteday.realtime.listen_presence_members_list(
            channel="auction.room.1",
            on_event=lambda e: print("Presence members:", e.payload),
        )
        await presence.whisper("new-bid", {"amount": 450, "currency": "USD"})

        await Hosteday.client.publish_private_event(
            channel="user.42",
            event="OrderUpdated",
            payload={"order_id": 99, "status": "shipped"},
        )

        # Notifications
        await Hosteday.notifications.sync_device_token(
            token="fcm_device_token_abc123",
            device_type="linux",
            device_id="workstation-01",
            device_name="Ubuntu Dev Box",
        )
        notif = await Hosteday.notifications.send_notification(
            title="Order Shipped",
            body="Your order #99 is on the way.",
            recipient_user_id=credential.user.id,
            data={"order_id": "99"},
        )
        print(f"Notification success={notif.success}, id={notif.message_id}")

        # Background Jobs
        job = await Hosteday.jobs.dispatch(
            name="GenerateInvoicePdf",
            payload={"order_id": 99},
            delay_seconds=10,
        )
        print(f"Dispatched job {job.job_id} (status={job['status']})")
        if job.job_id:
            status = await Hosteday.jobs.get_status(job.job_id)
            print(f"Current job status: {status.status}")

        await Hosteday.auth.sign_out()
    except HostedayAuthException as auth_err:
        print(f"Auth error [{auth_err.code}]: {auth_err.display_message}")
    except HostedayException as api_err:
        print(f"API error (HTTP {api_err.status_code}): {api_err.display_message}")
    finally:
        await Hosteday.dispose()


if __name__ == "__main__":
    asyncio.run(main())
