"""Dynamic Qt Style Sheet (QSS) generator for HosteDay Dark and Light themes (RTL & LTR)."""

from __future__ import annotations

from hosteday_desktop.theme.palette import HostedayPalette


def build_stylesheet(p: HostedayPalette, *, is_rtl: bool = True) -> str:
    """Builds a complete QSS stylesheet from the given ``HostedayPalette`` and layout direction."""
    nav_align = "right" if is_rtl else "left"
    sidebar_border = f"border-left: 1px solid {p.border};" if is_rtl else f"border-right: 1px solid {p.border};"
    return f"""
QMainWindow, QWidget#RootWindow {{
    background-color: {p.scaffold};
    color: {p.text};
    font-family: "Cairo", "Tajawal", "Inter", "Segoe UI", "Ubuntu", "Noto Sans Arabic", sans-serif;
    font-size: 14px;
}}

QWidget {{
    color: {p.text};
}}

/* Brand Header */
QFrame#BrandHeader {{
    background-color: {p.surface};
    border-bottom: 1px solid {p.border};
}}

QLabel#BrandTitle {{
    font-size: 16px;
    font-weight: 700;
    color: {p.text};
}}

QLabel#BrandSubtitle {{
    font-size: 12px;
    color: {p.text_muted};
}}

/* Sidebar Navigation */
QFrame#Sidebar {{
    background-color: {p.surface};
    {sidebar_border}
}}

QLabel#SidebarSection {{
    font-size: 11px;
    font-weight: 700;
    color: {p.text_muted};
    padding: 6px 10px 2px 10px;
}}

QPushButton#NavButton {{
    text-align: {nav_align};
    background-color: transparent;
    color: {p.text};
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 11px 14px;
    font-size: 13px;
    font-weight: 600;
}}

QPushButton#NavButton:hover {{
    background-color: {p.accent_soft};
    color: {p.accent};
    border-color: transparent;
}}

QPushButton#NavButton[active="true"] {{
    background-color: {p.primary};
    color: {p.on_primary};
    border-color: {p.primary};
}}

/* Elevated Cards & Containers */
QFrame#AuthCard, QFrame#DashboardCard, QFrame#ProductCard, QFrame#NotifCard {{
    background-color: {p.surface};
    border: 1px solid {p.border};
    border-radius: 14px;
}}

QFrame#ProductCard:hover, QFrame#NotifCard:hover {{
    border: 1px solid {p.primary};
}}

QFrame#InfoTile {{
    background-color: {p.surface_alt};
    border: 1px solid {p.border};
    border-radius: 12px;
}}

QFrame#AccentTile {{
    background-color: {p.accent_soft};
    border: 1px solid {p.primary};
    border-radius: 12px;
}}

QFrame#Divider {{
    background-color: {p.border};
    max-height: 1px;
    min-height: 1px;
}}

/* Typography */
QLabel#PageTitle {{
    font-size: 21px;
    font-weight: 700;
    color: {p.text};
}}

QLabel#SectionTitle {{
    font-size: 15px;
    font-weight: 700;
    color: {p.text};
}}

QLabel#PriceLabel {{
    font-size: 28px;
    font-weight: 800;
    color: {p.accent};
}}

QLabel#ProductPrice {{
    font-size: 18px;
    font-weight: 800;
    color: {p.accent};
}}

QLabel#MutedText {{
    font-size: 13px;
    color: {p.text_muted};
}}

QLabel#FieldLabel {{
    font-size: 12px;
    font-weight: 600;
    color: {p.text_muted};
}}

/* Inputs & Controls */
QLineEdit, QComboBox, QSpinBox {{
    background-color: {p.surface_alt};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 10px;
    padding: 9px 12px;
    font-size: 13px;
    selection-background-color: {p.primary};
    selection-color: {p.on_primary};
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border: 1.5px solid {p.border_focus};
    background-color: {p.surface};
}}

QComboBox QAbstractItemView {{
    background-color: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    selection-background-color: {p.primary};
    selection-color: {p.on_primary};
}}

QListWidget {{
    background-color: {p.surface_alt};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 10px;
    padding: 4px;
    outline: none;
}}

QListWidget::item {{
    padding: 8px 10px;
    border-radius: 8px;
}}

QListWidget::item:hover {{
    background-color: {p.accent_soft};
}}

QCheckBox {{
    spacing: 10px;
    font-size: 13px;
    font-weight: 500;
}}

QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 1.5px solid {p.border};
    background-color: {p.surface_alt};
}}

QCheckBox::indicator:checked {{
    background-color: {p.primary};
    border-color: {p.primary};
}}

/* Buttons */
QPushButton {{
    border-radius: 10px;
    padding: 9px 15px;
    font-size: 13px;
    font-weight: 600;
    border: 1px solid {p.border};
    background-color: {p.surface_alt};
    color: {p.text};
}}

QPushButton:hover {{
    border-color: {p.primary};
    background-color: {p.accent_soft};
    color: {p.accent};
}}

QPushButton:disabled {{
    opacity: 0.5;
}}

QPushButton#PrimaryButton {{
    background-color: {p.primary};
    color: {p.on_primary};
    border: none;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {p.primary_hover};
    color: {p.on_primary};
}}

QPushButton#PrimaryButton:pressed {{
    background-color: {p.primary_pressed};
    color: {p.on_primary};
}}

QPushButton#DangerButton {{
    background-color: {p.danger};
    color: #FFFFFF;
    border: none;
}}

QPushButton#DangerButton:hover {{
    background-color: {p.danger_hover};
    color: #FFFFFF;
}}

QPushButton#GhostButton {{
    background-color: transparent;
    border: none;
    color: {p.accent};
    padding: 4px 8px;
    font-weight: 600;
}}

QPushButton#GhostButton:hover {{
    text-decoration: underline;
    background-color: transparent;
}}

QPushButton#IconButton {{
    background-color: {p.surface_alt};
    border: 1px solid {p.border};
    border-radius: 9px;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 600;
    color: {p.text};
}}

QPushButton#IconButton:hover {{
    border-color: {p.primary};
    background-color: {p.accent_soft};
    color: {p.accent};
}}

QPushButton#FilterChip {{
    background-color: {p.surface_alt};
    border: 1px solid {p.border};
    border-radius: 16px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 600;
    color: {p.text_muted};
}}

QPushButton#FilterChip[active="true"] {{
    background-color: {p.primary};
    border-color: {p.primary};
    color: {p.on_primary};
}}

/* Status Badges */
QLabel#StatusOnline {{
    background-color: {p.accent_soft};
    color: {p.accent};
    border: 1px solid {p.primary};
    border-radius: 12px;
    padding: 4px 11px;
    font-size: 12px;
    font-weight: 600;
}}

QLabel#StatusOffline {{
    background-color: {p.danger_bg};
    color: {p.danger};
    border: 1px solid {p.danger};
    border-radius: 12px;
    padding: 4px 11px;
    font-size: 12px;
    font-weight: 600;
}}

QLabel#BadgeVerified {{
    background-color: {p.accent_soft};
    color: {p.accent};
    border: 1px solid {p.primary};
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
}}

QLabel#BadgeUnverified {{
    background-color: {p.warning_bg};
    color: {p.warning};
    border: 1px solid {p.warning};
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
}}

/* Toast Banner */
QFrame#ToastSuccess {{
    background-color: {p.success_bg};
    border: 1px solid {p.success};
    border-radius: 12px;
}}

QFrame#ToastError {{
    background-color: {p.danger_bg};
    border: 1px solid {p.danger};
    border-radius: 12px;
}}

QFrame#ToastInfo {{
    background-color: {p.info_bg};
    border: 1px solid {p.info};
    border-radius: 12px;
}}

QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {p.border};
    border-radius: 4px;
    min-height: 24px;
}}
"""
