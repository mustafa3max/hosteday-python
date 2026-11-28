# Changelog

All notable changes to **`hosteday_python`** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-11-28

### Added
- **Static Facade & Lifecycle (`Hosteday`)**: Zero-config initialization (`Hosteday.initialize_app`), in-flight deduplication, atomic rollback on failure, `Hosteday.dispose()`, and automatic `firebase-config.json` discovery alongside `hosteday_config.json`.
- **Standard High-Level CRUD (`Hosteday.client`)**: Semantic resource methods (`index`, `show`, `create`, `update`, `delete`) with automatic `/api` URL resolution, strict Origin Lock & path-traversal security guardrails, Laravel filter/search/relation query builder, automatic envelope unwrapping (paginated and flat lists), and automatic `PATCH -> PUT` fallback on `404/405`.
- **Authentication & Sessions (`Hosteday.auth`)**: Sign-in, registration, password reset, profile & avatar updates, email verification, account deletion, reactive `user_changes()` stream, and pluggable storage backends (`MemoryHostedayAuthStorage`, `JsonFileHostedayAuthStorage`, `KeyringHostedayAuthStorage`).
- **Realtime Engine (`Hosteday.realtime`)**: Native async Pusher v7 / Laravel Reverb WebSocket client supporting public, private, presence (member tracking & snapshot replay), and private-encrypted (`PyNaCl`) channels, client whispers, heartbeat ping/pong, and exponential backoff reconnect.
- **Push Notifications (`Hosteday.notifications`)**: Device token registration/unlinking, registered device listing, and notification dispatch with auth lifecycle hooks.
- **Background Jobs (`Hosteday.jobs`)**: Async job dispatching, status polling, and job listing.
- **Connectivity & Feature Entitlements**: Hybrid passive + active connectivity monitoring (`Hosteday.connectivity`) and plan feature flags (`Hosteday.features`).
- **Embedded Web App Server (`HostedayWebApp`)**: High-level `Hosteday.create_web_app(...)`, `Hosteday.serve_web(...)`, `@web.get/post/put/patch/delete`, one-line `web.crud(...)`, built-in BFF routes, and SPA / Firebase Service Worker serving with zero framework boilerplate.
- **Zero-Config Setup CLI (`hosteday-setup`)**: Automated fetching and writing of `hosteday_config.json` or `.env` directly from HosteDay setup tokens.
- **PEP 561 Typing**: Full `strict = true` mypy compliance with bundled `py.typed` markers in both `hosteday` and `hosteday_python`.
