# NEUAURA Testing Guide

## Automated Test Suites

1. **Backend & Full 20-Step Acceptance Test (`backend/tests/test_neuaura_complete.py`)**:
   ```bash
   npm run test:backend
   ```
   Covers:
   - Menu seed verification (64 items, INR paise pricing)
   - Complete 20-step end-to-end restaurant workflow (Waiter login → NEU-001 pairing → Table 05 session → Consent → Hindi-English extraction ₹660 → Double-click idempotency → Kitchen `NEW→ACCEPTED→PREPARING→READY` → Waiter alert & `TWO_SHORT` vibration → `SERVED` → Round 2 ₹80 → Mixed Telugu-English feedback → ₹740 bill & PDF receipt → UPI ₹500 + Cash ₹240 split payment → Session close → Analytics overview verification → App restart persistence → Post-session QR feedback)
   - Edge cases: Telugu-English mixed speech, mid-utterance quantity correction, ambiguous dish clarification, unavailable dish handling, conflicting waiter session (`409`), refused voice consent, RBAC `403`, and real WAV audio DSP processing.

2. **Frontend Unit Tests (`frontend/src/App.test.tsx`)**:
   ```bash
   npm run test:frontend
   ```

3. **Combined Test Runner**:
   ```bash
   npm test
   ```

## Waiter Application Verification

The waiter-specific implementation status and the checks completed for the browser microphone, translation, feedback, and order-draft flows are documented in [WAITER_BUILD_STATUS.md](./WAITER_BUILD_STATUS.md) and [WAITER_TEST_RESULTS.md](./WAITER_TEST_RESULTS.md). Backend tests could not be collected in the current Windows environment because Application Control blocked a SQLAlchemy compiled extension; this limitation does not mean those tests passed. See [WAITER_AUDIT.md](./WAITER_AUDIT.md) for scope and known limitations.
