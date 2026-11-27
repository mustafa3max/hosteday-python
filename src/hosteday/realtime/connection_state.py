"""WebSocket connection lifecycle states for ``HostedayRealtimeClient``."""

from __future__ import annotations

from enum import Enum


class RealtimeConnectionState(str, Enum):
    """Lifecycle states of the Pusher v7 / Laravel Reverb WebSocket client."""

    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"
