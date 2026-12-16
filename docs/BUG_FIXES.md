# NEUAURA v1.1 — Bug Fixes & Root Cause Analysis

## 1. Duplicate Orders & Missing Round 2 Orders
- **Original Problem**: Adding Round 1 (Masala Dosa), confirming, returning to the assistant, adding Round 2 (Chicken Biryani), and confirming caused Round 2 to be dropped or flagged as a duplicate of Round 1.
- **Root Cause**:
  1. `frontend/src/waiter/WaiterApp.tsx` cleared `draftItems` after confirmation without generating a fresh submission `confirmKey`, causing subsequent rounds to reuse the prior `idempotency_key`.
  2. `backend/app/api/orders_kitchen.py` (`confirm_order`) returned `duplicate_prevented: True` whenever `Order.idempotency_key` existed without checking whether the payload matched, and computed `round_number` using row count rather than `max(round_number) + 1`.
- **Implemented Fix**:
  - Client-side per-session draft and submission key lifecycle extracted to `frontend/src/hooks/useOrderDraft.ts`: preserves `confirmKey` during retries, regenerates `confirmKey` on confirmation or discard, and maintains isolated drafts per session.
  - Server-side `payload_hash` verification (`compute_order_payload_hash` in `backend/app/services/order_billing.py`) returns `409 Conflict` when the same `idempotency_key` is reused with a conflicting payload, while genuine identical retries remain idempotent.
  - Added database `UniqueConstraint("session_id", "round_number", name="uq_order_session_round")` and `Order.payload_hash` on `Order` (`backend/app/models/entities.py`), using `max(round_number) + 1` with retry on unique collisions.

## 2. Order Item `UNAVAILABLE` Overwritten as `SERVED`
- **Original Problem**: Bulk order status updates (`READY`, `SERVED`) overwrote `UNAVAILABLE` items to `SERVED` and risked including non-servable items in totals.
- **Root Cause**: `update_order_status` in `backend/app/api/orders_kitchen.py` only skipped `CANCELLED` items during bulk status transitions, omitted state transition validation for items, and allowed divergent subtotal calculations across modules.
- **Implemented Fix**:
  - Centralized order and item state machines (`VALID_ORDER_TRANSITIONS`, `VALID_ITEM_TRANSITIONS`, `EXCLUDED_ITEM_STATUSES`, `TERMINAL_ITEM_STATUSES`) and billable subtotal calculation (`compute_order_subtotal_paise`, `collect_session_billable_lines`) in `backend/app/services/order_billing.py`.
  - Bulk updates strictly preserve `UNAVAILABLE`, `CANCELLED`, and `SERVED` item states and recompute order subtotals exclusively from billable items (`REJECTED` orders contribute `0` paise; cancelling all items auto-cancels the order).

## 3. Stale Bill Generation & Unbilled Late Rounds
- **Original Problem**: Ordering Masala Dosa (₹110), generating a ₹110 bill, adding Chicken Biryani (₹250), paying ₹110, and closing the table lost ₹250 of unbilled revenue.
- **Root Cause**: `Bill` had no version number, staleness flag, or fingerprint of underlying billable orders; late additions/cancellations did not invalidate existing bills, and payments/closures did not verify bill currency.
- **Implemented Fix**:
  - Added `version`, `is_stale`, `stale_reason`, and `orders_fingerprint` columns on `Bill` (`backend/app/models/entities.py`) and `bill_version` on `Payment`.
  - `sync_session_bill_staleness` automatically flags active bills as stale on new order confirmation or cancellation/unavailable updates and broadcasts `BILL_STALE` over WebSocket.
  - `POST /api/payments` blocks paying stale bills or outdated `bill_version` (`409 Conflict`). Regenerating increments `Bill.version`, preserves prior `SUCCEEDED` payments (`₹110`), and accurately computes `remaining_paise` (`₹250`).

## 4. Verified `SUCCEEDED` Payments Leaving Bill `PAYMENT_PENDING` / `₹0` Paid
- **Original Problem**: Verifying a `PENDING` payment as `SUCCEEDED` left the bill showing `PAYMENT_PENDING` and `paid_paise = 0`.
- **Root Cause**: `AsyncSessionLocal` is configured with `autoflush=False` (`backend/app/database/session.py`). In `backend/app/api/billing_payments.py`, `verify_payment` mutated `payment.status = target` before `_reconcile_bill` queried `Payment` rows without flushing first, so SQLAlchemy read the stale `PENDING` status.
- **Implemented Fix**:
  - Added `await db.flush()` at the start of `_reconcile_bill` and inside `verify_payment` right after status updates.
  - Enforced `PAYMENT_TRANSITIONS`, stable `payload_hash` check on `Payment.idempotency_key`, duplicate verification idempotency (`duplicate_callback_ignored`), overpayment prevention (both at initiation and verification), and integer paise storage throughout.

## 5. Premature / Non-Idempotent Table Session Closure
- **Original Problem**: Sessions could close with active orders, unbilled items, stale bills, or pending payments, and repeated close calls risked mutating timestamps or closing newly opened sessions.
- **Root Cause**: `close_session` in `backend/app/api/tables_sessions.py` did not validate all open-session blockers and re-ran closure mutations without checking `sess.status == "CLOSED"`.
- **Implemented Fix**:
  - `POST /api/sessions/{session_id}/close` is idempotent once `CLOSED` (`already_closed: True`, zero extra audit records, zero alteration of `ended_at` or subsequent sessions on that table).
  - Blocks active closure (`409 Conflict`) when unresolved orders (`NEW`/`ACCEPTED`/`PREPARING`/`READY`), unbilled chargeable items, missing/stale bills, unpaid balances (`remaining_paise > 0`), or `PENDING` payments exist.
  - Added explicit `POST /api/sessions/{session_id}/cancel` for legitimate empty-table cancellations.
  - Updated `frontend/src/cashier/CashierApp.tsx` to display clear stale-bill alerts, `Bill v{version}`, outstanding balances, and remove/disable close actions after closure.

## 6. Kitchen Timers Showing ~330 Minutes Immediately After Creation
- **Original Problem**: Newly created kitchen orders sometimes showed ~330 minutes elapsed immediately after creation in India (`IST = UTC+05:30`).
- **Root Cause**: SQLite `DateTime` returned naive datetimes without `+00:00`. API serialization via `.isoformat()` omitted timezone offsets, causing frontend `new Date(iso)` in `Asia/Kolkata` browsers to interpret UTC wall-clock timestamps as IST (+330 minutes ahead when diffed with UTC).
- **Implemented Fix**:
  - Added `UTCDateTime` `TypeDecorator`, `ensure_utc`, and `iso_utc` in `backend/app/database/session.py` across datetime columns and API serializers (`orders_kitchen.py`, `billing_payments.py`, `tables_sessions.py`, `feedback_analytics.py`, `devices.py`).
  - Added `frontend/src/utils/time.ts` (`parseUtcTimestamp`, `formatElapsedTimer`, `formatISTTime`, `formatISTDateTime`) ensuring both `+00:00` timestamps and legacy naive strings parse strictly as UTC and render in `Asia/Kolkata`.

## 7. Cross-Waiter `ORDER_READY` Notifications & Unauthorized Serve Actions
- **Original Problem**: Ready alerts reached unrelated waiters and allowed serving another waiter's table.
- **Root Cause**: `ws_manager.broadcast("notifications", "ORDER_READY", ...)` sent globally per restaurant without `user_id` scoping; `Notification` queries lacked user scoping; `update_order_status("SERVED")` skipped waiter ownership validation; `transfer_table` did not migrate unread notifications and pending service requests.
- **Implemented Fix**:
  - Scoped `ORDER_READY` WebSocket and `Notification` records to `assigned_waiter_id` unless `RestaurantSettings.shared_food_runner_mode` is explicitly enabled (`orders_kitchen.py`, `ws_manager.py`, `websockets.py`).
  - Enforced server-side ownership authorization on `SERVED` and item `CANCELLED` actions (`403 Forbidden` for unassigned waiters when shared runner mode is off).
  - `PATCH /api/tables/{table_id}/transfer` reassigns active orders, unread notifications, and pending service requests to `target_waiter_id` (`User.id`).

## 8. Multilingual AI Extraction Defects (Telugu, Hindi, Mixed, Readbacks, Splits)
- **Original Problem**: Single global quantity overrode per-item quantities in Telugu (`translation/provider.py`); readback confirmation duplicated items; multi-variant customizations merged into one line; Devanagari/Telugu correction markers (`नहीं`, `ledu`) and spice orders (`కారం తక్కువ`, `kam mirchi`, `karam ekkuva`) were missed; dish names like `Crispy Corn` triggered false `Crispy` modifiers.
- **Root Cause**: Hardcoded quantity overrides in `translation/provider.py`, ASCII-only `\b` word boundaries on Indic scripts, missing clause split on Devanagari `और` / Telugu `మరియు` / `అండ్`, and unmasked alias spans during modifier extraction.
- **Implemented Fix**:
  - Rewrote `backend/app/ai/translation/provider.py` Telugu clause translation to preserve per-clause quantities instead of global overrides and expanded Romanized Telugu/Hindi normalization.
  - Upgraded `backend/app/ai/extraction/engine.py` with Unicode boundary markers, Indic conjunction splitting, dish-span masking for modifiers (`Crispy Corn`), item-level `confidence`/`uncertain` metadata, structured `pipeline_stages` observability, and deterministic fallback if external providers fail.

## 9. Sentiment Analysis & Management Dashboard Inconsistencies
- **Original Problem**: `Mixed / Review Needed` stayed `0` despite flagged records; Live Ops & Tables and Feedback & Sentiment repeated identical JSX; charts lacked `<Legend />`; prep timing metrics were inconsistent; customer vs estimated ratings were blurred; `outlet_id` filters were omitted on several frontend dashboard queries.
- **Implemented Fix**:
  - Upgraded `backend/app/ai/sentiment/analyzer.py` and `feedback_analytics.py` with 10 explicit aspect dimensions, waiter-question stripping, `needs_improvement` detection, separate `customer_average_rating` vs `estimated_average_rating`, `pending_review_count`, standardized 4 timing definitions + sample sizes, and consistent `outlet_id` filtering across all analytics endpoints.
  - Refactored `frontend/src/management/ManagementApp.tsx` to make `live_ops`, `tables`, `feedback`, and `sentiment` distinct operational modules, gate inactive queries with `enabled`, add `<Legend />` to charts, and sync `pending_review_count`.

## 10. Implicit Recording Consent, Empty Alembic Migration & Mobile Import Errors
- **Original Problem**: Mobile granted recording consent automatically (`consent_status` bypassed); backend accepted voice audio without verifying `GRANTED` consent; initial Alembic migration was empty (`pass`); `mobile/App.tsx` and `mobile/src/api.ts` failed TypeScript compilation.
- **Implemented Fix**:
  - Enforced `PENDING` default consent across sessions, strict backend `403` enforcement on `/api/orders/extract` (voice sources) and `/api/audio/process` until `GRANTED`, withdrawal + transcript deletion (`DELETE /api/privacy/sessions/{session_id}/transcripts`) + retention purge (`POST /api/privacy/retention/purge`), and removed auto-consent from `mobile/App.tsx` and added `ConsentBanner` in web.
  - Populated `backend/migrations/versions/48c23f6215f8_initial_schema.py` and added `7a9d3c1e2f4b_v1_1_reliability_and_billing.py` plus non-destructive `ensure_v1_1_schema` (`schema_sync.py`); disabled auto demo seeding when `NEUAURA_MODE != demo` in `production`.
  - Fixed imports and `typeRoots` in `mobile/App.tsx`, `mobile/src/api.ts`, and `mobile/tsconfig.json`, and `typeRoots` in `frontend/tsconfig.json`.
