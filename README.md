# NEUAURA v1.1 — Every conversation. Connected.

NEUAURA is an AI-powered wearable restaurant service and intelligence platform built for Indian casual dining restaurants (currency: `INR`, timezone: `Asia/Kolkata`, languages: English, Telugu, Hindi, and code-mixed conversations).

## Release v1.1 Documentation

- [V1_1_IMPLEMENTATION_REPORT.md](file:///C:/Users/adaka/Desktop/NEUAURA/HYD/neuaura-one/docs/V1_1_IMPLEMENTATION_REPORT.md) — Architecture, security & reliability upgrades
- [BUG_FIXES.md](file:///C:/Users/adaka/Desktop/NEUAURA/HYD/neuaura-one/docs/BUG_FIXES.md) — Original issues, root causes & fixes
- [TEST_RESULTS.md](file:///C:/Users/adaka/Desktop/NEUAURA/HYD/neuaura-one/docs/TEST_RESULTS.md) — Automated verification & build matrix
- [AI_ACCURACY_REPORT.md](file:///C:/Users/adaka/Desktop/NEUAURA/HYD/neuaura-one/docs/AI_ACCURACY_REPORT.md) — 105-conversation deterministic multilingual benchmark
- [PILOT_READINESS.md](file:///C:/Users/adaka/Desktop/NEUAURA/HYD/neuaura-one/docs/PILOT_READINESS.md) — Pilot checklist & readiness classification
- [KNOWN_LIMITATIONS.md](file:///C:/Users/adaka/Desktop/NEUAURA/HYD/neuaura-one/docs/KNOWN_LIMITATIONS.md) — External provider & physical hardware requirements

## Applications Included

- **Waiter Application (`/waiter`)**: Mobile-first one-handed web app (plus Android-first Expo React Native app in `mobile/`) with shift management, wearable pairing, table sessions, voice consent gate, 4 assistant modes (Order, Two-Way Translation, Feedback, Service Requests), editable order drafts, and real-time kitchen alerts.
- **Kitchen Display System (`/kitchen`)**: Real-time WebSocket-driven ticket board (`NEW → ACCEPTED → PREPARING → READY → SERVED`), item-level readiness, 86/unavailability toggle, delay flags, and printable KOT.
- **Cashier & Billing App (`/cashier`)**: Multi-round itemized billing (integer paise), configurable taxes/zero-tax demo mode, split payments (`UPI`, `CASH`, `CARD`), duplicate callback protection, downloadable PDF receipts, POS simulator, and session closure.
- **Wearable Device Simulator (`/simulator`)**: Interactive NEUAURA One badge with dual MEMS mic capture, physical multifunction button, RGB LED states, vibration animations, fault simulation, and real-time audio DSP & noise suppression lab.
- **Restaurant Management Dashboard (`/management`)**: Collapsible sidebar across 17 operational modules, database-driven Recharts analytics, menu & CSV import, employee & wearable management, sentiment review, AI insights, onboarding, and CSV/PDF reports.
- **Platform Admin (`/admin`)**: Integration mode status, demo transaction isolation reset, and audit logs.
- **Customer QR Feedback (`/feedback/public/:token`)**: Session-scoped expiring customer feedback web interface.
- **ESP32-S3 Firmware (`firmware/`)**: Modular ESP-IDF C++ firmware for dual I2S MEMS microphones, WebSocket binary streaming, button debouncing, RGB LEDs, and haptics.

## Run on a New Computer

The repository root contains the web app, backend, firmware, mobile app, and setup scripts. You do not need Docker. The first start creates a local Python environment, installs dependencies, copies the demo configuration, and initializes a local SQLite database.

### Prerequisites

- Git
- Python 3.11 or newer
- Node.js 20 LTS or newer (npm is included)

### Clone and start

```bash
git clone https://github.com/Rohith-designs/neuaura-v1.0.git
cd neuaura-v1.0
```

On Windows, run from PowerShell:

```powershell
.\scripts\start.ps1
```

If PowerShell blocks local scripts, run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

On macOS or Linux, run:

```bash
bash ./scripts/start.sh
```

The scripts install backend and frontend dependencies, create `.env` from `.env.example` if needed, initialize demo data, and start both services. Leave the terminal open while using the app:

- Frontend: `http://localhost:5173`
- Backend API docs: `http://localhost:8000/docs`

Demo mode works without provider API keys. For live AI providers, add the relevant keys to the local `.env` file. Never commit `.env`.

### Optional: Mobile app

The Expo mobile app is separate from the web startup:

```bash
npm --prefix mobile ci
npm --prefix mobile start
```

Use the Expo instructions shown in the terminal to launch it on an emulator or device. Android emulators use `10.0.2.2` to reach services running on the host computer.

## Service URLs

- Frontend Web Suite: `http://localhost:5173`
- Backend FastAPI + OpenAPI Docs: `http://localhost:8000/docs`
- Health Endpoint: `http://localhost:8000/api/health`

## Demo Login Accounts (`NEUAURA_MODE=demo`)

Use the **Development Role Selector** on `http://localhost:5173/` or sign in manually:

| Role | Username | Password | Default Route |
| :--- | :--- | :--- | :--- |
| Waiter | `waiter` | `Waiter@123` | `/waiter` |
| Waiter 2 | `waiter2` | `Waiter@123` | `/waiter` |
| Kitchen Staff | `kitchen` | `Kitchen@123` | `/kitchen` |
| Cashier | `cashier` | `Cashier@123` | `/cashier` |
| Restaurant Manager | `manager` | `Manager@123` | `/management` |
| Restaurant Owner | `owner` | `Owner@123` | `/management` |
| Platform Admin | `admin` | `Admin@123` | `/admin` |

## Database Migrations

Upgrade existing SQLite or PostgreSQL databases safely without losing data:

```bash
cd backend
python -m alembic upgrade head
```

Demo data is seeded only when running in demo mode (`NEUAURA_MODE=demo`) or non-production environments; production startup (`APP_ENV=production` with `NEUAURA_MODE != demo`) skips automatic demo seeding.

## Testing

```bash
npm run test:backend
npm run test:frontend
npm --prefix frontend run build
npx --prefix mobile tsc -p mobile/tsconfig.json --noEmit
```
