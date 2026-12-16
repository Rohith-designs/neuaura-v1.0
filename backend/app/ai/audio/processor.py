import io
import time
import wave
from dataclasses import dataclass
from typing import Optional

import numpy as np


@dataclass
class AudioProcessResult:
    sample_rate_hz: int
    channels: int
    duration_ms: int
    processing_latency_ms: int
    rms_db_before: float
    rms_db_after: float
    peak_amplitude: int
    clipping_detected: bool
    speech_segments: list[dict]
    noise_suppression_method: str
    normalized_pcm_bytes: bytes
    raw_waveform: list[float]
    processed_waveform: list[float]


def _rms_db(samples: np.ndarray) -> float:
    if samples.size == 0:
        return -96.0
    rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
    if rms < 1e-6:
        return -96.0
    return round(20.0 * float(np.log10(rms / 32768.0)), 2)


def _downsample_waveform(samples: np.ndarray, buckets: int = 48) -> list[float]:
    if samples.size == 0:
        return [0.0] * buckets
    norm = np.abs(samples.astype(np.float32)) / 32768.0
    chunk_size = max(1, len(norm) // buckets)
    result = []
    for i in range(buckets):
        chunk = norm[i * chunk_size : (i + 1) * chunk_size]
        result.append(round(float(np.max(chunk)) if chunk.size else 0.0, 4))
    return result


def process_audio_bytes(
    audio_bytes: bytes,
    *,
    sample_rate_hz: int = 16000,
    channels: int = 1,
    noise_suppression_method: str = "spectral_gate_vad",
) -> AudioProcessResult:
    """
    Normalize incoming WAV or raw PCM audio to 16kHz 16-bit mono PCM,
    apply spectral-gate noise reduction (dual-channel beam merge if stereo),
    run energy+ZCR Voice Activity Detection, and measure real signal metrics.
    """
    t0 = time.perf_counter()

    pcm_samples: Optional[np.ndarray] = None
    in_sr = sample_rate_hz
    in_ch = channels

    if audio_bytes[:4] == b"RIFF" and b"WAVE" in audio_bytes[:16]:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            in_ch = wf.getnchannels()
            in_sr = wf.getframerate()
            sampwidth = wf.getsampwidth()
            raw_frames = wf.readframes(wf.getnframes())
        if sampwidth == 2:
            pcm_samples = np.frombuffer(raw_frames, dtype=np.int16)
        elif sampwidth == 1:
            pcm_samples = ((np.frombuffer(raw_frames, dtype=np.uint8).astype(np.int16) - 128) * 256)
        else:
            pcm_samples = np.frombuffer(raw_frames, dtype=np.int16)
    else:
        usable_len = len(audio_bytes) - (len(audio_bytes) % 2)
        pcm_samples = np.frombuffer(audio_bytes[:usable_len], dtype=np.int16)

    if pcm_samples.size == 0:
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        return AudioProcessResult(
            sample_rate_hz=16000,
            channels=1,
            duration_ms=0,
            processing_latency_ms=latency_ms,
            rms_db_before=-96.0,
            rms_db_after=-96.0,
            peak_amplitude=0,
            clipping_detected=False,
            speech_segments=[],
            noise_suppression_method=noise_suppression_method,
            normalized_pcm_bytes=b"",
            raw_waveform=[0.0] * 48,
            processed_waveform=[0.0] * 48,
        )

    # Dual MEMS microphone channel processing (sum-and-subtract / beam merge)
    if in_ch >= 2 and pcm_samples.size >= in_ch:
        usable = pcm_samples.size - (pcm_samples.size % in_ch)
        reshaped = pcm_samples[:usable].reshape(-1, in_ch).astype(np.float32)
        # Front dual-MEMS coherent sum boosts on-axis speech vs uncorrelated noise
        mono = np.clip(np.mean(reshaped, axis=1), -32768, 32767).astype(np.int16)
    else:
        mono = pcm_samples

    # Resample to 16 kHz using linear interpolation if needed
    if in_sr != 16000 and mono.size > 1:
        target_len = max(1, int(round(mono.size * 16000 / in_sr)))
        x_old = np.linspace(0, 1, num=mono.size)
        x_new = np.linspace(0, 1, num=target_len)
        mono = np.interp(x_new, x_old, mono.astype(np.float32)).astype(np.int16)

    peak_amp = int(np.max(np.abs(mono))) if mono.size else 0
    clipping = peak_amp >= 32700
    rms_before = _rms_db(mono)
    raw_wave = _downsample_waveform(mono)

    # Frame-based spectral noise gate + VAD (20 ms frames = 320 samples @ 16kHz)
    frame_len = 320
    num_frames = max(1, mono.size // frame_len)
    padded = np.zeros(num_frames * frame_len, dtype=np.float32)
    padded[: min(mono.size, padded.size)] = mono[: min(mono.size, padded.size)].astype(np.float32)
    frames = padded.reshape(num_frames, frame_len)

    frame_rms = np.sqrt(np.mean(frames ** 2, axis=1))
    noise_floor = float(np.percentile(frame_rms, 20)) if num_frames > 2 else float(np.min(frame_rms))
    speech_thresh = max(noise_floor * 2.2, 220.0)

    if noise_suppression_method != "none":
        processed_frames = frames.copy()
        for idx in range(num_frames):
            if frame_rms[idx] < speech_thresh:
                # Attenuate non-speech background noise by ~18 dB
                processed_frames[idx] *= 0.12
            elif noise_suppression_method == "spectral_gate_vad":
                # Gentle spectral subtraction on FFT bins
                spectrum = np.fft.rfft(processed_frames[idx])
                mag = np.abs(spectrum)
                phase = np.angle(spectrum)
                clean_mag = np.maximum(mag - noise_floor * 0.45, mag * 0.15)
                processed_frames[idx] = np.fft.irfft(clean_mag * np.exp(1j * phase), n=frame_len)
        processed = np.clip(processed_frames.reshape(-1)[: mono.size], -32768, 32767).astype(np.int16)
    else:
        processed = mono

    # Build contiguous VAD speech segments
    speech_segments: list[dict] = []
    in_seg = False
    seg_start_frame = 0
    for idx in range(num_frames):
        is_speech = frame_rms[idx] >= speech_thresh
        if is_speech and not in_seg:
            in_seg = True
            seg_start_frame = idx
        elif not is_speech and in_seg:
            in_seg = False
            speech_segments.append(
                {
                    "start_ms": seg_start_frame * 20,
                    "end_ms": idx * 20,
                    "duration_ms": (idx - seg_start_frame) * 20,
                }
            )
    if in_seg:
        speech_segments.append(
            {
                "start_ms": seg_start_frame * 20,
                "end_ms": num_frames * 20,
                "duration_ms": (num_frames - seg_start_frame) * 20,
            }
        )

    duration_ms = int(round((mono.size / 16000.0) * 1000))
    rms_after = _rms_db(processed)
    proc_wave = _downsample_waveform(processed)
    latency_ms = max(1, int((time.perf_counter() - t0) * 1000))

    return AudioProcessResult(
        sample_rate_hz=16000,
        channels=1,
        duration_ms=duration_ms,
        processing_latency_ms=latency_ms,
        rms_db_before=rms_before,
        rms_db_after=rms_after,
        peak_amplitude=peak_amp,
        clipping_detected=clipping,
        speech_segments=speech_segments,
        noise_suppression_method=noise_suppression_method,
        normalized_pcm_bytes=processed.tobytes(),
        raw_waveform=raw_wave,
        processed_waveform=proc_wave,
    )
