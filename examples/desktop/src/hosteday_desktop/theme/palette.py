"""Official HosteDay brand color palettes (HosteDay Dark & HosteDay Light — unified Emerald identity)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ThemeMode(str, Enum):
    """Supported application color themes."""

    DARK = "dark"
    LIGHT = "light"


@dataclass(frozen=True)
class HostedayPalette:
    """Semantic color tokens used to render the HosteDay desktop interface."""

    mode: ThemeMode
    primary: str
    primary_hover: str
    primary_pressed: str
    on_primary: str
    accent: str
    accent_soft: str
    scaffold: str
    surface: str
    surface_alt: str
    border: str
    border_focus: str
    text: str
    text_muted: str
    success: str
    success_bg: str
    warning: str
    warning_bg: str
    danger: str
    danger_hover: str
    danger_bg: str
    info: str
    info_bg: str


# Official HosteDay Dark — Emerald Identity
DARK_PALETTE = HostedayPalette(
    mode=ThemeMode.DARK,
    primary="#10B981",
    primary_hover="#059669",
    primary_pressed="#047857",
    on_primary="#FFFFFF",
    accent="#10B981",
    accent_soft="rgba(16, 185, 129, 0.12)",
    scaffold="#111315",
    surface="#1A1D21",
    surface_alt="#23272D",
    border="#2E343D",
    border_focus="#10B981",
    text="#F4F4F5",
    text_muted="#9CA3AF",
    success="#10B981",
    success_bg="rgba(16, 185, 129, 0.14)",
    warning="#F59E0B",
    warning_bg="rgba(245, 158, 11, 0.14)",
    danger="#EF4444",
    danger_hover="#DC2626",
    danger_bg="rgba(239, 68, 68, 0.14)",
    info="#10B981",
    info_bg="rgba(16, 185, 129, 0.12)",
)

# Official HosteDay Light — Unified Emerald Identity (Zero Blue)
LIGHT_PALETTE = HostedayPalette(
    mode=ThemeMode.LIGHT,
    primary="#10B981",
    primary_hover="#059669",
    primary_pressed="#047857",
    on_primary="#FFFFFF",
    accent="#059669",
    accent_soft="rgba(16, 185, 129, 0.12)",
    scaffold="#F5F7F6",
    surface="#FFFFFF",
    surface_alt="#F0F4F2",
    border="#DCE4E0",
    border_focus="#059669",
    text="#0F172A",
    text_muted="#5B6770",
    success="#059669",
    success_bg="rgba(16, 185, 129, 0.12)",
    warning="#D97706",
    warning_bg="#FFFBEB",
    danger="#DC2626",
    danger_hover="#B91C1C",
    danger_bg="#FEF2F2",
    info="#059669",
    info_bg="rgba(16, 185, 129, 0.12)",
)


def get_palette(mode: ThemeMode) -> HostedayPalette:
    """Returns the semantic palette corresponding to ``mode``."""
    return DARK_PALETTE if mode is ThemeMode.DARK else LIGHT_PALETTE
