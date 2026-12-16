import { useEffect, useRef, useState } from 'react';
import { apiFetch } from '../services/api';
import { startBrowserMicRecording, type AudioRecorderHandle } from '../services/audioCapture';
import type { WearableDevice } from '../types';

export type RecordingTarget = 'order' | 'feedback' | 'translation-customer' | 'translation-waiter';

interface UseVoiceCaptureOptions {
  activeSessionId: string | null;
  consentStatus: string | null;
  pairedDevice: WearableDevice | null;
  onResult: (payload: {
    target: RecordingTarget;
    transcript: string;
    notice?: string;
    warning?: string;
    metrics: any;
  }) => Promise<void> | void;
  onLiveInterim: (target: RecordingTarget, recognized: string) => void;
  onError: (msg: string) => void;
  onInfo: (msg: string) => void;
}

export function useVoiceCapture({
  activeSessionId,
  consentStatus,
  pairedDevice,
  onResult,
  onLiveInterim,
  onError,
  onInfo,
}: UseVoiceCaptureOptions) {
  const [isRecording, setIsRecording] = useState(false);
  const [audioProcessing, setAudioProcessing] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const [waveBars, setWaveBars] = useState<number[]>(Array(20).fill(0.08));
  const [audioMetrics, setAudioMetrics] = useState<any>(null);

  const recorderRef = useRef<AudioRecorderHandle | null>(null);
  const speechRecRef = useRef<any>(null);
  const liveTranscriptRef = useRef('');
  const recordingTargetRef = useRef<RecordingTarget>('order');
  const recordingSessionIdRef = useRef<string | null>(null);
  const activeSessionIdRef = useRef<string | null>(activeSessionId);
  activeSessionIdRef.current = activeSessionId;

  useEffect(() => {
    if (!isRecording) {
      setRecordSeconds(0);
      return;
    }
    const id = window.setInterval(() => setRecordSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [isRecording]);

  function stopImmediately(reason?: string) {
    if (recorderRef.current || speechRecRef.current || isRecording) {
      recorderRef.current?.cancel();
      recorderRef.current = null;
      speechRecRef.current?.stop?.();
      speechRecRef.current = null;
      recordingSessionIdRef.current = null;
      liveTranscriptRef.current = '';
      setIsRecording(false);
      if (reason) onInfo(reason);
    }
  }

  useEffect(() => {
    if (recordingSessionIdRef.current && recordingSessionIdRef.current !== activeSessionId) {
      stopImmediately('Recording canceled because the active table or session changed.');
    }
  }, [activeSessionId]);

  useEffect(() => {
    if (isRecording && consentStatus !== 'GRANTED') {
      stopImmediately('Recording stopped immediately because voice consent was withdrawn.');
    }
  }, [consentStatus, isRecording]);

  useEffect(
    () => () => {
      speechRecRef.current?.stop?.();
      recorderRef.current?.cancel();
      window.speechSynthesis?.cancel();
    },
    []
  );

  async function toggleRecording(target: RecordingTarget, language: string, onBeforeStart?: () => void) {
    if (isRecording) {
      const currentTarget = recordingTargetRef.current;
      const recorder = recorderRef.current;
      setIsRecording(false);
      speechRecRef.current?.stop?.();
      recorderRef.current = null;
      if (recorder) {
        setAudioProcessing(true);
        try {
          const { wavBlob } = await recorder.stop();
          if (wavBlob.size <= 44) {
            throw new Error('No audio was captured. Check the microphone and try again.');
          }
          const fd = new FormData();
          fd.append('file', wavBlob, 'capture.wav');
          fd.append('noise_suppression_method', 'spectral_gate_vad');
          fd.append('input_source', 'browser_mic');
          const sessionId = recordingSessionIdRef.current;
          if (sessionId) fd.append('session_id', sessionId);
          fd.append('run_stt', 'true');
          fd.append('language', language);

          const procRes = await apiFetch('/api/audio/process', { method: 'POST', body: fd });
          setAudioMetrics(procRes);
          if (activeSessionIdRef.current !== sessionId) {
            onInfo('Recording result discarded because the active table or session changed.');
            return;
          }
          const recognizedText = (procRes.stt?.transcript || liveTranscriptRef.current).trim();
          if (procRes.stt?.error && !recognizedText) {
            throw new Error(`Speech recognition failed: ${procRes.stt.error}`);
          }
          await onResult({
            target: currentTarget,
            transcript: recognizedText,
            notice: !recognizedText ? procRes.stt?.notice : undefined,
            warning:
              recognizedText && procRes.stt?.error
                ? `Using browser speech recognition because server transcription failed: ${procRes.stt.error}`
                : undefined,
            metrics: procRes,
          });
          if (pairedDevice) {
            await apiFetch(`/api/devices/${pairedDevice.device_code}/event`, {
              method: 'POST',
              body: JSON.stringify({
                device_code: pairedDevice.device_code,
                event_type: 'RECORDING_STOPPED',
                connection_status: 'CONNECTED',
                led_state: 'GREEN',
              }),
            });
          }
        } catch (err: any) {
          onError(err.message || 'Audio processing failed');
        } finally {
          setAudioProcessing(false);
          recordingSessionIdRef.current = null;
        }
      }
      return;
    }

    if (!activeSessionId || consentStatus !== 'GRANTED') {
      onError('Explicit guest recording consent (GRANTED) is required before starting voice capture.');
      return;
    }

    try {
      const handle = await startBrowserMicRecording((_lvl, bars) => setWaveBars(bars));
      recorderRef.current = handle;
      recordingTargetRef.current = target;
      recordingSessionIdRef.current = activeSessionId;
      liveTranscriptRef.current = '';
      onBeforeStart?.();
      setIsRecording(true);

      const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
      if (SpeechRec) {
        const rec = new SpeechRec();
        rec.continuous = true;
        rec.interimResults = true;
        rec.lang = language.startsWith('te') ? 'te-IN' : language.startsWith('hi') ? 'hi-IN' : 'en-IN';
        rec.onresult = (event: any) => {
          if (recordingSessionIdRef.current !== activeSessionIdRef.current || recorderRef.current !== handle) return;
          let txt = '';
          for (let i = 0; i < event.results.length; i++) {
            txt += event.results[i][0].transcript + ' ';
          }
          const recognized = txt.trim();
          liveTranscriptRef.current = recognized;
          onLiveInterim(target, recognized);
        };
        rec.start();
        speechRecRef.current = rec;
      }

      if (pairedDevice) {
        await apiFetch(`/api/devices/${pairedDevice.device_code}/event`, {
          method: 'POST',
          body: JSON.stringify({
            device_code: pairedDevice.device_code,
            event_type: 'RECORDING_STARTED',
            connection_status: 'RECORDING',
            led_state: 'BLUE',
          }),
        });
      }
    } catch (err: any) {
      recorderRef.current?.cancel();
      recorderRef.current = null;
      speechRecRef.current?.stop?.();
      speechRecRef.current = null;
      recordingSessionIdRef.current = null;
      setIsRecording(false);
      onError(err.message || 'Microphone permission denied. You can still enter or select a transcript manually.');
    }
  }

  return {
    isRecording,
    audioProcessing,
    recordSeconds,
    waveBars,
    audioMetrics,
    recordingTargetRef,
    toggleRecording,
    stopImmediately,
  };
}
