"""Clean entry point launching HosteDay Auctions & Notes Web App using ``Hosteday.create_web_app()``."""

from __future__ import annotations

from app.config import (
    SESSION_FILE,
    STATIC_DIR,
    resolve_firebase_config_path,
    resolve_hosteday_config_path,
)
from app.routes import register_domain_routes
from hosteday import Hosteday

web = Hosteday.create_web_app(
    title="HosteDay Auctions",
    config_path=resolve_hosteday_config_path(),
    firebase_config_path=resolve_firebase_config_path(),
    session_path=SESSION_FILE,
    static_dir=STATIC_DIR,
)

register_domain_routes(web)

# Module-level ASGI callable for direct execution or external ASGI servers
app = web.asgi_app


def run() -> None:
    """Starts the HosteDay web application."""
    web.serve(host="127.0.0.1", port=8000)


if __name__ == "__main__":
    run()
