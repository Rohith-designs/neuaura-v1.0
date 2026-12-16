# NEUAURA AI & Audio Processing Pipeline

## Pipeline Stages

1. **Audio Capture**: Browser `MediaDevices` / Web Audio API (16 kHz mono WAV) or ESP32-S3 dual I2S MEMS stream (`/ws/device`).
2. **DSP Normalization & Noise Suppression (`backend/app/ai/audio/processor.py`)**:
   - Dual-channel beam-sum averaging (when stereo MEMS input is provided)
   - Linear resampling to 16 kHz 16-bit signed mono PCM
   - Frame-based spectral noise gate (`20 ms` frames, percentile noise floor estimation, FFT spectral attenuation)
   - Energy-based Voice Activity Detection (VAD) returning speech segment intervals
   - Real measurements only: `rms_db_before`, `rms_db_after`, `clipping_detected`, `processing_latency_ms`
   - Evaluates WebRTC browser AEC/NS/AGC + local spectral gate + optional `faster-whisper`; RNNoise native C library is not bundled in V1.0 local Python and is noted as an optional future native extension.
3. **Speech Recognition & TTS (`backend/app/ai/speech/provider.py`)**:
   - Connected mode: Sarvam AI (`saaras:v3` STT, `bulbul:v3` TTS) or optional `faster-whisper`.
   - Demo mode: Browser Web Speech API (when supported), editable manual transcript, and clearly labelled sample conversations.
4. **Multilingual Translation (`backend/app/ai/translation/provider.py`)**:
   - Connected mode: Sarvam AI (`mayura:v1`).
   - Demo mode: Unicode script & romanized Telugu/Hindi detector + phrase/glossary translation engine.
5. **Menu-Grounded Order Extraction (`backend/app/ai/extraction/engine.py`)**:
   - Dynamically loads the restaurant's active `MenuItem`, `MenuAlias`, `MenuVariant`, and `MenuModifier` records.
   - Connected mode: Gemini (`gemini-2.5-flash`) or OpenAI (`gpt-4o-mini`) structured JSON validated against DB records.
   - Demo mode / fallback: Deterministic multilingual parser supporting English/Hindi/Telugu numerals, per-dish customization splitting, mid-utterance quantity corrections, cancellations, unavailable dish detection, ambiguity clarification prompts, service request separation, and feedback separation.
   - Prices always originate from DB `MenuItem.price_paise`. Waiter confirmation is mandatory before order creation.
6. **Sentiment & Insights (`backend/app/ai/sentiment/analyzer.py`, `backend/app/ai/insights/generator.py`)**:
   - Clause-level contrast splitting (`kani`, `lekin`, `but`) + aspect categorization (`food_quality`, `service_speed`, etc.) + cross-check with measured kitchen order timestamps.
   - Insights strictly report DB counts, sample sizes, and time ranges.
