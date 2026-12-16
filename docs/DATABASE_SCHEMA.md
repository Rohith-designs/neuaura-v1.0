# NEUAURA Database Schema

Defined in `backend/app/models/entities.py` and managed via Alembic (`backend/migrations/`).

## Core Entity Groups

1. **Tenant & Config**: `restaurants`, `outlets`, `restaurant_settings`
2. **RBAC & Staff**: `roles`, `permissions`, `users`, `employees`, `shifts`
3. **Wearables**: `devices`, `device_assignments`, `device_events`
4. **Floor & Visits**: `table_sections`, `restaurant_tables`, `service_sessions` (partial unique index `uq_active_session_per_table` prevents concurrent active sessions on the same table)
5. **Menu**: `menu_categories`, `menu_items`, `menu_aliases`, `menu_variants`, `menu_modifiers`, `item_availability`
6. **AI & Consent**: `consent_records`, `conversations`, `conversation_messages`, `audio_processing_events`, `translations`
7. **Orders & Kitchen**: `order_drafts`, `orders` (unique `idempotency_key`), `order_items`, `order_item_modifiers`, `order_status_history`, `kitchen_tickets`
8. **Service & Billing**: `service_requests`, `bills`, `bill_items`, `payments` (unique `idempotency_key` & `payment_reference`), `payment_events`
9. **Feedback & BI**: `feedback`, `feedback_aspects`, `sentiment_results`, `notifications`, `pos_integrations`, `integration_logs`, `ai_insights`, `audit_logs`

## Design Invariants

- All monetary values stored as **integer paise** (`100 paise = ₹1`).
- Timestamps stored in UTC internally (`utcnow()`), formatted as `Asia/Kolkata` in the UI.
- Analytics queries aggregate each table independently (`Payment`, `Bill`, `Order`, `KitchenTicket`, `ServiceSession`) to prevent join-induced double counting.
