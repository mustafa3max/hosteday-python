"""Embedded high-level web server facade powered internally by FastAPI and Uvicorn."""

from hosteday.web.server import HostedayWebApp, HostedayWebError

__all__ = ["HostedayWebApp", "HostedayWebError"]
