"""Realtime channel types and strict prefix normalization rules."""

from __future__ import annotations

from enum import Enum


class HostedayChannelType(str, Enum):
    """Supported HosteDay / Pusher v7 channel types."""

    PUBLIC = "public"
    PRIVATE = "private"
    PRESENCE = "presence"
    PRIVATE_ENCRYPTED = "private_encrypted"


def normalize_channel_name(channel_name: str, channel_type: HostedayChannelType) -> str:
    """Normalizes and validates a channel name according to strict HosteDay prefix rules."""
    cleaned = channel_name.strip()
    if not cleaned:
        raise ValueError("Channel name cannot be empty.")

    if channel_type is HostedayChannelType.PUBLIC:
        if cleaned.startswith(("private-", "presence-", "private-encrypted-")):
            raise ValueError(
                f"Public channel '{cleaned}' cannot start with 'private-', 'presence-', "
                "or 'private-encrypted-'."
            )
        return cleaned

    if channel_type is HostedayChannelType.PRIVATE:
        if cleaned.startswith(("presence-", "private-encrypted-")):
            raise ValueError(
                f"Private channel '{cleaned}' cannot use 'presence-' or 'private-encrypted-'."
            )
        return cleaned if cleaned.startswith("private-") else f"private-{cleaned}"

    if channel_type is HostedayChannelType.PRESENCE:
        if cleaned.startswith(("private-", "private-encrypted-")):
            raise ValueError(
                f"Presence channel '{cleaned}' cannot use 'private-' or 'private-encrypted-'."
            )
        return cleaned if cleaned.startswith("presence-") else f"presence-{cleaned}"

    if channel_type is HostedayChannelType.PRIVATE_ENCRYPTED:
        if cleaned.startswith("presence-"):
            raise ValueError(
                f"Private encrypted channel '{cleaned}' cannot use 'presence-'."
            )
        if cleaned.startswith("private-encrypted-"):
            return cleaned
        if cleaned.startswith("private-"):
            return f"private-encrypted-{cleaned[len('private-'):]}"
        return f"private-encrypted-{cleaned}"

    raise ValueError(f"Unsupported channel type: {channel_type}")


def infer_channel_type(channel_name: str) -> HostedayChannelType:
    """Infers the ``HostedayChannelType`` from a channel name prefix."""
    cleaned = channel_name.strip()
    if cleaned.startswith("presence-"):
        return HostedayChannelType.PRESENCE
    if cleaned.startswith("private-encrypted-"):
        return HostedayChannelType.PRIVATE_ENCRYPTED
    if cleaned.startswith("private-"):
        return HostedayChannelType.PRIVATE
    return HostedayChannelType.PUBLIC
