"""Production FastAPI lifespan integration using standard HosteDay CRUD operations."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

from hosteday import Hosteday, HostedayConfig


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    await Hosteday.initialize_app(
        config=HostedayConfig.from_env(),
        connect_realtime=False,
        enable_active_probe=False,
    )
    try:
        yield
    finally:
        await Hosteday.dispose()


app = FastAPI(title="HosteDay FastAPI Integration", lifespan=lifespan)


@app.get("/health/hosteday")
async def health() -> dict[str, Any]:
    return {
        "initialized": Hosteday.is_initialized,
        "online": Hosteday.is_online,
        "features": Hosteday.features.to_dict(),
    }


@app.get("/products")
async def list_products(page: int = 1, search: str | None = None) -> dict[str, Any]:
    result = await Hosteday.client.index("/products", page=page, search=search)
    return {
        "page": result.current_page,
        "per_page": result.per_page,
        "has_next": result.has_next_page,
        "items": result.items,
    }


@app.get("/products/{product_id}")
async def get_product(product_id: str) -> dict[str, Any]:
    return await Hosteday.client.show("/products", id=product_id)


@app.post("/products")
async def create_product(payload: dict[str, Any]) -> dict[str, Any]:
    return await Hosteday.client.create("/products", body=payload)


@app.patch("/products/{product_id}")
async def update_product(product_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return await Hosteday.client.update("/products", id=product_id, body=payload)


@app.delete("/products/{product_id}")
async def delete_product(product_id: str) -> dict[str, Any]:
    return await Hosteday.client.delete("/products", id=product_id)
