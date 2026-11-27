"""Official and legacy option key constants accepted when initializing HosteDay."""

from __future__ import annotations


class HostedayOptionKeys:
    """Canonical option keys for ``HostedayConfig.from_options`` and ``hosteday_config.json``.

    Authentication and user API paths are owned by HosteDay and are intentionally
    not configurable from initialization options.
    """

    PROJECT_DOMAIN: str = "project_domain"
    API_BASE_URL: str = "api_base_url"
    BASE_URL: str = "base_url"

    PROJECT_API_KEY: str = "project_api_key"
    API_TOKEN_HEADER: str = "api_token_header"
    LEGACY_API_TOKEN: str = "X-Api-Token"

    REALTIME_APP_KEY: str = "realtime_app_key"
    REALTIME_HOST: str = "realtime_host"
    REALTIME_SCHEME: str = "realtime_scheme"
    REALTIME_PORT: str = "realtime_port"
    REALTIME_CHANNEL: str = "realtime_channel"

    BROADCASTING_AUTH_PATH: str = "broadcasting_auth_path"
    PUBLIC_EVENTS_PATH: str = "public_events_path"
    PRIVATE_EVENTS_PATH: str = "private_events_path"
    PRESENCE_EVENTS_PATH: str = "presence_events_path"

    NOTIFICATIONS_ENABLED: str = "notifications_enabled"
    SEND_NOTIFICATION_PATH: str = "send_notification_path"
    REGISTER_DEVICE_TOKEN_PATH: str = "register_device_token_path"
    UNREGISTER_DEVICE_TOKEN_PATH: str = "unregister_device_token_path"
    REGISTERED_DEVICES_PATH: str = "registered_devices_path"
    DEFAULT_NOTIFICATION_TOPIC: str = "default_notification_topic"

    FIREBASE_API_KEY: str = "firebase_api_key"
    FCM_API_KEY: str = "fcm_api_key"
    FIREBASE_APP_ID: str = "firebase_app_id"
    FCM_APP_ID: str = "fcm_app_id"
    FIREBASE_MESSAGING_SENDER_ID: str = "firebase_messaging_sender_id"
    FCM_SENDER_ID: str = "fcm_sender_id"
    FIREBASE_PROJECT_ID: str = "firebase_project_id"
    FCM_PROJECT_ID: str = "fcm_project_id"
    FIREBASE_VAPID_KEY: str = "firebase_vapid_key"
    FCM_VAPID_KEY: str = "fcm_vapid_key"
    WEB_PUSH_VAPID_KEY: str = "web_push_vapid_key"
    FIREBASE_AUTH_DOMAIN: str = "firebase_auth_domain"
    FIREBASE_STORAGE_BUCKET: str = "firebase_storage_bucket"
    FIREBASE_MEASUREMENT_ID: str = "firebase_measurement_id"

    JOBS_ENABLED: str = "jobs_enabled"
    BACKGROUND_JOBS_ENABLED: str = "background_jobs_enabled"
    JOBS_PATH: str = "jobs_path"

    SEARCH: str = "search"
    RELATION_FIELD: str = "relation_field"
    RELATION_VALUE: str = "relation_value"
