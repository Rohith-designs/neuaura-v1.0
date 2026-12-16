import json
import wave
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audio.processor import process_audio_bytes
from app.ai.speech.provider import synthesize_speech, transcribe_audio
from app.ai.translation.provider import translate_text
from app.authentication.security import enforce_restaurant_scope, get_current_user
from app.config import get_settings
from app.database.session import get_db
from app.models import AudioProcessingEvent, Conversation, ConversationMessage, ServiceSession, Translation, User
from app.schemas.common import SpeakRequest, TranscribeRequest, TranslateRequest

router = APIRouter(prefix="/api", tags=["AI Audio, Speech & Translation"])
settings = get_settings()
FIXTURES_DIR = Path(__file__).resolve().parent.parent.parent.parent / "fixtures"


@router.get("/ai/samples")
async def list_sample_conversations(current_user: User = Depends(get_current_user)):
    sample_file = FIXTURES_DIR / "sample_conversations.json"
    if not sample_file.exists():
        return []
    return json.loads(sample_file.read_text(encoding="utf-8"))


@router.post("/audio/process")
async def process_audio_endpoint(
    file: UploadFile = File(...),
    noise_suppression_method: str = Form("spectral_gate_vad"),
    sample_rate_hz: int = Form(16000),
    channels: int = Form(1),
    session_id: Optional[str] = Form(None),
    input_source: str = Form("browser_mic"),
    run_stt: bool = Form(True),
    language: str = Form("auto"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    valid_session_id = None
    if session_id:
        session = (
            await db.execute(
                select(ServiceSession).where(
                    ServiceSession.id == session_id,
                    ServiceSession.restaurant_id == rest_id,
                )
            )
        ).scalar_one_or_none()
        valid_session_id = session.id if session else None
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Audio file is empty")
    max_bytes = settings.MAX_AUDIO_UPLOAD_MB * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise HTTPException(status_code=413, detail="Audio payload exceeds maximum upload size")

    try:
        proc = process_audio_bytes(
            raw_bytes,
            sample_rate_hz=sample_rate_hz,
            channels=channels,
            noise_suppression_method=noise_suppression_method,
        )
    except (EOFError, ValueError, wave.Error) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid audio file: {exc}") from exc
    if proc.duration_ms == 0:
        raise HTTPException(status_code=400, detail="Audio file contains no samples")

    stt_res = None
    if run_stt and proc.normalized_pcm_bytes:
        # Wrap normalized PCM in WAV header for STT adapters
        import io

        wav_buf = io.BytesIO()
        with wave.open(wav_buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(proc.normalized_pcm_bytes)
        try:
            stt_res = await transcribe_audio(audio_bytes=wav_buf.getvalue(), language=language, source=input_source)
        except Exception as exc:
            stt_res = {"transcript": "", "provider": "error", "error": str(exc)}

    event = AudioProcessingEvent(
        restaurant_id=rest_id,
        session_id=valid_session_id,
        input_source=input_source,
        noise_suppression_method=noise_suppression_method,
        sample_rate_hz=proc.sample_rate_hz,
        channels=proc.channels,
        duration_ms=proc.duration_ms,
        processing_latency_ms=proc.processing_latency_ms,
        rms_db_before=proc.rms_db_before,
        rms_db_after=proc.rms_db_after,
        speech_segments_count=len(proc.speech_segments),
        clipping_detected=proc.clipping_detected,
        processed_transcript=stt_res.get("transcript") if stt_res else None,
        provider=stt_res.get("provider", "local_dsp") if stt_res else "local_dsp",
    )
    db.add(event)
    await db.commit()

    # Raw audio bytes are discarded immediately after processing when AUDIO_DELETE_AFTER_PROCESSING=True
    return {
        "event_id": event.id,
        "input_source": input_source,
        "sample_rate_hz": proc.sample_rate_hz,
        "duration_ms": proc.duration_ms,
        "processing_latency_ms": proc.processing_latency_ms,
        "rms_db_before": proc.rms_db_before,
        "rms_db_after": proc.rms_db_after,
        "clipping_detected": proc.clipping_detected,
        "speech_segments": proc.speech_segments,
        "noise_suppression_method": proc.noise_suppression_method,
        "raw_waveform": proc.raw_waveform,
        "processed_waveform": proc.processed_waveform,
        "stt": stt_res,
        "audio_deleted_after_processing": settings.AUDIO_DELETE_AFTER_PROCESSING,
    }


@router.post("/transcribe")
async def transcribe_endpoint(
    payload: TranscribeRequest,
    current_user: User = Depends(get_current_user),
):
    try:
        return await transcribe_audio(
            manual_transcript=payload.transcript,
            language=payload.language,
            source=payload.source,
            is_simulated_sample=payload.is_simulated_sample,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/translate")
@router.post("/translate-message")
async def translate_endpoint(
    payload: TranslateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    valid_session_id = None
    if payload.session_id:
        session = (
            await db.execute(
                select(ServiceSession).where(
                    ServiceSession.id == payload.session_id,
                    ServiceSession.restaurant_id == rest_id,
                )
            )
        ).scalar_one_or_none()
        valid_session_id = session.id if session else None
    try:
        res = await translate_text(
            payload.text,
            source_language=payload.source_language,
            target_language=payload.target_language,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    db.add(
        Translation(
            restaurant_id=rest_id,
            session_id=valid_session_id,
            speaker=payload.speaker,
            source_language=res["source_language"],
            target_language=res["target_language"],
            source_text=payload.text,
            translated_text=res["translated_text"],
            provider=res["provider"],
        )
    )
    if valid_session_id:
        conv = (
            await db.execute(
                select(Conversation).where(
                    Conversation.session_id == valid_session_id, Conversation.mode == "TRANSLATION"
                )
            )
        ).scalar_one_or_none()
        if not conv:
            conv = Conversation(
                restaurant_id=rest_id,
                session_id=valid_session_id,
                mode="TRANSLATION",
                detected_language=res["source_language"],
                source="translation_panel",
            )
            db.add(conv)
            await db.flush()
        db.add(
            ConversationMessage(
                conversation_id=conv.id,
                speaker=payload.speaker,
                language=res["source_language"],
                original_text=payload.text,
                translated_text=res["translated_text"],
                target_language=res["target_language"],
                provider=res["provider"],
            )
        )
    await db.commit()
    return res


@router.post("/speak")
async def speak_endpoint(payload: SpeakRequest, current_user: User = Depends(get_current_user)):
    try:
        return await synthesize_speech(
            text=payload.text, language=payload.language, speaker_voice=payload.speaker_voice
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/conversations/{session_id}")
async def get_session_conversations(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    convs = list(
        (
            await db.execute(
                select(Conversation)
                .where(Conversation.session_id == session_id, Conversation.restaurant_id == rest_id)
                .order_by(Conversation.created_at)
            )
        )
        .scalars()
        .all()
    )
    conv_ids = [c.id for c in convs]
    msgs = []
    if conv_ids:
        msgs = list(
            (
                await db.execute(
                    select(ConversationMessage)
                    .where(ConversationMessage.conversation_id.in_(conv_ids))
                    .order_by(ConversationMessage.created_at)
                )
            )
            .scalars()
            .all()
        )
    return {
        "conversations": [{"id": c.id, "mode": c.mode, "detected_language": c.detected_language} for c in convs],
        "messages": [
            {
                "id": m.id,
                "conversation_id": m.conversation_id,
                "speaker": m.speaker,
                "language": m.language,
                "original_text": m.original_text,
                "translated_text": m.translated_text,
                "target_language": m.target_language,
                "intent": m.intent,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ],
    }
