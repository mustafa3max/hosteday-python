# HosteDay Python SDK — Examples

This directory contains organized, ready-to-run reference examples demonstrating the **`hosteday_python`** SDK across CLI scripts, FastAPI backends, and PySide6 desktop applications.

## Directory Structure

```text
examples/
├── README.md                  # This guide
├── config/
│   └── hosteday_config.json   # Shared reference Zero-Config template
├── quickstart/
│   └── full_sdk_demo.py       # End-to-end script covering all 7 SDK modules
├── fastapi/
│   └── fastapi_integration.py # Production FastAPI lifespan & CRUD integration
└── desktop/                   # PySide6 + qasync Desktop Reference App
    ├── pyproject.toml
    ├── hosteday_config.json
    ├── firebase-config.example.json
    ├── assets/logo.png
    └── src/hosteday_desktop/
└── web/                       # FastAPI + SPA Consumer Web App
    ├── pyproject.toml
    ├── hosteday_config.example.json
    ├── firebase-config.example.json
    ├── app/                   # FastAPI BFF (main.py, config.py, routes.py)
    └── static/                # Responsive RTL/LTR SPA + Firebase Service Worker
```

---

## 1. Configuration (`examples/config/hosteday_config.json`)

Before running the examples against a live HosteDay project, replace the placeholders in `examples/config/hosteday_config.json` (or generate one automatically via `hosteday-setup`):

```bash
hosteday-setup --project <your-slug> --token "<setup-token>" --output examples/config/hosteday_config.json
```

---

## 2. Quickstart Script (`examples/quickstart/full_sdk_demo.py`)

Demonstrates Zero-Config initialization, Auth, standard CRUD (`index`, `show`, `create`, `update`, `delete`), Realtime (Public, Presence, Whisper, REST Publish), Push Notifications, and Background Jobs:

```bash
cd hosteday_python
.venv/bin/python examples/quickstart/full_sdk_demo.py
```

---

## 3. FastAPI Integration (`examples/fastapi/fastapi_integration.py`)

Demonstrates `Hosteday.initialize_app()` and `Hosteday.dispose()` inside a FastAPI `lifespan` context with CRUD endpoints:

```bash
cd hosteday_python
.venv/bin/pip install fastapi uvicorn
HOSTEDAY_PROJECT_DOMAIN=your-project.hosteday.com \
HOSTEDAY_PROJECT_API_KEY=your-api-key \
.venv/bin/uvicorn examples.fastapi.fastapi_integration:app --reload
```

---

## 4. Desktop Reference App (`examples/desktop/`)

Full-featured **PySide6 + qasync** desktop application with official HosteDay Dark/Light themes, live connectivity indicator, toast notifications, and complete Auth & User Dashboard flows:

```bash
cd hosteday_python
.venv/bin/pip install -e ./examples/desktop
.venv/bin/hosteday-desktop
```

### Firebase Web Config (`firebase-config.json`)

To enable Firebase configuration without modifying `hosteday_config.json`, download your official **`firebase-config.json`** from the **Web** section of your HosteDay dashboard and place it in either:

- `examples/desktop/firebase-config.json`, or
- `examples/desktop/web/firebase-config.json`

`HostedayConfig.from_file()` automatically discovers and merges `firebase-config.json` (`apiKey`, `appId`, `messagingSenderId`, `projectId`, `authDomain`, `storageBucket`, `measurementId`, `vapidKey`). See `examples/desktop/firebase-config.example.json` for the expected schema. Live desktop notifications are also bridged automatically over `Hosteday.realtime` (`private-user.{user_id}` and `announcements`) and surfaced via in-app toast banners and OS system tray notifications (`QSystemTrayIcon`).

---

## 5. Consumer Web App (`examples/web/`)

Responsive **HosteDay Web App** powered directly by `Hosteday.create_web_app(...)` with unified HosteDay Emerald Dark/Light themes, Arabic (RTL) & English (LTR) support, live auctions over WebSockets, product marketplace, Firebase Web Push (`firebase-messaging-sw.js`), and full profile management:

```bash
cd hosteday_python
.venv/bin/pip install -e ./examples/web
.venv/bin/hosteday-web
```
