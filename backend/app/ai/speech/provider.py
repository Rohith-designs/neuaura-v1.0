import base64
import io
import math
import struct
import wave
from typing import Optional

import httpx

from app.ai.translation.provider import detect_language
from app.config import get_settings

settings = get_settings()

LANGUAGE_CODE_MAP = {
    "auto": "unknown",
    "en": "en-IN",
    "te": "te-IN",
    "hi": "hi-IN",
    "te-en": "te-IN",
    "hi-en": "hi-IN",
}


async def transcribe_audio(
    *,
    audio_bytes: Optional[bytes] = None,
    filename: str = "audio.wav",
    manual_transcript: Optional[str] = None,
    language: str = "auto",
    source: str = "manual",
    is_simulated_sample: bool = False,
) -> dict:
    """
    Provider-independent Speech-to-Text.
    - Connected mode with SARVAM_API_KEY: sends audio to Sarvam AI STT (saaras:v3).
    - Connected mode with faster_whisper: runs local faster-whisper if installed.
    - Demo mode / manual input / browser Web Speech API: preserves provenance honestly.
    """
    if manual_transcript and manual_transcript.strip():
        text = manual_transcript.strip()
        detected = detect_language(text) if language == "auto" else language
        provider = (
            "demo_sample"
            if is_simulated_sample
            else ("browser_speech_api" if source == "browser_speech" else "manual_input")
        )
        return {
            "transcript": text,
            "language": detected,
            "confidence": 1.0 if provider == "manual_input" else 0.92,
            "provider": provider,
            "is_simulated": is_simulated_sample or settings.is_demo_mode,
        }

    if not audio_bytes:
        raise ValueError("Either audio bytes or transcript text must be provided.")

    use_sarvam = settings.SPEECH_PROVIDER in ("auto", "sarvam") and bool(settings.SARVAM_API_KEY)
    if use_sarvam:
        headers = {"api-subscription-key": settings.SARVAM_API_KEY}
        data = {
            "model": settings.SARVAM_STT_MODEL,
            "language_code": LANGUAGE_CODE_MAP.get(language, "unknown"),
        }
        files = {"file": (filename, audio_bytes, "audio/wav")}
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{settings.SARVAM_BASE_URL}/speech-to-text",
                headers=headers,
                data=data,
                files=files,
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"Sarvam STT failed ({resp.status_code}): {resp.text}")
        res_json = resp.json()
        transcript = res_json.get("transcript", "").strip()
        lang_out = res_json.get("language_code") or (
            detect_language(transcript) if transcript else language
        )
        return {
            "transcript": transcript,
            "language": lang_out,
            "confidence": res_json.get("language_probability"),
            "provider": "sarvam",
            "is_simulated": False,
        }

    # Optional faster-whisper local adapter
    if settings.SPEECH_PROVIDER in ("auto", "faster_whisper"):
        try:
            from faster_whisper import WhisperModel  # type: ignore
            import tempfile

            with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp:
                tmp.write(audio_bytes)
                tmp.flush()
                model = WhisperModel(settings.WHISPER_MODEL_SIZE, device="cpu", compute_type="int8")
                segments, info = model.transcribe(tmp.name)
                transcript = " ".join(seg.text.strip() for seg in segments).strip()
                return {
                    "transcript": transcript,
                    "language": info.language or language,
                    "confidence": round(float(info.language_probability), 3),
                    "provider": "faster_whisper",
                    "is_simulated": False,
                }
        except ImportError:
            pass

    if not settings.is_demo_mode:
        raise RuntimeError(
            "Connected mode requires SARVAM_API_KEY or faster-whisper installed for raw audio transcription."
        )

    # In Demo Mode without STT credentials, return honest signal notice instead of fabricating speech
    return {
        "transcript": "",
        "language": language if language != "auto" else "en",
        "confidence": None,
        "provider": "demo_audio_captured_no_stt",
        "is_simulated": True,
        "notice": (
            "Audio preprocessed successfully, but no live STT API key is configured. "
            "Use browser speech input, manual transcript, or a labelled sample conversation."
        ),
    }


def _generate_chime_wav_base64(duration_ms: int = 240, freq_hz: float = 520.0) -> str:
    sr = 16000
    n = int(sr * duration_ms / 1000)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n):
            env = math.sin(math.pi * i / n)
            sample = int(8000 * env * math.sin(2 * math.pi * freq_hz * i / sr))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))
    return base64.b64encode(buf.getvalue()).decode("ascii")


async def synthesize_speech(*, text: str, language: str = "en", speaker_voice: Optional[str] = None) -> dict:
    """
    Provider-independent Text-to-Speech.
    - Connected mode with SARVAM_API_KEY: calls Sarvam Bulbul TTS.
    - Demo mode: delegates spoken playback to browser Web Speech API (speechSynthesis)
      plus provides an audible confirmation chime WAV fallback.
    """
    if settings.SARVAM_API_KEY:
        headers = {"api-subscription-key": settings.SARVAM_API_KEY, "Content-Type": "application/json"}
        payload = {
            "text": text,
            "target_language_code": LANGUAGE_CODE_MAP.get(language, "en-IN"),
            "model": settings.SARVAM_TTS_MODEL,
            "speaker": speaker_voice or "shubh",
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(f"{settings.SARVAM_BASE_URL}/text-to-speech", headers=headers, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"Sarvam TTS failed ({resp.status_code}): {resp.text}")
        data = resp.json()
        audios = data.get("audios") or []
        return {
            "audio_base64": audios[0] if audios else None,
            "mime_type": "audio/wav",
            "use_browser_tts": False,
            "language": LANGUAGE_CODE_MAP.get(language, "en-IN"),
            "text": text,
            "provider": "sarvam",
            "is_simulated": False,
        }

    return {
        "audio_base64": _generate_chime_wav_base64(),
        "mime_type": "audio/wav",
        "use_browser_tts": True,
        "language": LANGUAGE_CODE_MAP.get(language, "en-IN"),
        "text": text,
        "provider": "browser_web_speech_fallback",
        "is_simulated": True,
    }
