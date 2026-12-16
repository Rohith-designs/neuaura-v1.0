# Waiter Application Audit

## Scope

This audit covers the waiter application’s browser microphone path, speech/transcription feedback, multilingual translation, order extraction and drafts, and customer feedback capture. It does not certify physical wearable hardware, live external AI providers, or a full restaurant deployment.

## Findings and changes

- **Browser audio capture:** The waiter interface records from the browser microphone, encodes WAV audio, and sends it to the audio endpoint with `input_source=browser_mic`. Capture resumes the audio context, stops microphone tracks after setup failures or recording completion, and reports empty captures. The interface displays transcription errors and can use browser speech recognition where available.
- **Audio endpoint validation:** Empty audio and malformed WAV input are rejected instead of being treated as successful processing.
- **Order drafts:** Extraction can update an active draft only when its session, restaurant, waiter, and status match. The existing items are passed back into extraction, and waiter confirmation questions do not add items before customer confirmation.
- **Multilingual extraction:** Deterministic extraction handles mixed-language items, quantities/corrections, cancellations and replacements against an existing draft, per-item customizations, availability questions, and service requests alongside priced menu items. Connected LLM extraction uses existing-draft context but has not been live-verified.
- **Translation:** Requests with matching source and target languages use the identity path rather than calling a translation provider.
- **Feedback:** Waiters can record or enter customer feedback. A translation failure preserves the original feedback for persistence and reports the translation error rather than discarding the submission. The recording UI exposes progress and a live waveform.

## Limitations

- The waiter's capture source is the **browser microphone**. Pairing a simulated wearable does not connect the waiter page to physical wearable microphones; dual-MEMS hardware capture and firmware operation are not verified here.
- Browser speech recognition and speech synthesis depend on browser support and language availability. Their behavior is not covered by the current UI tests.
- Sarvam, Gemini, and OpenAI live requests were not verified in this audit. Deterministic extraction checks do not establish connected-provider behavior.
- Backend route/database regressions were added, but backend `pytest` could not collect in the current environment because Windows Application Control blocked SQLAlchemy’s compiled `_util_cy` extension. See [WAITER_TEST_RESULTS.md](./WAITER_TEST_RESULTS.md).
- No physical-device, multi-tab, or full waiter-to-kitchen browser end-to-end run was performed.

## Key implementation files

- [WaiterApp.tsx](../frontend/src/waiter/WaiterApp.tsx)
- [audioCapture.ts](../frontend/src/services/audioCapture.ts)
- [ai_endpoints.py](../backend/app/api/ai_endpoints.py)
- [engine.py](../backend/app/ai/extraction/engine.py)
- [orders_kitchen.py](../backend/app/api/orders_kitchen.py)
- [provider.py](../backend/app/ai/translation/provider.py)
- [analyzer.py](../backend/app/ai/sentiment/analyzer.py)
