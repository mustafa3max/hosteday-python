"""Consumer desktop views for authentication, live auctions, marketplace, notifications, profile, and settings."""

from hosteday_desktop.views.dashboard_shell import DashboardShell
from hosteday_desktop.views.forgot_password_view import ForgotPasswordView
from hosteday_desktop.views.live_bidding_view import LiveBiddingView
from hosteday_desktop.views.login_view import LoginView
from hosteday_desktop.views.marketplace_view import MarketplaceView
from hosteday_desktop.views.notifications_view import NotificationsView
from hosteday_desktop.views.profile_view import ProfileView
from hosteday_desktop.views.register_view import RegisterView
from hosteday_desktop.views.settings_view import SettingsView

__all__ = [
    "DashboardShell",
    "ForgotPasswordView",
    "LiveBiddingView",
    "LoginView",
    "MarketplaceView",
    "NotificationsView",
    "ProfileView",
    "RegisterView",
    "SettingsView",
]
