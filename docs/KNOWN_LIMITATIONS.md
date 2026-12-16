# NEUAURA v1.1 — Known Limitations & Validation Requirements

This document records remaining software limitations, external dependencies, and hardware/network validations still required outside automated offline tests.

## 1. External Provider Dependencies (Unverified Live in Offline Environment)
- **Live Speech-to-Text (`Sarvam Saaras v3`, `Faster-Whisper`, Web Speech)**: Tested only via simulated/deterministic adapters in CI (`SARVAM_API_KEY`, `GEMINI_API_KEY`, and `OPENAI_API_KEY` are unset in test runs). Live noisy-dining transcription Word Error Rate (WER) for Hyderabad Telugu/Hindi/Indian-English accents must be measured with live credentials in restaurant trials.
- **Live LLM Order Extraction (`Gemini 2.5 Flash`, `OpenAI GPT-4o-mini`)**: Schema grounding, fallback handling, and retry logic are implemented, while live API latency and edge-case prompt behavior require credentialed validation.
- **Live Payment Gateway (`Razorpay` / POS Webhook Signatures)**: All payment flows run against the deterministic internal `simulator` provider. Production gateway webhook HMAC verification, asynchronous UPI callbacks, and refund webhooks have not processed real transactions.

## 2. Physical Hardware & Embedded Constraints
- **ESP32-S3 Wearable Firmware (`firmware/`)**: Left unmodified per v1.1 release boundary. Physical dual I2S MEMS noise floor, BLE/Wi-Fi reconnection stability under kitchen interference, battery discharge curves, and haptic/LED latency require bench and floor hardware testing.

## 3. Database & Scale Considerations
- **SQLite vs PostgreSQL Concurrency**: Automated tests and local runs target SQLite (`aiosqlite`) with WAL mode. Although Alembic migrations (`48c23f6215f8`, `7a9d3c1e2f4b`) and `schema_sync.py` support PostgreSQL dialect inspection (`sa.inspect`), high-concurrency multi-worker row locking (`FOR UPDATE`) on PostgreSQL has not been stress-tested against a live PostgreSQL instance.

## 4. Deterministic NLP Scope
- The offline deterministic extractor handles curated restaurant vocabulary, common Indian dish aliases, bilingual numerals, corrections, cancellations, split customizations, and readbacks with high precision on grounded menu items. Novel colloquialisms, out-of-menu dishes, or multi-sentence pronoun coreferences beyond current menu aliases still require a live LLM provider or waiter manual confirmation.

## 5. Mobile & Web Test Environment
- Mobile changes (`mobile/App.tsx`, `mobile/src/api.ts`, `mobile/tsconfig.json`) passed TypeScript type-checking (`tsc --noEmit`), while runtime Expo bundle execution on an Android emulator or physical device was not run in this environment.
- In tightly restricted Windows sandboxes, Vitest's parent-directory `jsdom` lookup can emit a benign `EPERM` probe error outside the workspace; running `npm --prefix frontend test` in a normal workspace terminal exits `0` cleanly.
