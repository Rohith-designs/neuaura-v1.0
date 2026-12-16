# Waiter Application Test Results

## Executed in this workspace

| Check | Result | Notes |
| --- | --- | --- |
| `npm run build` from the repository root | Passed | TypeScript and Vite production build succeeded. Vite emitted a large-chunk warning; the generated JavaScript bundle was about 915 KB before gzip. |
| `npm run test:frontend` from the repository root | Passed | Vitest: 1 file, 2 tests passed. These tests are app-level tests, not dedicated waiter recording-flow tests. |
| Focused deterministic extraction checks | Passed | Thirteen parser cases using the seeded menu fixture passed with SQLAlchemy/database imports and application settings isolated. This only exercises deterministic extraction with fixture-shaped menu objects; it does not test the API, database persistence, connected LLMs, or audio. |
| Python syntax compilation of changed modules/tests | Passed previously | This is a syntax check, not execution of the backend tests. |

## Blocked or not run

- **Backend pytest:** Test collection was blocked when Windows Application Control denied loading SQLAlchemy’s compiled `sqlalchemy/sql/_util_cy.cp314-win_amd64.pyd`. The backend regression cases were not executed in this environment. The restriction was not bypassed.
- **Live provider checks:** Sarvam STT/translation/TTS and connected Gemini/OpenAI extraction were not called.
- **Browser and hardware checks:** No browser microphone permission/recording test, browser speech-recognition test, physical wearable capture, ESP-IDF build/flash, or waiter-to-kitchen end-to-end browser test was performed.
- **Focused UI coverage:** No dedicated tests were added for the waiter recording, translation, waveform, or feedback submission flows.

## Relevant regression coverage added

`backend/tests/test_neuaura_complete.py` now includes cases for empty audio, same-language translation, and multilingual order extraction including quantity corrections, split customizations, draft cancellation/update, availability questions, waiter confirmation, service requests, and feedback classification. These cases should be run with the backend suite in an environment where SQLAlchemy’s compiled extension can load.

The correct frontend test command is `npm run test:frontend` from the repository root. Running that command from `frontend` fails because it is a root-level npm script; inside `frontend`, use `npm test`.
