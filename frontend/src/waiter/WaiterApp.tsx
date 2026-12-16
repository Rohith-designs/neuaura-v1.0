import { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  BatteryCharging,
  Bell,
  CheckCircle2,
  ClipboardList,
  Globe,
  Home,
  Mic,
  QrCode,
  Radio,
  Receipt,
  RefreshCw,
  User as UserIcon,
  Users,
} from 'lucide-react';
import { apiFetch } from '../services/api';
import { speakWithBrowserTTS } from '../services/audioCapture';
import { useWebSocketChannel } from '../hooks/useWebSocket';
import { useVoiceCapture, type RecordingTarget } from '../hooks/useVoiceCapture';
import { useOrderDraft } from '../hooks/useOrderDraft';
import { useWearableTranscript } from '../hooks/useWearableTranscript';
import { useAuthStore } from '../stores/authStore';
import { AppTopBar } from '../components/AppTopBar';
import { ModalDialog } from '../components/ModalDialog';
import { ThemeToggle } from '../components/ThemeToggle';
import { WaiterAssistantView, type AssistantMode, type OrderInputSourceMode } from './WaiterAssistantView';
import { formatISTTime } from '../utils/time';
import { formatINR, type MenuItem, type Order, type TableInfo, type WearableDevice } from '../types';

const feedbackPrompts: Record<string, string> = {
  overall_experience: 'How was your overall experience today?',
  food_quality: 'How was the food? Which dish stood out?',
  service_speed: 'How was the speed of service?',
  staff_behaviour: 'How did our staff treat you?',
  portion_size: 'How was the portion size?',
  cleanliness: 'How was the cleanliness of your table?',
  ambience: 'How was the ambience?',
  pricing: 'How was the value for the price?',
};

type FeedbackScore = {
  score: number | null;
  source: 'manual' | 'customer' | 'estimated' | 'unrated';
  ratings: { category: string; score: number; source: string; evidence: string }[];
};

const sourceLabel = (source: string) =>
  source === 'customer'
    ? 'Guest rating'
    : source === 'estimated'
      ? 'Estimated from comments'
      : source === 'manual'
        ? 'Entered by staff'
        : 'No clear rating';

type WaiterTab = 'home' | 'tables' | 'assistant' | 'orders' | 'profile';

export function WaiterApp() {
  const { user, updateUser } = useAuthStore();
  const qc = useQueryClient();

  const [tab, setTab] = useState<WaiterTab>('home');
  const [assistantMode, setAssistantMode] = useState<AssistantMode>('order');
  const [inputSourceMode, setInputSourceMode] = useState<OrderInputSourceMode>('browser_mic');
  const [autoExtractOrder, setAutoExtractOrder] = useState(false);
  const autoExtractRef = useRef(autoExtractOrder);
  autoExtractRef.current = autoExtractOrder;
  const [selectedTableId, setSelectedTableId] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ type: 'success' | 'error' | 'info'; text: string } | null>(null);

  // Two-way translation state
  const [wearableSpeaker, setWearableSpeaker] = useState<'auto' | 'customer' | 'waiter'>('auto');
  const [custLang, setCustLang] = useState('hi');
  const [waiterLang, setWaiterLang] = useState('te');
  const [custInput, setCustInput] = useState('');
  const [waiterInput, setWaiterInput] = useState('');
  const [autoPlayTts, setAutoPlayTts] = useState(true);
  const [isPlayingTts, setIsPlayingTts] = useState(false);
  const [transHistory, setTransHistory] = useState<any[]>([]);

  // Feedback & QR modal
  const [fbText, setFbText] = useState('');
  const [fbRating, setFbRating] = useState<number | null>(null);
  const [fbCategory, setFbCategory] = useState('auto');
  const [fbPreview, setFbPreview] = useState<FeedbackScore | null>(null);
  const [scoreUnavailable, setScoreUnavailable] = useState(false);
  const previousFeedback = useRef('');
  const [feedbackCaptureMethod, setFeedbackCaptureMethod] = useState<'VOICE' | 'MANUAL'>('MANUAL');
  const [feedbackSubmitting, setFeedbackSubmitting] = useState(false);
  const feedbackSubmitInFlight = useRef(false);
  const [qrModalOpen, setQrModalOpen] = useState(false);
  const [qrData, setQrData] = useState<any>(null);

  // Pairing & Transfer modals
  const [pairCode, setPairCode] = useState('1001');
  const [pairDeviceCode, setPairDeviceCode] = useState('NEU-001');
  const [transferModalTable, setTransferModalTable] = useState<TableInfo | null>(null);
  const [transferTargetId, setTransferTargetId] = useState('');

  // Queries
  const tablesQ = useQuery({ queryKey: ['tables'], queryFn: () => apiFetch<TableInfo[]>('/api/tables') });
  const menuQ = useQuery({ queryKey: ['menu'], queryFn: () => apiFetch<{ items: MenuItem[] }>('/api/menu') });
  const devicesQ = useQuery({ queryKey: ['devices'], queryFn: () => apiFetch<WearableDevice[]>('/api/devices') });
  const ordersQ = useQuery({ queryKey: ['orders'], queryFn: () => apiFetch<Order[]>('/api/orders') });
  const notifsQ = useQuery({ queryKey: ['notifications'], queryFn: () => apiFetch<any[]>('/api/notifications') });
  const serviceReqsQ = useQuery({ queryKey: ['service-requests'], queryFn: () => apiFetch<any[]>('/api/service-requests') });
  const samplesQ = useQuery({ queryKey: ['ai-samples'], queryFn: () => apiFetch<any[]>('/api/ai/samples') });
  const employeesQ = useQuery({ queryKey: ['employees'], queryFn: () => apiFetch<any[]>('/api/employees') });

  // Live WebSocket updates with reconnection recovery
  const refreshAll = () => {
    qc.invalidateQueries({ queryKey: ['orders'] });
    qc.invalidateQueries({ queryKey: ['tables'] });
    qc.invalidateQueries({ queryKey: ['devices'] });
    qc.invalidateQueries({ queryKey: ['notifications'] });
    qc.invalidateQueries({ queryKey: ['service-requests'] });
  };

  const waiterWs = useWebSocketChannel(
    'waiter',
    (msg) => {
      if (
        [
          'ORDER_UPDATED',
          'ORDER_CREATED',
          'DEVICE_UPDATED',
          'SERVICE_REQUEST_CREATED',
          'SESSION_CLOSED',
          'TABLE_TRANSFERRED',
          'CONSENT_UPDATED',
          'BILL_GENERATED',
          'PAYMENT_UPDATED',
        ].includes(msg.event)
      ) {
        refreshAll();
      }
      if (msg.event === 'MENU_UPDATED') {
        qc.invalidateQueries({ queryKey: ['menu'] });
      }
    },
    '',
    refreshAll
  );

  useWebSocketChannel(
    'notifications',
    (msg) => {
      if (msg.event === 'ORDER_READY') {
        const targetWaiterId = msg.data?.waiter_id;
        const isSharedRunner = Boolean(msg.data?.shared_food_runner_mode);
        if (!targetWaiterId || targetWaiterId === user?.id || isSharedRunner) {
          setBanner({
            type: 'success',
            text: `Kitchen Ready: Table ${msg.data.table_number} (${msg.data.order_number}) is ready to serve!`,
          });
        }
        qc.invalidateQueries({ queryKey: ['notifications'] });
        qc.invalidateQueries({ queryKey: ['orders'] });
      }
    },
    '',
    () => {
      qc.invalidateQueries({ queryKey: ['notifications'] });
      qc.invalidateQueries({ queryKey: ['orders'] });
    }
  );

  const activeTable = useMemo(() => {
    const list = tablesQ.data || [];
    if (selectedTableId) {
      return list.find((t) => t.id === selectedTableId) || null;
    }
    return list.find((t) => t.active_session && t.assigned_waiter_id === user?.id) || null;
  }, [tablesQ.data, selectedTableId, user?.id]);

  const activeSession = activeTable?.active_session || null;
  const activeSessionIdRef = useRef<string | null>(null);
  activeSessionIdRef.current = activeSession?.id || null;

  const sessionDraftsQ = useQuery({
    queryKey: ['order-drafts', activeSession?.id],
    queryFn: () => apiFetch<any[]>(`/api/orders/drafts/${activeSession?.id}`),
    enabled: !!activeSession?.id,
  });

  const pairedDevice = useMemo(
    () =>
      (devicesQ.data || []).find(
        (d) => d.assigned_waiter_id === user?.id && d.connection_status !== 'DISCONNECTED'
      ) || null,
    [devicesQ.data, user?.id]
  );

  const orderDraft = useOrderDraft(activeSession?.id || null, sessionDraftsQ.data, qc, {
    onBanner: setBanner,
    onRequestBill: handleRequestBill,
    onSwitchToFeedback: (text, fromMic) => {
      setFbText(text);
      setFeedbackCaptureMethod(fromMic ? 'VOICE' : 'MANUAL');
      setAssistantMode('feedback');
      setBanner({ type: 'info', text: 'Detected customer feedback. Switched to Feedback mode.' });
    },
    onOrderConfirmed: () => setTab('orders'),
  });

  const voice = useVoiceCapture({
    activeSessionId: activeSession?.id || null,
    consentStatus: activeSession?.consent_status || null,
    pairedDevice,
    onError: (msg) => setBanner({ type: 'error', text: msg }),
    onInfo: (msg) => setBanner({ type: 'info', text: msg }),
    onLiveInterim: (target, recognized) => {
      if (target === 'order') orderDraft.setTranscript(recognized);
      else if (target === 'feedback') setFbText([previousFeedback.current, recognized].filter(Boolean).join('\n'));
      else if (target === 'translation-customer') setCustInput(recognized);
      else if (target === 'translation-waiter') setWaiterInput(recognized);
    },
    onResult: async ({ target, transcript, notice, warning }) => {
      if (transcript) {
        if (target === 'order') {
          orderDraft.setTranscript(transcript);
          orderDraft.setTranscriptSource('mic');
        }
        if (warning) {
          setBanner({ type: 'info', text: warning });
        }
        if (target === 'feedback') {
          setFbText([previousFeedback.current, transcript].filter(Boolean).join('\n'));
          setFeedbackCaptureMethod('VOICE');
        } else if (target === 'translation-customer' || target === 'translation-waiter') {
          const speaker = target === 'translation-customer' ? 'customer' : 'waiter';
          if (speaker === 'customer') setCustInput(transcript);
          else setWaiterInput(transcript);
          await handleTranslateTurn(speaker, transcript);
        }
      } else if (notice) {
        setBanner({ type: 'info', text: notice });
      } else {
        throw new Error('Speech recognition returned no transcript. Retry or enter the words manually.');
      }
    },
  });

  const wearableEnabled =
    tab === 'assistant' &&
    (assistantMode === 'order' || assistantMode === 'translation') &&
    inputSourceMode === 'wearable' &&
    Boolean(activeSession?.id) &&
    activeSession?.consent_status === 'GRANTED';

  const wearable = useWearableTranscript({
    enabled: wearableEnabled,
    mode: assistantMode === 'translation' ? 'translation' : 'order',
    activeSessionId: activeSession?.id || null,
    consentStatus: activeSession?.consent_status || null,
    currentTranscript: orderDraft.transcript,
    isExtracting: orderDraft.extracting,
    autoExtractOrder,
    onTranscriptReceived: async ({ transcript, normalizedLanguage, signal }) => {
      if (assistantMode === 'translation') {
        // The wearable identifies a language, not a speaker. A manual choice
        // takes precedence for code-mixed speech and incorrect language tags.
        const detected = normalizedLanguage.split('-')[0];
        const speaker = wearableSpeaker === 'auto'
          ? (detected === waiterLang && waiterLang !== custLang ? 'waiter' : 'customer')
          : wearableSpeaker;
        const source = wearableSpeaker === 'auto' && detected !== 'auto' ? detected : undefined;
        return handleTranslateTurn(speaker, transcript, { signal, source });
      }
      if (assistantMode !== 'order') return false;
      orderDraft.setTranscript(transcript);
      orderDraft.setTranscriptSource('wearable');
      orderDraft.setInputLang(normalizedLanguage);
      if (autoExtractRef.current) {
        return await orderDraft.handleExtractOrder(transcript, {
          language: normalizedLanguage,
          source: 'wearable',
        });
      }
      return true;
    },
  });

  function handleChangeInputSourceMode(mode: OrderInputSourceMode) {
    if (mode === 'wearable' && voice.isRecording) {
      voice.stopImmediately('Browser microphone stopped because input switched to NEUAURA Wearable.');
    }
    setInputSourceMode(mode);
  }

  // Reset feedback/translation inputs on session change
  const prevUiSess = useRef<string | null>(null);
  useEffect(() => {
    const sid = activeSession?.id || null;
    if (prevUiSess.current === sid) return;
    prevUiSess.current = sid;
    setFbCategory('auto');
    setFbPreview(null);
    setFbText('');
    setFbRating(null);
    setFeedbackCaptureMethod('MANUAL');
    setCustInput('');
    setWaiterInput('');
    setWearableSpeaker('auto');
    setTransHistory([]);
  }, [activeSession?.id]);

  // Live score preview for feedback
  useEffect(() => {
    setFbPreview(null);
    setScoreUnavailable(false);
    if (!fbText.trim() || !activeSession?.id || voice.isRecording || voice.audioProcessing || assistantMode !== 'feedback') {
      return;
    }
    let disposed = false;
    const timer = window.setTimeout(() => {
      apiFetch<FeedbackScore>('/api/feedback/score-preview', {
        method: 'POST',
        body: JSON.stringify({ original_text: fbText, category: fbCategory, rating: fbRating }),
      })
        .then((data) => {
          if (!disposed) setFbPreview(data);
        })
        .catch(() => {
          if (!disposed) setScoreUnavailable(true);
        });
    }, 350);
    return () => {
      disposed = true;
      window.clearTimeout(timer);
    };
  }, [activeSession?.id, fbText, fbCategory, fbRating, assistantMode, voice.isRecording, voice.audioProcessing]);

  const myAssignedTableIds = useMemo(
    () => new Set((tablesQ.data || []).filter((t) => t.assigned_waiter_id === user?.id).map((t) => t.id)),
    [tablesQ.data, user?.id]
  );

  const myOrders = useMemo(
    () => (ordersQ.data || []).filter((o) => !activeSession || o.session_id === activeSession.id),
    [ordersQ.data, activeSession]
  );

  const readyOrders = useMemo(
    () =>
      (ordersQ.data || []).filter(
        (o) =>
          o.status === 'READY' &&
          (o.waiter_id === user?.id || myAssignedTableIds.has(o.table_id) || user?.role !== 'waiter')
      ),
    [ordersQ.data, user?.id, user?.role, myAssignedTableIds]
  );

  const pendingServiceReqs = useMemo(
    () => (serviceReqsQ.data || []).filter((r) => r.status !== 'COMPLETED'),
    [serviceReqsQ.data]
  );

  async function handleStartSession(table: TableInfo, customerCount = 2) {
    try {
      const res = await apiFetch('/api/sessions', {
        method: 'POST',
        body: JSON.stringify({
          table_id: table.id,
          customer_count: customerCount,
          device_id: pairedDevice?.id || null,
        }),
      });
      setSelectedTableId(table.id);
      await qc.invalidateQueries({ queryKey: ['tables'] });
      setBanner({
        type: 'info',
        text: res.already_active
          ? `Resumed active session on Table ${table.table_number}`
          : `Started service session on Table ${table.table_number}`,
      });
      setTab('assistant');
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    }
  }

  async function handleConsentUpdate(granted: boolean, method: string) {
    if (!activeSession) return;
    if (!granted && voice.isRecording) {
      voice.stopImmediately('Recording stopped immediately as requested.');
    }
    try {
      const res = await apiFetch(`/api/sessions/${activeSession.id}/consent`, {
        method: 'POST',
        body: JSON.stringify({ granted, method }),
      });
      await qc.invalidateQueries({ queryKey: ['tables'] });
      setBanner({
        type: granted ? 'success' : 'info',
        text:
          res.consent_status === 'GRANTED'
            ? 'Recording consent GRANTED. Voice capture is now enabled for this session.'
            : 'Manual ordering mode active. Voice recording is disabled for this session.',
      });
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    }
  }

  function handleToggleRecording(target: RecordingTarget) {
    const language =
      target === 'translation-customer' ? custLang : target === 'translation-waiter' ? waiterLang : orderDraft.inputLang;
    voice.toggleRecording(target, language, () => {
      if (target === 'feedback') {
        previousFeedback.current = [fbText.trim(), feedbackPrompts[fbCategory]].filter(Boolean).join('\n');
        setFeedbackCaptureMethod('VOICE');
      } else if (target === 'translation-customer') {
        setCustInput('');
      } else if (target === 'translation-waiter') {
        setWaiterInput('');
      } else {
        orderDraft.setTranscript('');
        orderDraft.setTranscriptSource('mic');
      }
      orderDraft.setInputLang(language);
    });
  }

  async function handleMarkOrderStatus(orderId: string, status: string) {
    try {
      await apiFetch(`/api/orders/${orderId}/status`, {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      });
      await qc.invalidateQueries({ queryKey: ['orders'] });
      await qc.invalidateQueries({ queryKey: ['tables'] });
      setBanner({ type: 'success', text: `Order marked ${status}.` });
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    }
  }

  async function handleTranslateTurn(
    speaker: 'customer' | 'waiter',
    textOverride?: string,
    device?: { signal: AbortSignal; source?: string }
  ): Promise<boolean> {
    const text = (textOverride ?? (speaker === 'customer' ? custInput : waiterInput)).trim();
    const signal = device?.signal;
    if (!text || signal?.aborted) return false;
    const sessionId = activeSession?.id || null;
    const src = device?.source ?? (speaker === 'customer' ? custLang : waiterLang);
    const tgt = speaker === 'customer' ? waiterLang : custLang;
    try {
      const res = await apiFetch('/api/translate-message', {
        signal,
        method: 'POST',
        body: JSON.stringify({
          text,
          source_language: src,
          target_language: tgt,
          speaker,
          session_id: sessionId,
        }),
      });
      if (signal?.aborted || activeSessionIdRef.current !== sessionId) return false;
      const entry = { ...res, id: Date.now(), speaker, wearable: !!device };
      setTransHistory((prev) => [entry, ...prev]);
      if (!device) {
        const clearSent = (value: string) => value.trim() === text ? '' : value;
        if (speaker === 'customer') setCustInput(clearSent);
        else setWaiterInput(clearSent);
      }
      // Keep polling for the next speaker while speech is being synthesized.
      if (autoPlayTts) void playTranslation(res.translated_text, tgt, sessionId, signal);
      return true;
    } catch (err: any) {
      if (!signal?.aborted && activeSessionIdRef.current === sessionId) {
        if (device) {
          // Keep the original for manual retry without overwriting typed edits.
          const setInput = speaker === 'customer' ? setCustInput : setWaiterInput;
          setInput((previous) => previous || text);
        }
        setBanner({ type: 'error', text: err.message });
      }
      return false;
    }
  }

  const playbackRef = useRef<AbortController | null>(null);

  function stopPlayback() {
    playbackRef.current?.abort();
    playbackRef.current = null;
    setIsPlayingTts(false);
  }

  useEffect(() => () => playbackRef.current?.abort(), [activeSession?.id]);

  async function playTranslation(text: string, language: string, sessionId: string | null, signal?: AbortSignal) {
    stopPlayback();
    const playback = new AbortController();
    playbackRef.current = playback;
    const cancel = () => playback.abort();
    let audio: HTMLAudioElement | undefined;
    const finish = () => {
      signal?.removeEventListener('abort', cancel);
      if (playbackRef.current === playback) {
        playbackRef.current = null;
        setIsPlayingTts(false);
      }
    };
    signal?.addEventListener('abort', cancel, { once: true });
    playback.signal.addEventListener('abort', () => {
      audio?.pause();
      window.speechSynthesis?.cancel();
      finish();
    }, { once: true });
    setIsPlayingTts(true);
    try {
      const tts = await apiFetch<{ audio_base64?: string; mime_type?: string; use_browser_tts: boolean }>(
        '/api/speak',
        { signal: playback.signal, method: 'POST', body: JSON.stringify({ text, language }) }
      );
      if (playback.signal.aborted || activeSessionIdRef.current !== sessionId) return finish();
      if (!tts.use_browser_tts && tts.audio_base64) {
        audio = new Audio(`data:${tts.mime_type || 'audio/wav'};base64,${tts.audio_base64}`);
        audio.onended = audio.onerror = finish;
        await audio.play();
        return;
      }
    } catch {
      // Try the browser voice if server playback is unavailable.
    }
    if (playback.signal.aborted || activeSessionIdRef.current !== sessionId) return finish();
    try {
      speakWithBrowserTTS(text, language, finish);
    } catch {
      finish();
    }
  }

  async function handleSubmitFeedback(skipped = false) {
    if (!activeSession) {
      setBanner({ type: 'error', text: 'Select an active table session first.' });
      return;
    }
    const sessionId = activeSession.id;
    if (feedbackSubmitInFlight.current) return;
    if (!skipped && !fbText.trim()) {
      setBanner({ type: 'error', text: 'Record or enter customer feedback before submitting.' });
      return;
    }
    feedbackSubmitInFlight.current = true;
    setFeedbackSubmitting(true);
    try {
      const res = await apiFetch('/api/feedback', {
        method: 'POST',
        body: JSON.stringify({
          session_id: sessionId,
          capture_method: feedbackCaptureMethod,
          language: orderDraft.inputLang,
          original_text: skipped ? '' : fbText,
          rating: skipped ? null : fbRating,
          category: fbCategory,
          skipped,
        }),
      });
      if (activeSessionIdRef.current !== sessionId) {
        setBanner({ type: 'info', text: 'Feedback was saved for the previous table session.' });
        return;
      }
      setFbText('');
      setFbRating(null);
      setFbCategory('auto');
      setFbPreview(null);
      setFeedbackCaptureMethod('MANUAL');
      await qc.invalidateQueries({ queryKey: ['feedback'] });
      setBanner({
        type: 'success',
        text: skipped
          ? 'Feedback skipped cleanly.'
          : `Feedback saved · ${res.overall_sentiment} · ${res.scoring?.score ? `${res.scoring.score}/5 · ` : ''}${sourceLabel(res.scoring?.source)}.${
              res.translation_error ? ' Translation failed; the original text was retained.' : ''
            }`,
      });
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    } finally {
      feedbackSubmitInFlight.current = false;
      setFeedbackSubmitting(false);
    }
  }

  async function openQrModal() {
    if (!activeSession) return;
    try {
      const res = await apiFetch(`/api/feedback/qr/${activeSession.id}`);
      setQrData(res);
      setQrModalOpen(true);
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    }
  }

  async function handlePairWearable() {
    try {
      await apiFetch('/api/devices/pair', {
        method: 'POST',
        body: JSON.stringify({ device_code: pairDeviceCode, pairing_code: pairCode }),
      });
      await qc.invalidateQueries({ queryKey: ['devices'] });
      setBanner({ type: 'success', text: `Paired with ${pairDeviceCode}` });
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    }
  }

  async function handleRequestBill() {
    if (!activeSession) return;
    try {
      const bill = await apiFetch('/api/bills/generate', {
        method: 'POST',
        body: JSON.stringify({ session_id: activeSession.id }),
      });
      await qc.invalidateQueries({ queryKey: ['tables'] });
      setBanner({
        type: 'success',
        text: `Bill ${bill.bill_number} (v${bill.version}) requested (${formatINR(bill.total_paise)}). Cashier notified.`,
      });
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    }
  }

  return (
    <div className="min-h-dvh flex flex-col bg-[var(--bg-page)] pb-20">
      <AppTopBar title="Waiter App" subtitle={`WS: ${waiterWs.status} · Hyderabad (INR)`} />

      {/* Persistent Active Table & Wearable Strip */}
      <div className="border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2.5">
        <div className="max-w-3xl mx-auto flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2">
            <span className="font-bold text-sm text-[#0F766E] dark:text-[#14B8A6]">
              {activeTable ? `Table ${activeTable.table_number} (${activeTable.section_name})` : 'No table selected'}
            </span>
            {activeSession && (
              <span className="px-2.5 py-0.5 rounded-full bg-[var(--bg-secondary)] font-medium">
                {activeSession.customer_count} guests · {formatINR(activeSession.current_bill_paise)}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {pairedDevice ? (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 font-medium">
                <Radio className="w-3 h-3" aria-hidden="true" />
                {pairedDevice.device_code} · {pairedDevice.battery_percent}%
              </span>
            ) : (
              <button
                type="button"
                onClick={() => setTab('profile')}
                className="text-amber-600 dark:text-amber-400 underline font-medium"
              >
                Pair wearable
              </button>
            )}
          </div>
        </div>
      </div>

      {banner && (
        <div className="max-w-3xl w-full mx-auto px-4 pt-3">
          <div
            role="status"
            className={`rounded-xl px-4 py-2.5 text-sm flex items-center justify-between gap-3 border ${
              banner.type === 'error'
                ? 'border-red-500/40 bg-red-500/10 text-red-700 dark:text-red-300'
                : banner.type === 'success'
                  ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                  : 'border-teal-500/40 bg-teal-500/10 text-teal-800 dark:text-teal-200'
            }`}
          >
            <span>{banner.text}</span>
            <button type="button" onClick={() => setBanner(null)} className="text-xs underline shrink-0">
              Dismiss
            </button>
          </div>
        </div>
      )}

      <main className="flex-1 max-w-3xl w-full mx-auto px-4 py-4 space-y-4">
        {/* HOME TAB */}
        {tab === 'home' && (
          <div className="space-y-4">
            <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
              <div className="flex items-center justify-between gap-4">
                <div>
                  <h1 className="text-lg font-semibold m-0">Welcome, {user?.full_name}</h1>
                  <p className="text-xs text-[var(--text-muted)] mt-0.5">
                    Shift Active · Language: {user?.preferred_language?.toUpperCase()}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    await apiFetch('/api/shifts/start', { method: 'POST' });
                    setBanner({ type: 'success', text: 'Shift status confirmed active.' });
                  }}
                  className="min-h-[42px] px-3.5 py-2 rounded-xl bg-[#0F766E] text-white text-xs font-medium"
                >
                  Confirm Shift
                </button>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 mt-4">
                <div className="p-3 rounded-xl bg-[var(--bg-secondary)]">
                  <div className="text-[11px] text-[var(--text-muted)]">Assigned Tables</div>
                  <div className="text-xl font-bold mt-0.5">
                    {(tablesQ.data || []).filter((t) => t.assigned_waiter_id === user?.id).length}
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-[var(--bg-secondary)]">
                  <div className="text-[11px] text-[var(--text-muted)]">Ready to Serve</div>
                  <div className="text-xl font-bold text-emerald-600 mt-0.5">{readyOrders.length}</div>
                </div>
                <div className="p-3 rounded-xl bg-[var(--bg-secondary)]">
                  <div className="text-[11px] text-[var(--text-muted)]">Service Requests</div>
                  <div className="text-xl font-bold text-amber-600 mt-0.5">{pendingServiceReqs.length}</div>
                </div>
                <div className="p-3 rounded-xl bg-[var(--bg-secondary)]">
                  <div className="text-[11px] text-[var(--text-muted)]">Wearable</div>
                  <div className="text-sm font-semibold mt-1 truncate">
                    {pairedDevice ? `${pairedDevice.device_code} (${pairedDevice.battery_percent}%)` : 'Not Paired'}
                  </div>
                </div>
              </div>
            </section>

            {readyOrders.length > 0 && (
              <section className="rounded-2xl border border-emerald-500/40 bg-emerald-500/10 p-4 space-y-2">
                <h2 className="text-sm font-semibold flex items-center gap-2 m-0 text-emerald-800 dark:text-emerald-200">
                  <Bell className="w-4 h-4" aria-hidden="true" /> Ready from Kitchen (Your Tables)
                </h2>
                {readyOrders.map((o) => (
                  <div key={o.id} className="flex items-center justify-between gap-2 bg-[var(--bg-surface)] p-3 rounded-xl border border-[var(--border-subtle)]">
                    <div>
                      <div className="font-semibold text-sm">Table {o.table_number} · {o.order_number}</div>
                      <div className="text-xs text-[var(--text-muted)]">
                        {o.items
                          .filter((i) => i.prep_status !== 'CANCELLED' && i.prep_status !== 'UNAVAILABLE')
                          .map((i) => `${i.item_name} × ${i.quantity}`)
                          .join(', ')}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleMarkOrderStatus(o.id, 'SERVED')}
                      className="min-h-[42px] px-3.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shrink-0"
                    >
                      Mark Served
                    </button>
                  </div>
                ))}
              </section>
            )}

            {pendingServiceReqs.length > 0 && (
              <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2">
                <h2 className="text-sm font-semibold m-0">Pending Service Requests</h2>
                {pendingServiceReqs.map((r) => (
                  <div key={r.id} className="flex items-center justify-between gap-2 p-2.5 rounded-xl bg-[var(--bg-secondary)]">
                    <div className="text-xs">
                      <span className="font-semibold">Table {r.table_number}:</span> {r.description}
                    </div>
                    <button
                      type="button"
                      onClick={async () => {
                        await apiFetch(`/api/service-requests/${r.id}`, {
                          method: 'PATCH',
                          body: JSON.stringify({ status: 'COMPLETED' }),
                        });
                        qc.invalidateQueries({ queryKey: ['service-requests'] });
                      }}
                      className="min-h-[36px] px-3 py-1.5 rounded-lg bg-[#0F766E] text-white text-xs font-medium"
                    >
                      Done
                    </button>
                  </div>
                ))}
              </section>
            )}

            <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
              <h2 className="text-sm font-semibold mb-2">Kitchen & Device Alerts</h2>
              {(notifsQ.data || []).length === 0 ? (
                <p className="text-xs text-[var(--text-muted)]">No alerts yet.</p>
              ) : (
                <ul className="space-y-2 list-none p-0 m-0">
                  {(notifsQ.data || []).slice(0, 5).map((n) => (
                    <li key={n.id} className="text-xs p-2.5 rounded-lg bg-[var(--bg-secondary)] flex justify-between gap-2">
                      <div>
                        <span className="font-semibold">{n.title}: </span>
                        <span>{n.message}</span>
                      </div>
                      <span className="text-[10px] text-[var(--text-muted)] shrink-0">
                        {formatISTTime(n.created_at)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        )}

        {/* TABLES TAB */}
        {tab === 'tables' && (
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h1 className="text-lg font-semibold m-0">Restaurant Tables</h1>
              <button
                type="button"
                onClick={() => qc.invalidateQueries({ queryKey: ['tables'] })}
                className="min-h-[38px] inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-[var(--border-subtle)] text-xs"
              >
                <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" /> Refresh
              </button>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              {(tablesQ.data || []).map((t) => {
                const isSelected = activeTable?.id === t.id;
                const occupied = Boolean(t.active_session);
                return (
                  <div
                    key={t.id}
                    className={`rounded-2xl border p-3.5 bg-[var(--bg-surface)] flex flex-col justify-between gap-2 ${
                      isSelected ? 'border-[#14B8A6] ring-2 ring-[#14B8A6]/30' : 'border-[var(--border-subtle)]'
                    }`}
                  >
                    <div>
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-base">Table {t.table_number}</span>
                        <span
                          className={`text-[10px] px-2 py-0.5 rounded-full font-semibold ${
                            t.status === 'AVAILABLE'
                              ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                              : t.status === 'PREPARING'
                                ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                                : 'bg-teal-500/15 text-teal-700 dark:text-teal-300'
                          }`}
                        >
                          {t.status}
                        </span>
                      </div>
                      <div className="text-xs text-[var(--text-muted)] mt-1">
                        {t.section_name} · {t.capacity} seats
                      </div>
                      {t.assigned_waiter_name && (
                        <div className="text-[11px] text-[var(--text-muted)] mt-0.5">
                          Waiter: {t.assigned_waiter_name}
                        </div>
                      )}
                      {t.active_session && (
                        <div className="mt-2 text-xs font-medium text-[#0F766E] dark:text-[#14B8A6]">
                          {t.active_session.active_order_count} order(s) · {formatINR(t.active_session.current_bill_paise)}
                        </div>
                      )}
                    </div>

                    <div className="flex gap-1.5 pt-1">
                      <button
                        type="button"
                        onClick={() => handleStartSession(t)}
                        className="min-h-[42px] flex-1 py-2 px-2 rounded-lg bg-[#0F766E] text-white text-xs font-medium"
                      >
                        {occupied ? 'Open Session' : 'Start Session'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setTransferModalTable(t)}
                        aria-label={`Transfer Table ${t.table_number}`}
                        className="min-h-[42px] px-2.5 py-2 rounded-lg border border-[var(--border-subtle)] text-xs"
                      >
                        <Users className="w-4 h-4" aria-hidden="true" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* ASSISTANT TAB */}
        {tab === 'assistant' && (
          <div className="space-y-4">
            {!activeSession ? (
              <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 text-center space-y-3">
                <p className="text-sm text-[var(--text-muted)]">Select a table and start a service session to use the AI Assistant.</p>
                <button
                  type="button"
                  onClick={() => setTab('tables')}
                  className="min-h-[44px] px-4 py-2 rounded-xl bg-[#0F766E] text-white text-sm font-medium"
                >
                  Choose Table
                </button>
              </div>
            ) : (
              <WaiterAssistantView
                activeTable={activeTable}
                activeSession={activeSession}
                assistantMode={assistantMode}
                setAssistantMode={setAssistantMode}
                onConsentUpdate={handleConsentUpdate}
                menuItems={menuQ.data?.items || []}
                samples={samplesQ.data || []}
                inputSourceMode={inputSourceMode}
                onChangeInputSourceMode={handleChangeInputSourceMode}
                autoExtractOrder={autoExtractOrder}
                onChangeAutoExtractOrder={setAutoExtractOrder}
                wearable={wearable}
                voice={{
                  ...voice,
                  onToggleRecording: handleToggleRecording,
                }}
                orderDraft={orderDraft}
                translation={{
                  wearableSpeaker,
                  setWearableSpeaker,
                  custLang,
                  setCustLang,
                  waiterLang,
                  setWaiterLang,
                  custInput,
                  setCustInput,
                  waiterInput,
                  setWaiterInput,
                  autoPlayTts,
                  setAutoPlayTts,
                  isPlayingTts,
                  stopPlayback,
                  transHistory,
                  onTranslateTurn: handleTranslateTurn,
                }}
                feedback={{
                  fbText,
                  setFbText,
                  fbRating,
                  setFbRating,
                  fbCategory,
                  setFbCategory,
                  fbPreview,
                  scoreUnavailable,
                  feedbackSubmitting,
                  setFeedbackCaptureMethod,
                  onSubmitFeedback: handleSubmitFeedback,
                  onOpenQrModal: openQrModal,
                }}
                onServiceRequest={async (type, label) => {
                  await apiFetch('/api/service-requests', {
                    method: 'POST',
                    body: JSON.stringify({
                      session_id: activeSession.id,
                      request_type: type,
                      description: label,
                    }),
                  });
                  await qc.invalidateQueries({ queryKey: ['service-requests'] });
                  setBanner({ type: 'success', text: `Logged service request: ${label}` });
                }}
                onRequestBill={handleRequestBill}
              />
            )}
          </div>
        )}

        {/* ORDERS TAB */}
        {tab === 'orders' && (
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h1 className="text-lg font-semibold m-0">Active Orders</h1>
              {activeSession && (
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={openQrModal}
                    className="min-h-[38px] px-3 py-1.5 rounded-lg border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center gap-1"
                  >
                    <QrCode className="w-3.5 h-3.5" aria-hidden="true" /> QR Feedback
                  </button>
                  <button
                    type="button"
                    onClick={handleRequestBill}
                    className="min-h-[38px] px-3 py-1.5 rounded-lg bg-[#0F766E] text-white text-xs font-medium inline-flex items-center gap-1"
                  >
                    <Receipt className="w-3.5 h-3.5" aria-hidden="true" /> Request Bill
                  </button>
                </div>
              )}
            </div>

            {myOrders.length === 0 ? (
              <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 text-center text-sm text-[var(--text-muted)]">
                No orders placed yet.
              </div>
            ) : (
              myOrders.map((o) => (
                <div key={o.id} className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2">
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="font-semibold text-sm">
                        {o.order_number} · Table {o.table_number} (Round {o.round_number})
                      </div>
                      <div className="text-xs text-[var(--text-muted)]">
                        {o.ticket_number} · {formatINR(o.subtotal_paise)} · {formatISTTime(o.created_at)}
                      </div>
                    </div>
                    <span
                      className={`text-xs px-2.5 py-1 rounded-full font-semibold ${
                        o.status === 'READY'
                          ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                          : o.status === 'SERVED'
                            ? 'bg-slate-500/15 text-[var(--text-muted)]'
                            : 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                      }`}
                    >
                      {o.status}
                    </span>
                  </div>
                  <ul className="list-none p-0 m-0 space-y-1 text-xs">
                    {o.items.map((it) => {
                      const excluded = it.prep_status === 'CANCELLED' || it.prep_status === 'UNAVAILABLE';
                      return (
                        <li key={it.id} className={`flex justify-between ${excluded ? 'line-through opacity-60' : ''}`}>
                          <span>
                            {it.item_name} × {it.quantity}
                            {it.notes && <span> · {it.notes}</span>}
                            {it.customizations.length > 0 && (
                              <span className="text-[var(--text-muted)]"> ({it.customizations.join(', ')})</span>
                            )}
                            {excluded && <span className="ml-1.5 text-red-600 font-semibold">[{it.prep_status}]</span>}
                          </span>
                          <span>{formatINR(it.line_total_paise)}</span>
                        </li>
                      );
                    })}
                  </ul>
                  {o.status === 'READY' && (
                    <button
                      type="button"
                      onClick={() => handleMarkOrderStatus(o.id, 'SERVED')}
                      className="min-h-[44px] w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5"
                    >
                      <CheckCircle2 className="w-4 h-4" aria-hidden="true" /> Mark Food Served
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        )}

        {/* PROFILE & WEARABLE PAIRING TAB */}
        {tab === 'profile' && (
          <div className="space-y-4">
            <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
              <h1 className="text-lg font-semibold m-0">Wearable Pairing (NEUAURA One)</h1>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <select
                  aria-label="Select wearable device"
                  value={pairDeviceCode}
                  onChange={(e) => setPairDeviceCode(e.target.value)}
                  className="min-h-[42px] px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
                >
                  {(devicesQ.data || []).map((d) => (
                    <option key={d.id} value={d.device_code}>
                      {d.device_code} ({d.hardware_type})
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  aria-label="Pairing PIN"
                  value={pairCode}
                  onChange={(e) => setPairCode(e.target.value)}
                  placeholder="Pairing code (e.g. 1001)"
                  className="min-h-[42px] px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
                />
                <button
                  type="button"
                  onClick={handlePairWearable}
                  className="min-h-[42px] px-4 py-2 rounded-lg bg-[#0F766E] text-white text-sm font-medium"
                >
                  Pair Wearable
                </button>
              </div>
              {pairedDevice && (
                <div className="p-3 rounded-xl bg-[var(--bg-secondary)] flex items-center justify-between text-xs">
                  <div className="flex items-center gap-2">
                    <BatteryCharging className="w-4 h-4 text-emerald-600" aria-hidden="true" />
                    <span>
                      <strong>{pairedDevice.device_code}</strong> · Status: {pairedDevice.connection_status} · LED: {pairedDevice.led_state} · Last vibration: {pairedDevice.last_vibration || 'None'}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      await apiFetch(`/api/devices/${pairedDevice.device_code}/unpair`, { method: 'POST' });
                      qc.invalidateQueries({ queryKey: ['devices'] });
                    }}
                    className="px-2.5 py-1 rounded border border-[var(--border-subtle)]"
                  >
                    Unpair
                  </button>
                </div>
              )}
            </section>

            <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold m-0">Language & Appearance</h2>
                <ThemeToggle />
              </div>
              <div className="flex items-center gap-2">
                <Globe className="w-4 h-4 text-[#0F766E]" aria-hidden="true" />
                <label htmlFor="pref-lang" className="text-xs font-medium">Waiter Language:</label>
                <select
                  id="pref-lang"
                  value={user?.preferred_language || 'en'}
                  onChange={async (e) => {
                    const updated = await apiFetch('/api/auth/profile', {
                      method: 'PATCH',
                      body: JSON.stringify({ preferred_language: e.target.value }),
                    });
                    updateUser(updated);
                  }}
                  className="text-xs px-2.5 py-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)]"
                >
                  <option value="en">English</option>
                  <option value="te">Telugu (తెలుగు)</option>
                  <option value="hi">Hindi (हिन्दी)</option>
                </select>
              </div>
            </section>
          </div>
        )}
      </main>

      {/* Mobile-first Bottom Navigation */}
      <nav
        aria-label="Waiter primary navigation"
        className="fixed bottom-0 inset-x-0 z-30 border-t border-[var(--border-subtle)] bg-[var(--bg-surface)]/95 backdrop-blur"
      >
        <div className="max-w-3xl mx-auto grid grid-cols-5">
          {(
            [
              { id: 'home', label: 'Home', Icon: Home },
              { id: 'tables', label: 'Tables', Icon: Users },
              { id: 'assistant', label: 'Assistant', Icon: Mic },
              { id: 'orders', label: 'Orders', Icon: ClipboardList },
              { id: 'profile', label: 'Profile', Icon: UserIcon },
            ] as const
          ).map(({ id, label, Icon }) => {
            const active = tab === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                className={`min-h-[54px] py-2 flex flex-col items-center justify-center gap-1 text-[11px] font-medium transition ${
                  active ? 'text-[#0F766E] dark:text-[#14B8A6]' : 'text-[var(--text-muted)]'
                }`}
              >
                <Icon className="w-5 h-5" aria-hidden="true" />
                <span>{label}</span>
              </button>
            );
          })}
        </div>
      </nav>

      {/* QR Feedback Modal */}
      <ModalDialog open={qrModalOpen} onClose={() => setQrModalOpen(false)} title="Customer QR Feedback Link">
        {qrData && (
          <div className="text-center space-y-3">
            <img
              src={qrData.qr_image_base64}
              alt="QR code for customer session feedback"
              className="w-48 h-48 mx-auto rounded-xl border border-[var(--border-subtle)] bg-white p-2"
            />
            <p className="text-xs text-[var(--text-muted)] break-all">{qrData.feedback_url}</p>
            <a
              href={`/feedback/public/${qrData.feedback_token}`}
              target="_blank"
              rel="noreferrer"
              className="inline-block px-4 py-2 rounded-xl bg-[#0F766E] text-white text-xs font-medium no-underline"
            >
              Open Customer Feedback Form
            </a>
          </div>
        )}
      </ModalDialog>

      {/* Table Transfer Modal */}
      <ModalDialog
        open={Boolean(transferModalTable)}
        onClose={() => setTransferModalTable(null)}
        title={transferModalTable ? `Transfer Table ${transferModalTable.table_number}` : 'Transfer Table'}
      >
        <div className="space-y-3">
          <select
            aria-label="Select target waiter"
            value={transferTargetId}
            onChange={(e) => setTransferTargetId(e.target.value)}
            className="w-full min-h-[42px] px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
          >
            <option value="">Choose waiter…</option>
            {(employeesQ.data || [])
              .filter((e) => e.role === 'waiter')
              .map((w) => (
                <option key={w.user_id} value={w.user_id}>
                  {w.full_name} (@{w.username})
                </option>
              ))}
          </select>
          <button
            type="button"
            disabled={!transferTargetId || !transferModalTable}
            onClick={async () => {
              if (!transferModalTable || !transferTargetId) return;
              await apiFetch(`/api/tables/${transferModalTable.id}/transfer`, {
                method: 'PATCH',
                body: JSON.stringify({ target_waiter_id: transferTargetId }),
              });
              setTransferModalTable(null);
              qc.invalidateQueries({ queryKey: ['tables'] });
              qc.invalidateQueries({ queryKey: ['orders'] });
              qc.invalidateQueries({ queryKey: ['notifications'] });
              setBanner({ type: 'success', text: 'Table and active orders transferred.' });
            }}
            className="min-h-[44px] w-full py-2.5 rounded-xl bg-[#0F766E] text-white text-sm font-medium disabled:opacity-50"
          >
            Confirm Transfer
          </button>
        </div>
      </ModalDialog>
    </div>
  );
}
