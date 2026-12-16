import { useLayoutEffect, useRef, useState } from 'react';
import { apiFetch } from '../services/api';

export interface HardwareTranscriptPayload {
  id: string;
  device_id: string;
  transcript: string;
  language: string;
  source: string;
  timestamp: string;
}

export type WearableListenerStatus =
  | 'idle'
  | 'consent_required'
  | 'waiting'
  | 'received'
  | 'extracting'
  | 'extracted'
  | 'translating'
  | 'translated'
  | 'skipped_busy'
  | 'error';

export interface WearableTranscriptState {
  deviceId: string;
  status: WearableListenerStatus;
  statusMessage: string;
  lastReceivedAt: string | null;
  lastLanguage: string | null;
  lastTranscript: string | null;
  error: string | null;
  baselineReady: boolean;
}

interface UseWearableTranscriptOptions {
  enabled: boolean;
  mode: 'order' | 'translation';
  activeSessionId: string | null;
  consentStatus: string | null;
  currentTranscript: string;
  isExtracting: boolean;
  autoExtractOrder: boolean;
  pollIntervalMs?: number;
  onTranscriptReceived: (payload: {
    id: string;
    deviceId: string;
    transcript: string;
    language: string;
    normalizedLanguage: string;
    signal: AbortSignal;
    timestamp: string;
  }) => Promise<boolean> | boolean;
}

const STARTUP_BRACKET_RE = /^\[(?:system|boot|startup|init|status|debug|info)\]/i;
const STARTUP_MESSAGE_RE =
  /^(?:(?:esp32|neuaura(?:-\d+)?|device|wearable|system|mic(?:rophone)?|wi-?fi)\s+(?:booted|booting|started|starting|ready|connected|reconnected|initialized|initializing|online|active)|startup(?:\s+(?:complete|done|ok|message))?|boot(?:\s+(?:complete|done|ok|test))?|initializing|booting|connecting|listening|recording\s+started|no\s+speech(?:\s+detected)?|silence|test\s+ping)[.!…\s]*$/i;
const HAS_ALNUM_OR_LETTER_RE = /[\p{L}\p{N}]/u;

export function isIgnorableWearableTranscript(text?: string | null): boolean {
  const trimmed = (text ?? '').trim();
  if (!trimmed) return true;
  if (!HAS_ALNUM_OR_LETTER_RE.test(trimmed)) return true;
  if (STARTUP_BRACKET_RE.test(trimmed)) return true;
  if (STARTUP_MESSAGE_RE.test(trimmed)) return true;
  return false;
}

export function normalizeWearableLanguage(language?: string | null): string {
  const raw = (language ?? '').trim().toLowerCase();
  if (!raw || raw === 'auto' || raw === 'unknown') return 'auto';
  if (raw === 'te-en' || raw === 'hi-en') return raw;
  if (raw === 'en' || raw.startsWith('en-')) return 'en';
  if (raw === 'te' || raw.startsWith('te-')) return 'te';
  if (raw === 'hi' || raw.startsWith('hi-')) return 'hi';
  return 'auto';
}

export function useWearableTranscript({
  enabled,
  mode,
  activeSessionId,
  consentStatus,
  currentTranscript,
  isExtracting,
  autoExtractOrder,
  pollIntervalMs = 1000,
  onTranscriptReceived,
}: UseWearableTranscriptOptions): WearableTranscriptState {
  const [deviceId, setDeviceId] = useState('NEUAURA-001');
  const [status, setStatus] = useState<WearableListenerStatus>('idle');
  const [statusMessage, setStatusMessage] = useState('Waiting for wearable input');
  const [lastReceivedAt, setLastReceivedAt] = useState<string | null>(null);
  const [lastLanguage, setLastLanguage] = useState<string | null>(null);
  const [lastTranscript, setLastTranscript] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [baselineReady, setBaselineReady] = useState(false);

  const activeSessionIdRef = useRef<string | null>(activeSessionId);
  activeSessionIdRef.current = activeSessionId;
  const currentTranscriptRef = useRef(currentTranscript);
  currentTranscriptRef.current = currentTranscript;
  const isExtractingRef = useRef(isExtracting);
  isExtractingRef.current = isExtracting;
  const autoExtractRef = useRef(autoExtractOrder);
  autoExtractRef.current = autoExtractOrder;
  const onTranscriptReceivedRef = useRef(onTranscriptReceived);
  onTranscriptReceivedRef.current = onTranscriptReceived;

  const generationRef = useRef(0);
  const inFlightRef = useRef(false);
  const baselineEstablishedRef = useRef(false);
  const processedIdsRef = useRef<Set<string>>(new Set());

  function rememberProcessedId(id: string) {
    const set = processedIdsRef.current;
    set.add(id);
    if (set.size > 200) {
      const oldest = set.values().next().value;
      if (oldest) set.delete(oldest);
    }
  }

  // A new table or mode must never inherit the last displayed utterance.
  useLayoutEffect(() => {
    generationRef.current += 1;
    baselineEstablishedRef.current = false;
    setBaselineReady(false);
    setDeviceId('NEUAURA-001');
    setLastReceivedAt(null);
    setLastLanguage(null);
    setLastTranscript(null);
    setError(null);
    if (!activeSessionId) {
      setStatus('idle');
      setStatusMessage('Select a table with an active session first.');
    } else if (consentStatus !== 'GRANTED') {
      setStatus('consent_required');
      setStatusMessage('Grant recording consent above to receive NEUAURA Wearable transcripts.');
    } else {
      setStatus('waiting');
      setStatusMessage('Waiting for wearable input');
    }
  }, [activeSessionId, mode, consentStatus]);

  useLayoutEffect(() => {
    if (!activeSessionId) {
      baselineEstablishedRef.current = false;
      setBaselineReady(false);
      setStatus('idle');
      setStatusMessage('Select a table with an active session first.');
      setError(null);
      return;
    }

    if (!enabled) {
      baselineEstablishedRef.current = false;
      setBaselineReady(false);
      if (consentStatus !== 'GRANTED') {
        setStatus('consent_required');
        setStatusMessage('Grant recording consent above to receive NEUAURA Wearable transcripts.');
      } else {
        setStatus('idle');
        setStatusMessage('Wearable listener paused.');
      }
      return;
    }

    generationRef.current += 1;
    const myGen = generationRef.current;
    const mySessionId = activeSessionId;
    baselineEstablishedRef.current = false;
    setBaselineReady(false);
    setError(null);
    setStatus('waiting');
    setStatusMessage('Waiting for wearable input');

    let cancelled = false;
    let timerId: number | undefined;
    // One lifetime for polling and translation, including any pending speech playback.
    const controller = new AbortController();

    async function pollOnce() {
      if (cancelled || myGen !== generationRef.current || activeSessionIdRef.current !== mySessionId) {
        return;
      }
      if (inFlightRef.current) {
        return;
      }

      inFlightRef.current = true;

      try {
        const res = await apiFetch<{ success: boolean; data: HardwareTranscriptPayload | null }>(
          '/api/hardware/waiter/transcript',
          { signal: controller.signal }
        );

        if (cancelled || myGen !== generationRef.current || activeSessionIdRef.current !== mySessionId) {
          return;
        }

        setError(null);
        const item = res?.data ?? null;

        // First successful poll establishes the baseline ID so old transcripts are ignored.
        if (!baselineEstablishedRef.current) {
          baselineEstablishedRef.current = true;
          setBaselineReady(true);
          if (item?.id) {
            rememberProcessedId(item.id);
          }
          if (item?.device_id) {
            setDeviceId(item.device_id);
          }
          setStatus('waiting');
          setStatusMessage('Waiting for wearable input');
          return;
        }

        if (!item?.id) {
          setStatus((prev) => (prev === 'error' ? 'waiting' : prev));
          setStatusMessage((prev) =>
            prev.startsWith('Backend connectivity') ? 'Waiting for wearable input' : prev
          );
          return;
        }

        if (processedIdsRef.current.has(item.id)) {
          return;
        }
        rememberProcessedId(item.id);

        if (item.device_id) {
          setDeviceId(item.device_id);
        }

        if (isIgnorableWearableTranscript(item.transcript)) {
          return;
        }

        if (mode === 'order' && (isExtractingRef.current || currentTranscriptRef.current.trim().length > 0)) {
          setStatus('skipped_busy');
          setStatusMessage(
            'New wearable transcript received while an unsaved transcript or extraction was active; existing draft was preserved.'
          );
          return;
        }

        const trimmed = item.transcript.trim();
        const rawLanguage = (item.language || 'auto').trim() || 'auto';
        const normalizedLanguage = normalizeWearableLanguage(rawLanguage);
        const receivedAt = item.timestamp || new Date().toISOString();

        setLastReceivedAt(receivedAt);
        setLastLanguage(rawLanguage);
        setLastTranscript(trimmed);

        if (mode === 'translation') {
          setStatus('translating');
          setStatusMessage('Translating wearable speech…');
        } else if (autoExtractRef.current) {
          setStatus('extracting');
          setStatusMessage('Extracting structured order from wearable transcript…');
        } else {
          setStatus('received');
          setStatusMessage('Transcript received — review or click Extract Structured Order.');
        }

        const ok = await onTranscriptReceivedRef.current({
          id: item.id,
          deviceId: item.device_id || 'NEUAURA-001',
          transcript: trimmed,
          language: rawLanguage,
          normalizedLanguage,
          timestamp: receivedAt,
          signal: controller.signal,
        });

        if (cancelled || myGen !== generationRef.current || activeSessionIdRef.current !== mySessionId) {
          return;
        }

        if (mode === 'translation') {
          setStatus(ok ? 'translated' : 'error');
          setStatusMessage(ok ? 'Ready for the next speaker' : 'Translation failed. Review the text and retry.');
        } else if (autoExtractRef.current) {
          if (ok) {
            setStatus('extracted');
            setStatusMessage('Order draft updated — review and confirm to send to kitchen.');
          } else {
            setStatus('error');
            setStatusMessage('Order extraction failed — transcript kept below for manual retry.');
          }
        }
      } catch (err: any) {
        if (
          cancelled ||
          err?.name === 'AbortError' ||
          myGen !== generationRef.current ||
          activeSessionIdRef.current !== mySessionId
        ) {
          return;
        }
        setError(err?.message || 'Unable to reach backend wearable endpoint.');
        setStatus('error');
        setStatusMessage('Backend connectivity error while waiting for wearable input.');
      } finally {
        inFlightRef.current = false;
        if (!cancelled && myGen === generationRef.current && activeSessionIdRef.current === mySessionId) {
          timerId = window.setTimeout(pollOnce, pollIntervalMs);
        }
      }
    }

    void pollOnce();

    return () => {
      cancelled = true;
      if (timerId !== undefined) {
        window.clearTimeout(timerId);
      }
      controller.abort();
      inFlightRef.current = false;
    };
  }, [enabled, mode, activeSessionId, consentStatus, pollIntervalMs]);

  return {
    deviceId,
    status,
    statusMessage,
    lastReceivedAt,
    lastLanguage,
    lastTranscript,
    error,
    baselineReady,
  };
}
