import json
import wave
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audio.processor import process_audio_bytes
from app.ai.speech.provider import synthesize_speech, transcribe_audio
from app.ai.translation.provider import translate_text
from app.authentication.security import enforce_restaurant_scope, get_current_user, record_audit_log, require_roles
from app.config import get_settings
from app.database.session import get_db, iso_utc, utcnow
from app.models import (
    AudioProcessingEvent,
    Conversation,
    ConversationMessage,
    Order,
    OrderDraft,
    RestaurantSettings,
    ServiceSession,
    Translation,
    User,
)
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
    rest_settings = (
        await db.execute(select(RestaurantSettings).where(RestaurantSettings.restaurant_id == rest_id))
    ).scalar_one_or_none()
    require_consent = True if not rest_settings else rest_settings.require_recording_consent

    valid_session_id = None
    sess = None
    if session_id:
        sess = (
            await db.execute(
                select(ServiceSession).where(
                    ServiceSession.id == session_id,
                    ServiceSession.restaurant_id == rest_id,
                )
            )
        ).scalar_one_or_none()
        valid_session_id = sess.id if sess else None

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Audio file is empty")
    max_bytes = settings.MAX_AUDIO_UPLOAD_MB * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise HTTPException(status_code=413, detail="Audio payload exceeds maximum upload size")

    if require_consent:
        if sess is not None and sess.consent_status != "GRANTED":
            raise HTTPException(
                status_code=403,
                detail=f"Recording consent is {sess.consent_status}. Explicit GRANTED consent is required before audio capture.",
            )
        if run_stt and sess is None:
            raise HTTPException(
                status_code=403,
                detail="An active session with GRANTED recording consent is required for speech transcription.",
            )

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
    sess = (
        await db.execute(
            select(ServiceSession).where(ServiceSession.id == session_id, ServiceSession.restaurant_id == rest_id)
        )
    ).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=404, detail="Service session not found")
    if current_user.role not in ("platform_admin", "restaurant_owner", "restaurant_manager") and sess.waiter_id != current_user.id:
        raise HTTPException(status_code=403, detail="Unauthorized to access customer transcripts for this session")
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
                "created_at": iso_utc(m.created_at),
            }
            for m in msgs
        ],
    }


@router.delete("/privacy/sessions/{session_id}/transcripts")
async def delete_session_transcripts(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rest_id = enforce_restaurant_scope(current_user, None)
    sess = (
        await db.execute(
            select(ServiceSession).where(ServiceSession.id == session_id, ServiceSession.restaurant_id == rest_id)
        )
    ).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=404, detail="Service session not found")
    if current_user.role not in ("platform_admin", "restaurant_owner", "restaurant_manager") and sess.waiter_id != current_user.id:
        raise HTTPException(status_code=403, detail="Unauthorized to delete transcripts for this session")

    convs = list(
        (await db.execute(select(Conversation.id).where(Conversation.session_id == sess.id))).scalars().all()
    )
    if convs:
        await db.execute(delete(ConversationMessage).where(ConversationMessage.conversation_id.in_(convs)))
        await db.execute(delete(Conversation).where(Conversation.id.in_(convs)))
    await db.execute(delete(Translation).where(Translation.session_id == sess.id))
    await db.execute(
        update(AudioProcessingEvent)
        .where(AudioProcessingEvent.session_id == sess.id)
        .values(raw_transcript=None, processed_transcript=None)
    )
    await db.execute(
        update(OrderDraft)
        .where(OrderDraft.session_id == sess.id)
        .values(original_transcript="[REDACTED]", translated_transcript="[REDACTED]")
    )
    await db.execute(
        update(Order)
        .where(Order.session_id == sess.id)
        .values(original_transcript=None)
    )
    await record_audit_log(
        db,
        action="SESSION_TRANSCRIPTS_DELETED",
        resource_type="service_session",
        resource_id=sess.id,
        actor=current_user,
    )
    await db.commit()
    return {"status": "deleted", "session_id": sess.id}


@router.post("/privacy/retention/purge")
async def purge_expired_transcripts(
    current_user: User = Depends(require_roles("platform_admin", "restaurant_owner", "restaurant_manager")),
    db: AsyncSession = Depends(get_db),
):
    from datetime import timedelta

    rest_id = enforce_restaurant_scope(current_user, None)
    rest_settings = (
        await db.execute(select(RestaurantSettings).where(RestaurantSettings.restaurant_id == rest_id))
    ).scalar_one_or_none()
    retention_days = rest_settings.transcript_retention_days if rest_settings else settings.TRANSCRIPT_RETENTION_DAYS
    cutoff = utcnow() - timedelta(days=max(1, retention_days))

    old_convs = list(
        (
            await db.execute(
                select(Conversation.id).where(Conversation.restaurant_id == rest_id, Conversation.created_at < cutoff)
            )
        )
        .scalars()
        .all()
    )
    if old_convs:
        await db.execute(delete(ConversationMessage).where(ConversationMessage.conversation_id.in_(old_convs)))
        await db.execute(delete(Conversation).where(Conversation.id.in_(old_convs)))
    await db.execute(delete(Translation).where(Translation.restaurant_id == rest_id, Translation.created_at < cutoff))
    await db.execute(
        update(AudioProcessingEvent)
        .where(AudioProcessingEvent.restaurant_id == rest_id, AudioProcessingEvent.created_at < cutoff)
        .values(raw_transcript=None, processed_transcript=None)
    )
    await db.execute(
        update(Order)
        .where(Order.restaurant_id == rest_id, Order.created_at < cutoff)
        .values(original_transcript=None)
    )
    await record_audit_log(
        db,
        action="RETENTION_PURGE_EXECUTED",
        resource_type="restaurant",
        resource_id=rest_id,
        actor=current_user,
        details={"retention_days": retention_days, "purged_conversations": len(old_convs)},
    )
    await db.commit()
    return {"status": "purged", "retention_days": retention_days, "purged_conversations": len(old_convs)}
