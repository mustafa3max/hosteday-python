# HosteDay Python SDK (`hosteday_python`)

Official asynchronous Python SDK for **HosteDay** — matching `hosteday_flutter` (v2.4.0+) and `hosteday_kotlin` (v1.0.1+) 100% in architecture, security guardrails, and wire protocols.

## Installation

```bash
pip install hosteday_python
```

Optional extras:

```bash
# Encrypted private channels (PyNaCl)
pip install "hosteday_python[crypto]"

# OS keyring session persistence
pip install "hosteday_python[encrypted]"

# Everything
pip install "hosteday_python[all]"
```

## Zero-Config Setup CLI

```bash
hosteday-setup --project my-app --token "<setup_token>" --output hosteday_config.json
# Or generate a .env file:
hosteday-setup --project my-app --token "<setup_token>" --format env --output .env
```

## Quickstart

```python
import asyncio
from pathlib import Path
from hosteday import Hosteday, JsonFileHostedayAuthStorage


async def main() -> None:
    await Hosteday.initialize_app(
        config_path=Path("hosteday_config.json"),
        auth_storage=JsonFileHostedayAuthStorage(Path(".hosteday_session.json")),
    )
    try:
        # 1. Authenticate
        cred = await Hosteday.auth.sign_in_with_email_and_password(
            email="dev@hosteday.com",
            password="StrongPassword!123",
        )
        print("Signed in:", cred.user.display_name)

        # 2. Standard CRUD (index, show, create, update, delete)
        page = await Hosteday.client.index(
            "/products",
            page=1,
            search="laptop",
            filters={"status": ["active", "featured"]},
        )
        record = await Hosteday.client.show("/products", id=page.items[0]["id"])
        created = await Hosteday.client.create("/orders", body={"product_id": record["id"]})
        await Hosteday.client.update("/orders", id=created["id"], body={"status": "paid"})
        await Hosteday.client.delete("/orders", id=created["id"])

        # 3. Realtime (Pusher v7 / Laravel Reverb)
        await Hosteday.realtime.listen_public(
            channel="auction-global",
            event="BidPlaced",
            on_event=lambda e: print(e.name, e.payload),
        )

        # 4. Background Jobs
        job = await Hosteday.jobs.dispatch(name="GenerateInvoicePdf", payload={"order_id": 1})
        print("Job ID:", job.job_id, "Status:", job["status"])
    finally:
        await Hosteday.dispose()


asyncio.run(main())
```

> You can also import directly from `hosteday_python`: `from hosteday_python import Hosteday`.

## Running Tests & Type Checks

```bash
pip install -e ".[dev]"
pytest
mypy src
ruff check src tests
```

## Links

- Portal: <https://hosteday.com/sdks/hosteday-python>
- Documentation: <https://hosteday.com/docs/hosteday-python>
