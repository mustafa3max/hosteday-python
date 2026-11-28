# HosteDay Auctions — Consumer Web App (`examples/web`)

A responsive, consumer-grade **Live Auctions & Marketplace** single-page web application (SPA) built directly with **`hosteday_python`** (`Hosteday.create_web_app(...)` & `web.serve(port=8000)`).

## Features
- **Zero Web-Framework Boilerplate**: Auth, Profile, Avatar upload, Realtime channel auth, Web Push device sync, and SPA static serving are all built directly into `Hosteday.create_web_app(...)`.
- **Unified HosteDay Emerald Identity** across **HosteDay Dark** and **HosteDay Light** modes.
- **Full Bilingual Support**: Instant **Arabic (RTL)** and **English (LTR)** switching with local preference persistence.
- **5 End-User Views**:
  1. **Live Auctions**: Real-time bidding (`+$50`, `+$100`, `+$250`, custom bid), live countdown timer, active participants by name, and live bid activity feed over WebSockets.
  2. **Explore Products (Marketplace)**: Responsive product cards grid with search, filter chips, pagination, and product details modal.
  3. **Notifications**: Clean real-time notification feed powered by both WebSockets and **Firebase Web Push** (`firebase-messaging-sw.js`).
  4. **Profile**: Full-width responsive profile with real circular avatar rendering, click-to-zoom lightbox preview, profile name & photo updates, email verification, password reset, and account management.
  5. **Settings**: Theme toggle, language switcher, browser push notifications toggle, and sign-out.

## Quick Start

1. Place your real `hosteday_config.json` (and optionally `firebase-config.json` downloaded from the Web section of your HosteDay dashboard) inside `examples/web/`:
   ```bash
   cp examples/web/hosteday_config.example.json examples/web/hosteday_config.json
   cp examples/web/firebase-config.example.json examples/web/firebase-config.json
   ```
   *(If `examples/web/hosteday_config.json` is not present, the app automatically falls back to `examples/desktop/hosteday_config.json` or `examples/config/hosteday_config.json`.)*

2. Install and run directly with Python (or `hosteday-web`):
   ```bash
   cd hosteday_python
   .venv/bin/pip install -e ./examples/web
   .venv/bin/hosteday-web
   ```
   Or run directly as a module:
   ```bash
   cd hosteday_python/examples/web
   ../../.venv/bin/python -m app.main
   ```

3. Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.
