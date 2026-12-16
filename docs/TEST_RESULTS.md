# NEUAURA v1.1 — Automated Test & Build Results

All checks below were executed cleanly against the final NEUAURA v1.1 codebase.

## Summary Matrix

| Suite / Check | Command | Result | Scope & Isolation Notes |
| :--- | :--- | :--- | :--- |
| Full Backend Test Suite | `node scripts/run-tests.mjs --backend` | **87 passed, 0 failed** (`124.53s`, exit `0`) | Covers all 68 baseline tests + 18 v1.1 isolated regression tests + 1 deterministic 105-case AI benchmark (`NEUAURA_MODE=demo`, API keys cleared in `conftest.py`) |
| v1.1 Isolated Regression Suite | `backend\.venv\Scripts\python.exe -m pytest backend\tests\test_v1_1_regressions.py -v` | **18 passed** (included in 87 above) | Runs on isolated per-test SQLite copies inside pytest `tmp_path`; never resets or modifies `backend/neuaura.db` |
| Multilingual Deterministic AI Benchmark | `backend\.venv\Scripts\python.exe -m pytest backend\tests\test_ai_multilingual_benchmark.py -s -v` | **1 passed — 105 / 105 exact** (included in 87 above) | Measures offline deterministic extraction across Telugu, Hindi, English, mixed & Romanized utterances (`fixtures/multilingual_eval_100.json`); excludes live STT/LLM APIs |
| Frontend Unit Tests | `npm --prefix frontend test` | **2 files / 5 tests passed** (`17.20s`, exit `0`) | `src/App.test.tsx` (2 tests) & `src/utils/time.test.ts` (3 tests) |
| Frontend Production Build | `npm --prefix frontend run build` | **Passed** (`tsc -b && vite build`, `✓ built in 29.48s`, exit `0`) | Full TypeScript verification + lazy route chunking (`ManagementApp`, `WaiterApp`, `CashierApp`, `KitchenApp`, etc.) |
| Mobile TypeScript Validation | `npx --prefix mobile tsc -p mobile/tsconfig.json --noEmit` | **Passed** (`0` errors, exit `0`) | Type-checks `mobile/App.tsx`, `mobile/src/api.ts`, and `shared/api-contracts.ts` |

## 28-Scenario v1.1 Regression Coverage ([test_v1_1_regressions.py](file:///C:/Users/adaka/Desktop/NEUAURA/HYD/neuaura-one/backend/tests/test_v1_1_regressions.py))

1. Multi-round orders (Round 1 Masala Dosa ₹110 + Round 2 Chicken Biryani ₹250 -> Total ₹360, 2 tickets, 0 duplicates).
2. Duplicate submission prevention & `409 Conflict` on mismatched payload reusing same `idempotency_key`.
3. Idempotent network retry preserving original `Order.id` and `duplicate_prevented: True`.
4. Concurrent waiter conflict (`409` on duplicate active session for occupied table) & distinct round increments.
5. Table transfer (`PATCH /api/tables/{table_id}/transfer`) migrating active orders, unread notifications & pending service requests.
6. `UNAVAILABLE` item preservation during bulk `READY` / `SERVED` order transitions (`is_billable: False`).
7. Partial item `CANCELLED` updates, centralized subtotal recomputation & `REJECTED` round billing exclusion.
8. Late order addition invalidating active bill (`is_stale: True`, `BILL_STALE` WS), blocking stale payment (`409`), and regenerating bill `v2` preserving ₹110 prior payment with ₹250 balance.
9. Partial & split payments (`CASH` + `UPI` + `CARD`).
10. Pending payment reconciliation (`PENDING` -> `SUCCEEDED` immediately updating `paid_paise` with `autoflush=False` flush).
11. Duplicate payment verification callbacks (`duplicate_callback_ignored: True`, no double credit).
12. Overpayment rejection (`400`/`409`).
13. Session closure blocking (`409`) on active orders, unbilled items, stale bills, unpaid balances, and pending payments.
14. Explicit empty-session cancellation (`POST /api/sessions/{id}/cancel`).
15. Idempotent repeated closure preserving single timestamp and single audit entry without closing a newly opened session on the same table.
16. Timezone-aware `+00:00` UTC timestamps & elapsed `< 60s` (`test_16` + Vitest `time.test.ts`).
17. Waiter `ORDER_READY` notification isolation & `SERVED` role/ownership enforcement (`shared_food_runner_mode=False`).
18. Explicit recording consent (`PENDING` -> `403` on voice extract & STT, `GRANTED` allows, withdrawal blocks, `DELETE /api/privacy/sessions/{id}/transcripts` cleans up).
19. Parametric multilingual extraction tests (Telugu, Hindi, English, mixed quantities, `"make that"`, `"cancel one"`, `"one more"`, Telugu waiter recap deduplication, English & Telugu split customizations).
20. 10-category sentiment analysis (`"delicious"`, `"too spicy"`, `"friendly"`, `"took too long"`, `"could be improved"`) + dashboard `pending_review_count` and standardized timing key parity.
21. Alembic `upgrade head` against both a blank temporary SQLite database and a simulated pre-v1.0 schema missing v1.1 columns while preserving existing rows.
