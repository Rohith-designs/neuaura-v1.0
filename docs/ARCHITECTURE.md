# NEUAURA V1.0 System Architecture

```
+-------------------------------------------------------------------+
|                   Frontend Web Applications (React/Vite)           |
|  /waiter  |  /kitchen  |  /cashier  |  /simulator  |  /management |
|  /admin   |  /feedback/public/:token                              |
+------------------------------+------------------------------------+
                               | REST (JSON) + WebSockets (/ws/*)
+------------------------------v------------------------------------+
|                   FastAPI Backend (backend/app)                    |
|  Auth/RBAC | Menu | Tables/Sessions | Orders/KDS | Billing/POS    |
|  Feedback/Sentiment | Analytics/Insights | Audio DSP & AI Engine  |
+------------------------------+------------------------------------+
                               | SQLAlchemy 2.x Async ORM
+------------------------------v------------------------------------+
|           SQLite (local dev) / PostgreSQL (production)            |
+-------------------------------------------------------------------+

Hardware & Mobile Edge:
- ESP32-S3 Firmware (`firmware/`) -> WebSocket binary 16kHz PCM -> `/ws/device`
- React Native Expo Waiter App (`mobile/`) -> REST + WebSocket API
```

## Real-Time WebSocket Channels

- `/ws/device`: Binary audio frames + JSON heartbeats, LED commands, vibration alerts.
- `/ws/audio`: Live audio frame telemetry.
- `/ws/waiter`: Order status updates, device updates, service requests, table transfers.
- `/ws/kitchen`: New confirmed orders (`ORDER_CREATED`), status & item prep updates.
- `/ws/notifications`: High-priority `ORDER_READY` notifications.
- `/ws/management`: Live sales, session, payment, and feedback events.
