# NEUAURA API Documentation

Interactive OpenAPI/Swagger documentation is served automatically at `http://localhost:8000/docs`.

## Key REST Endpoints

- **System**: `GET /api/health`
- **Auth**: `POST /api/auth/login`, `POST /api/auth/demo-login`, `POST /api/auth/logout`, `GET /api/auth/me`, `PATCH /api/auth/profile`
- **Onboarding & Staff**: `GET /api/restaurants/current`, `POST /api/restaurants/onboarding`, `PATCH /api/restaurants/settings`, `GET/POST /api/outlets`, `GET/POST/PATCH /api/employees`, `POST /api/shifts/start`, `GET /api/audit-logs`
- **Devices**: `GET /api/devices`, `POST /api/devices/register`, `POST /api/devices/pair`, `POST /api/devices/{code}/unpair`, `POST /api/devices/{code}/event`, `GET /api/devices/{code}/logs`
- **Tables & Sessions**: `GET /api/tables`, `POST /api/sessions`, `GET /api/sessions/{id}`, `POST /api/sessions/{id}/consent`, `POST /api/sessions/{id}/close`, `PATCH /api/tables/{id}/transfer`, `GET/POST/PATCH /api/service-requests`
- **Menu**: `GET /api/menu`, `POST /api/menu/items`, `PATCH/DELETE /api/menu/items/{id}`, `POST /api/menu/import-csv`, `POST /api/menu/items/{id}/image`
- **AI & Audio**: `POST /api/audio/process`, `POST /api/transcribe`, `POST /api/translate`, `POST /api/translate-message`, `POST /api/speak`, `GET /api/ai/samples`
- **Orders & Kitchen**: `POST /api/orders/extract`, `POST /api/orders/confirm`, `GET /api/orders`, `GET /api/kitchen/orders`, `PATCH /api/orders/{id}/status`, `PATCH /api/orders/{id}/items/{item_id}`, `GET /api/notifications`
- **Billing & POS**: `POST /api/bills/generate`, `GET /api/bills/{id}`, `GET /api/bills/{id}/receipt.pdf`, `POST /api/payments`, `POST /api/payments/verify`, `GET /api/pos/status`, `POST /api/pos/sync-menu`
- **Feedback & Analytics**: `POST /api/feedback`, `POST /api/feedback/analyze`, `GET /api/feedback/qr/{session_id}`, `GET/POST /api/feedback/public/{token}`, `PATCH /api/feedback/{id}/override-sentiment`, `GET /api/analytics/{overview,sales,menu,service,feedback,employees,devices,insights}`, `GET /api/reports/export.csv`, `GET /api/reports/daily.pdf`
