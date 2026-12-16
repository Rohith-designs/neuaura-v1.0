import { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  BatteryCharging,
  Bell,
  Check,
  CheckCircle2,
  ClipboardList,
  Globe,
  Home,
  Languages,
  MessageSquareHeart,
  Mic,
  MicOff,
  Minus,
  Plus,
  QrCode,
  Radio,
  Receipt,
  RefreshCw,
  Send,
  Sparkles,
  Trash2,
  User as UserIcon,
  Users,
  UtensilsCrossed,
  Volume2,
} from 'lucide-react';
import { apiFetch } from '../services/api';
import { speakWithBrowserTTS, startBrowserMicRecording, type AudioRecorderHandle } from '../services/audioCapture';
import { useWebSocketChannel } from '../hooks/useWebSocket';
import { useAuthStore } from '../stores/authStore';
import { AppTopBar } from '../components/AppTopBar';
import { ModalDialog } from '../components/ModalDialog';
import { ThemeToggle } from '../components/ThemeToggle';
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
const sourceLabel = (source: string) => source === 'customer' ? 'Guest rating' :
  source === 'estimated' ? 'Estimated from comments' : source === 'manual' ? 'Entered by staff' : 'No clear rating';

type WaiterTab = 'home' | 'tables' | 'assistant' | 'orders' | 'profile';
type AssistantMode = 'order' | 'translation' | 'feedback' | 'service';
type RecordingTarget = 'order' | 'feedback' | 'translation-customer' | 'translation-waiter';

interface DraftItem {
  menu_item_id: string;
  item_code: string;
  item_name: string;
  quantity: number;
  unit_price_paise: number;
  line_total_paise: number;
  customizations: string[];
  notes?: string;
}

export function WaiterApp() {
  const { user, updateUser } = useAuthStore();
  const qc = useQueryClient();

  const [tab, setTab] = useState<WaiterTab>('home');
  const [assistantMode, setAssistantMode] = useState<AssistantMode>('order');
  const [selectedTableId, setSelectedTableId] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ type: 'success' | 'error' | 'info'; text: string } | null>(null);

  // Recording & Speech state
  const [isRecording, setIsRecording] = useState(false);
  const [audioProcessing, setAudioProcessing] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const [waveBars, setWaveBars] = useState<number[]>(Array(20).fill(0.08));
  const recorderRef = useRef<AudioRecorderHandle | null>(null);
  const speechRecRef = useRef<any>(null);
  const liveTranscriptRef = useRef('');
  const recordingTargetRef = useRef<RecordingTarget>('order');
  const recordingSessionIdRef = useRef<string | null>(null);
  const activeSessionIdRef = useRef<string | null>(null);
  const activeUiSessionRef = useRef<string | null>(null);
  const [transcript, setTranscript] = useState('');
  const [sessionTranscriptHistory, setSessionTranscriptHistory] = useState('');
  const [transcriptSource, setTranscriptSource] = useState<'manual' | 'mic' | 'sample'>('manual');
  const [inputLang, setInputLang] = useState('auto');
  const [audioMetrics, setAudioMetrics] = useState<any>(null);

  // Order Draft state
  const [draftId, setDraftId] = useState<string | null>(null);
  const [draftIntent, setDraftIntent] = useState<string | null>(null);
  const [translatedTranscript, setTranslatedTranscript] = useState('');
  const [draftItems, setDraftItems] = useState<DraftItem[]>([]);
  const [draftUndoStack, setDraftUndoStack] = useState<DraftItem[][]>([]);
  const [clarifications, setClarifications] = useState<string[]>([]);
  const [unavailableItems, setUnavailableItems] = useState<any[]>([]);
  const [specialInstructions, setSpecialInstructions] = useState('');
  const [extracting, setExtracting] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [confirmKey, setConfirmKey] = useState<string>('');
  const [manualAddItemId, setManualAddItemId] = useState('');

  // Two-way translation state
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
  const captureKey = useRef('');
  const [reviewed, setReviewed] = useState(false);
  const extractionLock = useRef(false);
  const lastHydrated = useRef<string | null>(null);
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

  // Live WebSocket updates
  const waiterWs = useWebSocketChannel('waiter', (msg) => {
    if (['ORDER_UPDATED', 'ORDER_CREATED', 'DEVICE_UPDATED', 'SERVICE_REQUEST_CREATED', 'SESSION_CLOSED'].includes(msg.event)) {
      qc.invalidateQueries({ queryKey: ['orders'] });
      qc.invalidateQueries({ queryKey: ['tables'] });
      qc.invalidateQueries({ queryKey: ['devices'] });
      qc.invalidateQueries({ queryKey: ['notifications'] });
      qc.invalidateQueries({ queryKey: ['service-requests'] });
    }
  });

  useWebSocketChannel('notifications', (msg) => {
    if (msg.event === 'ORDER_READY') {
      setBanner({
        type: 'success',
        text: `Kitchen Ready: Table ${msg.data.table_number} (${msg.data.order_number}) is ready to serve!`,
      });
      qc.invalidateQueries({ queryKey: ['notifications'] });
      qc.invalidateQueries({ queryKey: ['orders'] });
    }
  });

  useEffect(() => {
    if (!isRecording) {
      setRecordSeconds(0);
      return;
    }
    const id = window.setInterval(() => setRecordSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [isRecording]);

  useEffect(
    () => () => {
      speechRecRef.current?.stop?.();
      recorderRef.current?.cancel();
      window.speechSynthesis?.cancel();
    },
    []
  );

  const activeTable = useMemo(() => {
    const list = tablesQ.data || [];
    if (selectedTableId) {
      return list.find((t) => t.id === selectedTableId) || null;
    }
    return list.find((t) => t.active_session && t.assigned_waiter_id === user?.id) || null;
  }, [tablesQ.data, selectedTableId, user?.id]);

  const activeSession = activeTable?.active_session || null;
  activeSessionIdRef.current = activeSession?.id || null;
  useEffect(() => {
    setFbPreview(null);
    setScoreUnavailable(false);
    if (!fbText.trim() || !activeSession?.id || isRecording || audioProcessing || assistantMode !== 'feedback') return;
    let disposed = false;
    const timer = window.setTimeout(() => {
      apiFetch<FeedbackScore>('/api/feedback/score-preview', {
        method: 'POST',
        body: JSON.stringify({ original_text: fbText, category: fbCategory, rating: fbRating }),
      }).then(data => { if (!disposed) setFbPreview(data); })
        .catch(() => { if (!disposed) setScoreUnavailable(true); });
    }, 350);
    return () => { disposed = true; window.clearTimeout(timer); };
  }, [activeSession?.id, fbText, fbCategory, fbRating, assistantMode, isRecording, audioProcessing]);

  const sessionDraftsQ = useQuery({
    queryKey: ['order-drafts', activeSession?.id],
    queryFn: () => apiFetch<any[]>(`/api/orders/drafts/${activeSession?.id}`),
    enabled: !!activeSession?.id,
  });

  useEffect(() => {
    const sessionId = activeSession?.id || null;
    if (activeUiSessionRef.current === sessionId) return;
    activeUiSessionRef.current = sessionId;
    lastHydrated.current = null;
    setReviewed(false);
    captureKey.current = '';
    setFbCategory('auto');
    setFbPreview(null);
    setTranscript('');
    setSessionTranscriptHistory('');
    setTranscriptSource('manual');
    setInputLang('auto');
    setDraftId(null);
    setDraftIntent(null);
    setTranslatedTranscript('');
    setDraftItems([]);
    setDraftUndoStack([]);
    setConfirmKey('');
    setClarifications([]);
    setUnavailableItems([]);
    setSpecialInstructions('');
    setFbText('');
    setFbRating(null);
    setFeedbackCaptureMethod('MANUAL');
    setCustInput('');
    setWaiterInput('');
    setTransHistory([]);
  }, [activeSession?.id]);

  useEffect(() => {
    if (!activeSession || !sessionDraftsQ.data) return;
    const latestDraft = sessionDraftsQ.data.find((draft) => draft.status === 'DRAFT');
    if (!latestDraft || lastHydrated.current === latestDraft.id || draftItems.length || transcript.trim()) return;
    lastHydrated.current = latestDraft.id;
    setDraftId(latestDraft.id);
    setDraftIntent(latestDraft.intent);
    setTranscript('');
    setSessionTranscriptHistory(latestDraft.original_transcript || '');
    setTranscriptSource('manual');
    setTranslatedTranscript(latestDraft.translated_transcript || '');
    setDraftItems(latestDraft.items || []);
    setConfirmKey(`conf-${activeSession.id}-${Date.now()}`);
    setClarifications(latestDraft.clarification_questions || []);
    setUnavailableItems(latestDraft.unavailable_items || []);
  }, [activeSession?.id, sessionDraftsQ.data]);

  useEffect(() => {
    if (recordingSessionIdRef.current && recordingSessionIdRef.current !== activeSession?.id) {
      recorderRef.current?.cancel();
      recorderRef.current = null;
      speechRecRef.current?.stop?.();
      speechRecRef.current = null;
      recordingSessionIdRef.current = null;
      liveTranscriptRef.current = '';
      setIsRecording(false);
      setBanner({ type: 'info', text: 'Recording canceled because the active table or session changed.' });
    }
  }, [activeSession?.id]);

  const pairedDevice = useMemo(
    () => (devicesQ.data || []).find((d) => d.assigned_waiter_id === user?.id && d.connection_status !== 'DISCONNECTED') || null,
    [devicesQ.data, user?.id]
  );

  const myOrders = useMemo(
    () => (ordersQ.data || []).filter((o) => !activeSession || o.session_id === activeSession.id),
    [ordersQ.data, activeSession]
  );

  const readyOrders = useMemo(
    () => (ordersQ.data || []).filter((o) => o.status === 'READY'),
    [ordersQ.data]
  );

  const pendingServiceReqs = useMemo(
    () => (serviceReqsQ.data || []).filter((r) => r.status !== 'COMPLETED'),
    [serviceReqsQ.data]
  );

  const draftTotalPaise = useMemo(
    () => draftItems.reduce((acc, i) => acc + i.unit_price_paise * i.quantity, 0),
    [draftItems]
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

  async function toggleRecording(requestedTarget?: RecordingTarget) {
    if (isRecording) {
      const target = recordingTargetRef.current;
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
          const speaker = target === 'translation-customer' ? 'customer' : 'waiter';
          const language =
            target === 'translation-customer' ? custLang : target === 'translation-waiter' ? waiterLang : inputLang;
          fd.append('language', language);
          const procRes = await apiFetch('/api/audio/process', { method: 'POST', body: fd });
          setAudioMetrics(procRes);
          if (activeSessionIdRef.current !== sessionId) {
            setBanner({ type: 'info', text: 'Recording result discarded because the active table or session changed.' });
            return;
          }
          const recognizedText = (procRes.stt?.transcript || liveTranscriptRef.current).trim();
          if (procRes.stt?.error && !recognizedText) {
            throw new Error(`Speech recognition failed: ${procRes.stt.error}`);
          }
          if (recognizedText) {
            if (target === 'order') {
              setTranscript(recognizedText);
              setTranscriptSource('mic');
            }
            if (procRes.stt?.error) {
              setBanner({ type: 'info', text: `Using browser speech recognition because server transcription failed: ${procRes.stt.error}` });
            }
            if (target === 'feedback') {
              setFbText([previousFeedback.current, recognizedText].filter(Boolean).join('\n'));
              setFeedbackCaptureMethod('VOICE');
            } else if (target === 'translation-customer' || target === 'translation-waiter') {
              if (speaker === 'customer') setCustInput(recognizedText);
              else setWaiterInput(recognizedText);
              await handleTranslateTurn(speaker, recognizedText);
            }
          } else if (procRes.stt?.notice) {
            setBanner({ type: 'info', text: procRes.stt.notice });
          } else {
            throw new Error('Speech recognition returned no transcript. Retry or enter the words manually.');
          }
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
          setBanner({ type: 'error', text: err.message });
        } finally {
          setAudioProcessing(false);
          recordingSessionIdRef.current = null;
        }
      }
      return;
    }

    const target = requestedTarget || (assistantMode === 'feedback' ? 'feedback' : 'order');
    const language =
      target === 'translation-customer' ? custLang : target === 'translation-waiter' ? waiterLang : inputLang;
    if (!activeSession || activeSession.consent_status === 'REFUSED') {
      setBanner({ type: 'error', text: 'Voice unavailable. Use manual entry for this session.' });
      return;
    }

    try {
      const handle = await startBrowserMicRecording((_lvl, bars) => setWaveBars(bars));
      recorderRef.current = handle;
      recordingTargetRef.current = target;
      recordingSessionIdRef.current = activeSession.id;
      liveTranscriptRef.current = '';
      if (target === 'feedback') {
        // Keep each short answer tied to the prompt used for this capture.
        previousFeedback.current = [fbText.trim(), feedbackPrompts[fbCategory]].filter(Boolean).join('\n');
        setFeedbackCaptureMethod('VOICE');
      } else if (target === 'translation-customer') {
        setCustInput('');
      } else if (target === 'translation-waiter') {
        setWaiterInput('');
      } else {
        setTranscript('');
      }
      setInputLang(language);
      setIsRecording(true);
      if (target === 'order') {
        captureKey.current = '';
        setTranscriptSource('mic');
      }

      // Start Web Speech API live recognition alongside raw PCM capture if supported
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
          if (target === 'order') setTranscript(recognized);
          if (target === 'feedback') setFbText([previousFeedback.current, recognized].filter(Boolean).join('\n'));
          else if (target === 'translation-customer') setCustInput(recognized);
          else if (target === 'translation-waiter') setWaiterInput(recognized);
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
      setBanner({
        type: 'error',
        text: err.message || 'Microphone permission denied. You can still enter or select a transcript manually.',
      });
    }
  }

  async function handleExtractOrder(customText?: string) {
    const textToUse = (customText ?? transcript).trim();
    if (!activeSession) {
      setBanner({ type: 'error', text: 'Select a table with an active session first.' });
      return;
    }
    const sessionId = activeSession.id;
    if (!textToUse) {
      setBanner({ type: 'error', text: 'Enter or capture customer conversation first.' });
      return;
    }
    if (extractionLock.current) return;
    extractionLock.current = true;
    if (!captureKey.current) captureKey.current = globalThis.crypto?.randomUUID?.() || Date.now() + '-' + Math.random();
    setExtracting(true);
    try {
      const res = await apiFetch('/api/orders/extract', {
        method: 'POST',
        body: JSON.stringify({
          session_id: sessionId,
          transcript: textToUse,
          language: inputLang,
          source: transcriptSource,
          existing_draft_id: draftId,
          capture_id: captureKey.current,
          edited_items: draftItems.map(({ menu_item_id, quantity, customizations, notes }) =>
            ({ menu_item_id, quantity, customizations, notes: notes || '' })),
        }),
      });
      if (activeSessionIdRef.current !== sessionId) return;
      if (!res.replayed) setSessionTranscriptHistory((previous) =>
        [previous, textToUse].filter(Boolean).join('\n')
      );
      setReviewed(false);
      lastHydrated.current = res.draft_id;
      setDraftId(res.draft_id);
      setTranscript('');
      captureKey.current = '';
      setDraftIntent(res.intent);
      setTranslatedTranscript(res.translated_transcript || '');
      setClarifications(res.clarification_questions || []);
      setUnavailableItems(res.unavailable_items || []);
      setDraftUndoStack([]);
      setDraftItems(res.items || []);
      setConfirmKey(`conf-${sessionId}-${Date.now()}`);
      await qc.invalidateQueries({ queryKey: ['order-drafts', sessionId] });

      const serviceRequests = (res.service_requests || []).filter(
        (request: { request_type: string }) => request.request_type !== 'BILL'
      );
      if (serviceRequests.length > 0) {
        for (const sr of serviceRequests) {
          await apiFetch('/api/service-requests', {
            method: 'POST',
            body: JSON.stringify({
              session_id: sessionId,
              request_type: sr.request_type,
              description: sr.description,
            }),
          });
        }
        await qc.invalidateQueries({ queryKey: ['service-requests'] });
        if (res.intent === 'REQUEST_SERVICE') {
          setBanner({ type: 'info', text: 'Service request logged (not added to food order).' });
        }
      }
      if (res.intent === 'REQUEST_BILL') {
        await handleRequestBill();
      } else if (res.intent === 'PROVIDE_FEEDBACK') {
        setFbText(textToUse);
        setFeedbackCaptureMethod(transcriptSource === 'mic' ? 'VOICE' : 'MANUAL');
        setAssistantMode('feedback');
        setBanner({ type: 'info', text: 'Detected customer feedback. Switched to Feedback mode.' });
      }
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    } finally {
      extractionLock.current = false;
      setExtracting(false);
    }
  }

  function mutateDraft(updater: (items: DraftItem[]) => DraftItem[]) {
    setReviewed(false);
    setDraftUndoStack((prev) => [...prev, draftItems]);
    setDraftItems((prev) => updater(prev));
  }

  async function handleConfirmOrder() {
    if (!activeSession || draftItems.length === 0) return;
    const sessionId = activeSession.id;
    setConfirming(true);
    try {
      const key = confirmKey || `conf-${sessionId}-${Date.now()}`;
      const res = await apiFetch('/api/orders/confirm', {
        method: 'POST',
        body: JSON.stringify({
          session_id: sessionId,
          draft_id: draftId,
          idempotency_key: key,
          items: draftItems.map((it) => ({
            menu_item_id: it.menu_item_id,
            quantity: it.quantity,
            customizations: it.customizations,
            notes: it.notes || '',
          })),
          special_instructions: specialInstructions,
          original_transcript: transcript,
        }),
      });
      await qc.invalidateQueries({ queryKey: ['orders'] });
      await qc.invalidateQueries({ queryKey: ['tables'] });
      await qc.invalidateQueries({ queryKey: ['devices'] });
      await qc.invalidateQueries({ queryKey: ['order-drafts', sessionId] });
      if (activeSessionIdRef.current !== sessionId) {
        setBanner({ type: 'info', text: `Order ${res.order.order_number} was submitted for the previous table session.` });
        return;
      }
      setDraftItems([]);
      setDraftId(null);
      setClarifications([]);
      setUnavailableItems([]);
      setSpecialInstructions('');
      setTranscript('');
      setBanner({
        type: 'success',
        text: res.duplicate_prevented
          ? `Order ${res.order.order_number} already submitted (duplicate prevented).`
          : `Confirmed ${res.order.order_number} (${formatINR(res.order.subtotal_paise)}) and sent to Kitchen!`,
      });
      setTab('orders');
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    } finally {
      setConfirming(false);
    }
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

  async function handleTranslateTurn(speaker: 'customer' | 'waiter', textOverride?: string) {
    const text = (textOverride ?? (speaker === 'customer' ? custInput : waiterInput)).trim();
    if (!text) return;
    const sessionId = activeSession?.id || null;
    const src = speaker === 'customer' ? custLang : waiterLang;
    const tgt = speaker === 'customer' ? waiterLang : custLang;
    try {
      const res = await apiFetch('/api/translate-message', {
        method: 'POST',
        body: JSON.stringify({
          text,
          source_language: src,
          target_language: tgt,
          speaker,
          session_id: sessionId,
        }),
      });
      if (activeSessionIdRef.current !== sessionId) return;
      const entry = { id: Date.now(), speaker, ...res };
      setTransHistory((prev) => [entry, ...prev]);
      if (speaker === 'customer') setCustInput('');
      else setWaiterInput('');

      if (autoPlayTts) {
        setIsPlayingTts(true);
        try {
          const tts = await apiFetch<{ audio_base64?: string; mime_type?: string; use_browser_tts: boolean }>(
            '/api/speak',
            { method: 'POST', body: JSON.stringify({ text: res.translated_text, language: tgt }) }
          );
          if (!tts.use_browser_tts && tts.audio_base64) {
            const audio = new Audio(`data:${tts.mime_type || 'audio/wav'};base64,${tts.audio_base64}`);
            audio.onended = () => setIsPlayingTts(false);
            audio.onerror = () => setIsPlayingTts(false);
            await audio.play();
          } else {
            speakWithBrowserTTS(res.translated_text, tgt, () => setIsPlayingTts(false));
          }
        } catch {
          speakWithBrowserTTS(res.translated_text, tgt, () => setIsPlayingTts(false));
        }
      }
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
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
          language: inputLang,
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
          : `Feedback saved · ${res.overall_sentiment} · ${res.scoring?.score ? res.scoring.score + '/5 · ' : ''}${sourceLabel(res.scoring?.source)}.${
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
      setBanner({ type: 'success', text: `Bill ${bill.bill_number} requested (${formatINR(bill.total_paise)}). Cashier notified.` });
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    }
  }

  return (
    <div className="min-h-dvh flex flex-col bg-[var(--bg-page)] pb-20">
      <AppTopBar title="Waiter App" subtitle={`WS: ${waiterWs.status} · Hyderabad (INR)`} />

      {/* Persistent Active Table & Wearable Strip */}
      <div className="border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2">
        <div className="max-w-3xl mx-auto flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-[#0F766E] dark:text-[#14B8A6]">
              {activeTable ? `Table ${activeTable.table_number} (${activeTable.section_name})` : 'No table selected'}
            </span>
            {activeSession && (
              <span className="px-2 py-0.5 rounded-full bg-[var(--bg-secondary)]">
                {activeSession.customer_count} guests · {formatINR(activeSession.current_bill_paise)}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {pairedDevice ? (
              <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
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
                  className="px-3 py-2 rounded-xl bg-[#0F766E] text-white text-xs font-medium"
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

            {/* Ready Orders */}
            {readyOrders.length > 0 && (
              <section className="rounded-2xl border border-emerald-500/40 bg-emerald-500/10 p-4 space-y-2">
                <h2 className="text-sm font-semibold flex items-center gap-2 m-0 text-emerald-800 dark:text-emerald-200">
                  <Bell className="w-4 h-4" aria-hidden="true" /> Ready from Kitchen
                </h2>
                {readyOrders.map((o) => (
                  <div key={o.id} className="flex items-center justify-between gap-2 bg-[var(--bg-surface)] p-3 rounded-xl border border-[var(--border-subtle)]">
                    <div>
                      <div className="font-semibold text-sm">Table {o.table_number} · {o.order_number}</div>
                      <div className="text-xs text-[var(--text-muted)]">
                        {o.items.map((i) => `${i.item_name} × ${i.quantity}`).join(', ')}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleMarkOrderStatus(o.id, 'SERVED')}
                      className="px-3 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shrink-0"
                    >
                      Mark Served
                    </button>
                  </div>
                ))}
              </section>
            )}

            {/* Pending Service Requests */}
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
                      className="px-2.5 py-1 rounded-lg bg-[#0F766E] text-white text-xs font-medium"
                    >
                      Done
                    </button>
                  </div>
                ))}
              </section>
            )}

            {/* Recent Notifications */}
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
                        {new Date(n.created_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}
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
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-[var(--border-subtle)] text-xs"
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
                        className="flex-1 py-2 px-2 rounded-lg bg-[#0F766E] text-white text-xs font-medium"
                      >
                        {occupied ? 'Open Session' : 'Start Session'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setTransferModalTable(t)}
                        aria-label={`Transfer Table ${t.table_number}`}
                        className="px-2 py-2 rounded-lg border border-[var(--border-subtle)] text-xs"
                      >
                        <Users className="w-3.5 h-3.5" aria-hidden="true" />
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
                  className="px-4 py-2 rounded-xl bg-[#0F766E] text-white text-sm font-medium"
                >
                  Choose Table
                </button>
              </div>
            ) : (
              <>
                <p className="text-xs text-[var(--text-muted)] m-0" role="status">
                  {isRecording ? '● Recording • Tap stop to end capture' :
                    'Ask before recording. Use manual entry if the guest declines.'}
                </p>

                {/* 4 Assistant Modes */}
                <div className="grid grid-cols-4 gap-1.5 p-1 rounded-xl bg-[var(--bg-secondary)]" role="tablist" aria-label="Assistant modes">
                  {(
                    [
                      { id: 'order', label: 'Order', Icon: Sparkles },
                      { id: 'translation', label: 'Translate', Icon: Languages },
                      { id: 'feedback', label: 'Feedback', Icon: MessageSquareHeart },
                      { id: 'service', label: 'Service', Icon: UtensilsCrossed },
                    ] as const
                  ).map(({ id, label, Icon }) => (
                    <button
                      key={id}
                      type="button"
                      role="tab"
                      aria-selected={assistantMode === id}
                      onClick={() => setAssistantMode(id)}
                      className={`py-2 px-2 rounded-lg text-xs font-medium inline-flex items-center justify-center gap-1 transition ${
                        assistantMode === id
                          ? 'bg-[var(--bg-surface)] text-[#0F766E] dark:text-[#14B8A6] shadow-xs'
                          : 'text-[var(--text-muted)]'
                      }`}
                    >
                      <Icon className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>{label}</span>
                    </button>
                  ))}
                </div>

                {/* MODE A: ORDER CAPTURE & DRAFT REVIEW */}
                {assistantMode === 'order' && (
                  <div className="space-y-4">
                    <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <label htmlFor="order-lang" className="text-xs font-medium">Language</label>
                          <select
                            id="order-lang"
                            value={inputLang}
                            onChange={(e) => setInputLang(e.target.value)}
                            className="text-xs px-2 py-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)]"
                          >
                            <option value="auto">Auto-detect (EN / TE / HI)</option>
                            <option value="hi-en">Hindi + English</option>
                            <option value="te-en">Telugu + English</option>
                            <option value="en">English</option>
                            <option value="te">Telugu</option>
                            <option value="hi">Hindi</option>
                          </select>
                        </div>
                        <select
                          aria-label="Select demo sample conversation"
                          defaultValue=""
                          onChange={(e) => {
                            const sample = (samplesQ.data || []).find((s) => s.id === e.target.value);
                            if (sample) {
                              captureKey.current = '';
                              setTranscript(sample.transcript);
                              setTranscriptSource('sample');
                              setInputLang(sample.language);
                            }
                          }}
                          className="text-xs px-2 py-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] max-w-[230px]"
                        >
                          <option value="">Load Demo Sample Utterance…</option>
                          {(samplesQ.data || []).map((s) => (
                            <option key={s.id} value={s.id}>{s.label}</option>
                          ))}
                        </select>
                      </div>

                      {/* Recording Button & Live Waveform */}
                      <div className="flex items-center gap-3 p-3 rounded-xl bg-[var(--bg-secondary)]">
                        <button
                          type="button"
                          onClick={() => toggleRecording()}
                          disabled={audioProcessing || activeSession.consent_status === 'REFUSED'}
                          className={`w-14 h-14 rounded-full inline-flex items-center justify-center shrink-0 font-medium transition ${
                            isRecording
                              ? 'bg-red-600 text-white animate-pulse'
                              : 'bg-[#0F766E] hover:bg-[#0d655e] text-white disabled:opacity-40'
                          }`}
                          aria-label={isRecording ? 'Stop voice recording' : 'Start voice recording'}
                        >
                          {isRecording ? <MicOff className="w-6 h-6" /> : <Mic className="w-6 h-6" />}
                        </button>
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center justify-between text-xs mb-1">
                            <span className="font-medium">
                              {audioProcessing
                                ? 'Transcribing audio…'
                                : isRecording
                                ? `Recording live audio… (${recordSeconds}s)`
                                : activeSession.consent_status === 'REFUSED'
                                  ? 'Manual entry only'
                                  : 'Tap mic to capture authorized order'}
                            </span>
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--bg-surface)] text-[var(--text-muted)]">
                              {transcriptSource === 'sample'
                                ? 'SIMULATED SAMPLE'
                                : transcriptSource === 'mic'
                                  ? 'LIVE MIC'
                                  : 'MANUAL INPUT'}
                            </span>
                          </div>
                          <div className="h-6 flex items-end gap-1" aria-hidden="true">
                            {waveBars.map((b, i) => (
                              <span
                                key={i}
                                className="flex-1 rounded-full bg-[#14B8A6] transition-all"
                                style={{ height: `${Math.max(12, Math.round(b * 100))}%` }}
                              />
                            ))}
                          </div>
                        </div>
                      </div>

                      {audioMetrics && (
                        <div className="text-[11px] text-[var(--text-muted)] flex flex-wrap gap-3">
                          <span>DSP: {audioMetrics.noise_suppression_method}</span>
                          <span>RMS: {audioMetrics.rms_db_before} dB → {audioMetrics.rms_db_after} dB</span>
                          <span>VAD segments: {audioMetrics.speech_segments?.length || 0}</span>
                          <span>Latency: {audioMetrics.processing_latency_ms} ms</span>
                        </div>
                      )}

                      <div>
                        <label htmlFor="order-transcript" className="block text-xs font-medium mb-1">
                          Conversation Transcript (Editable)
                        </label>
                        {sessionTranscriptHistory && (
                          <details className="mb-2 rounded-lg bg-[var(--bg-secondary)] px-3 py-2 text-xs">
                            <summary className="cursor-pointer font-medium">Previous session transcript</summary>
                            <p className="mb-0 mt-2 whitespace-pre-wrap" dir="auto">{sessionTranscriptHistory}</p>
                          </details>
                        )}
                        <textarea
                          id="order-transcript"
                          rows={2}
                          value={transcript}
                          onChange={(e) => {
                            captureKey.current = '';
                            setTranscript(e.target.value);
                            setTranscriptSource('manual');
                          }}
                          placeholder='e.g. "Do chicken biryani, ek less spicy, ek bina onion ke, aur do fresh lime soda."'
                          className="w-full px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
                        />
                      </div>

                      <div className="flex gap-2">
                        <button
                          type="button"
                          disabled={extracting || isRecording || audioProcessing || !transcript.trim()}
                          onClick={() => handleExtractOrder()}
                          className="flex-1 py-2.5 px-4 rounded-xl bg-[#0F766E] hover:bg-[#0d655e] text-white text-sm font-medium disabled:opacity-50"
                        >
                          {extracting ? 'Extracting Order…' : 'Extract Structured Order'}
                        </button>
                      </div>
                    </section>

                    {/* Clarifications & Unavailable Alerts */}
                    {(clarifications.length > 0 || unavailableItems.length > 0) && (
                      <section className="rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 space-y-2">
                        <div className="flex items-center gap-2 text-sm font-semibold text-amber-800 dark:text-amber-200">
                          <AlertTriangle className="w-4 h-4" aria-hidden="true" /> Clarification Required
                        </div>
                        {clarifications.map((q, i) => (
                          <p key={i} className="text-xs m-0">{q}</p>
                        ))}
                        {clarifications.length > 0 && (
                          <label className="flex gap-2 items-center text-xs">
                            <input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} />
                            I checked these details with the guest
                          </label>
                        )}
                        {unavailableItems.map((u, i) => (
                          <p key={i} className="text-xs text-red-700 dark:text-red-300 m-0">
                            Unavailable: {u.item_name} — {u.reason}
                          </p>
                        ))}
                      </section>
                    )}

                    {/* Editable Order Draft Review */}
                    <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
                      <div className="flex items-center justify-between">
                        <div>
                          <h2 className="text-base font-semibold m-0">Order Draft Review</h2>
                          {translatedTranscript && (
                            <p className="text-xs text-[var(--text-muted)] m-0 mt-0.5">
                              Translated: “{translatedTranscript}”
                            </p>
                          )}
                        </div>
                        {draftIntent && (
                          <span className="text-[11px] px-2 py-0.5 rounded bg-[var(--bg-secondary)] font-mono">
                            {draftIntent}
                          </span>
                        )}
                      </div>

                      {/* Manual Menu Item Adder (works even if customer refused voice!) */}
                      <div className="flex gap-2">
                        <select
                          aria-label="Add menu item manually"
                          value={manualAddItemId}
                          onChange={(e) => setManualAddItemId(e.target.value)}
                          className="flex-1 text-xs px-2.5 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)]"
                        >
                          <option value="">Add menu item manually…</option>
                          {(menuQ.data?.items || [])
                            .filter((m) => m.available)
                            .map((m) => (
                              <option key={m.id} value={m.id}>
                                {m.name} ({formatINR(m.price_paise)})
                              </option>
                            ))}
                        </select>
                        <button
                          type="button"
                          onClick={() => {
                            const found = (menuQ.data?.items || []).find((m) => m.id === manualAddItemId);
                            if (!found) return;
                            mutateDraft((prev) => [
                              ...prev,
                              {
                                menu_item_id: found.id,
                                item_code: found.item_code,
                                item_name: found.name,
                                quantity: 1,
                                unit_price_paise: found.price_paise,
                                line_total_paise: found.price_paise,
                                customizations: [],
                              },
                            ]);
                            if (!confirmKey && activeSession) {
                              setConfirmKey(`conf-${activeSession.id}-${Date.now()}`);
                            }
                          }}
                          className="px-3 py-2 rounded-lg border border-[var(--border-subtle)] text-xs font-medium hover:bg-[var(--bg-secondary)]"
                        >
                          + Add
                        </button>
                      </div>

                      {draftItems.length === 0 ? (
                        <p className="text-xs text-[var(--text-muted)] py-3 text-center">
                          No items in draft yet. Capture speech or add items manually above.
                        </p>
                      ) : (
                        <div className="space-y-2.5">
                          {draftItems.map((it, idx) => {
                            const menuDef = (menuQ.data?.items || []).find((m) => m.id === it.menu_item_id);
                            return (
                              <div key={`${it.menu_item_id}-${idx}`} className="p-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] space-y-2">
                                <div className="flex items-center justify-between gap-2">
                                  <div>
                                    <div className="font-semibold text-sm">{it.item_name}</div>
                                    <div className="text-xs text-[var(--text-muted)]">
                                      {formatINR(it.unit_price_paise)} each · Line: {formatINR(it.unit_price_paise * it.quantity)}
                                    </div>
                                  </div>
                                  <div className="flex items-center gap-1.5">
                                    <button
                                      type="button"
                                      aria-label={`Decrease ${it.item_name}`}
                                      onClick={() =>
                                        mutateDraft((prev) =>
                                          prev.map((p, i) =>
                                            i === idx && p.quantity > 1
                                              ? { ...p, quantity: p.quantity - 1, line_total_paise: p.unit_price_paise * (p.quantity - 1) }
                                              : p
                                          )
                                        )
                                      }
                                      className="w-8 h-8 rounded-lg border border-[var(--border-subtle)] inline-flex items-center justify-center"
                                    >
                                      <Minus className="w-3.5 h-3.5" />
                                    </button>
                                    <span className="w-7 text-center text-sm font-semibold">{it.quantity}</span>
                                    <button
                                      type="button"
                                      aria-label={`Increase ${it.item_name}`}
                                      onClick={() =>
                                        mutateDraft((prev) =>
                                          prev.map((p, i) =>
                                            i === idx
                                              ? { ...p, quantity: p.quantity + 1, line_total_paise: p.unit_price_paise * (p.quantity + 1) }
                                              : p
                                          )
                                        )
                                      }
                                      className="w-8 h-8 rounded-lg border border-[var(--border-subtle)] inline-flex items-center justify-center"
                                    >
                                      <Plus className="w-3.5 h-3.5" />
                                    </button>
                                    <button
                                      type="button"
                                      aria-label={`Remove ${it.item_name}`}
                                      onClick={() => mutateDraft((prev) => prev.filter((_, i) => i !== idx))}
                                      className="w-8 h-8 rounded-lg border border-red-500/30 text-red-600 inline-flex items-center justify-center"
                                    >
                                      <Trash2 className="w-3.5 h-3.5" />
                                    </button>
                                  </div>
                                </div>
                                {/* Customization toggles */}
                                {menuDef && menuDef.allowed_customizations.length > 0 && (
                                  <div className="flex flex-wrap gap-1.5">
                                    {menuDef.allowed_customizations.map((cust) => {
                                      const active = it.customizations.includes(cust);
                                      return (
                                        <button
                                          key={cust}
                                          type="button"
                                          onClick={() =>
                                            mutateDraft((prev) =>
                                              prev.map((p, i) =>
                                                i === idx
                                                  ? {
                                                      ...p,
                                                      customizations: active
                                                        ? p.customizations.filter((c) => c !== cust)
                                                        : [...p.customizations, cust],
                                                    }
                                                  : p
                                              )
                                            )
                                          }
                                          className={`px-2 py-0.5 rounded-full text-[11px] border transition ${
                                            active
                                              ? 'bg-[#0F766E] text-white border-[#0F766E]'
                                              : 'border-[var(--border-subtle)] text-[var(--text-muted)]'
                                          }`}
                                        >
                                          {cust}
                                        </button>
                                      );
                                    })}
                                  </div>
                                )}
                                <label className="block text-xs font-medium">
                                  Customization message · {it.item_name}
                                  <input
                                    type="text"
                                    aria-label={`Customization message for ${it.item_name}`}
                                    value={it.notes || ''}
                                    onChange={e => {
                                      const note = e.currentTarget.value;
                                      mutateDraft(prev => prev.map((item, i) => i === idx ? { ...item, notes: note } : item));
                                    }}
                                    placeholder="Less onions, extra lemon…"
                                    className="mt-1 w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]"
                                  />
                                </label>
                              </div>
                            );
                          })}

                          <input
                            type="text"
                            value={specialInstructions}
                            onChange={(e) => setSpecialInstructions(e.target.value)}
                            placeholder="Optional kitchen instructions (e.g., serve starters first)"
                            className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-xs"
                          />

                          <div className="flex items-center justify-between pt-2 border-t border-[var(--border-subtle)]">
                            <div className="text-sm">
                              Estimated Subtotal: <strong className="text-base">{formatINR(draftTotalPaise)}</strong>
                            </div>
                            <div className="flex gap-2">
                              {draftUndoStack.length > 0 && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    const prev = draftUndoStack[draftUndoStack.length - 1];
                                    setDraftUndoStack((s) => s.slice(0, -1));
                                    setDraftItems(prev);
                                  }}
                                  className="px-3 py-2 rounded-xl border border-[var(--border-subtle)] text-xs"
                                >
                                  Undo
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => {
                                  const summary = draftItems
                                    .map((i) => `${i.quantity} ${i.item_name} ${i.customizations.join(' ')} ${i.notes || ''}`)
                                    .join(', ');
                                  speakWithBrowserTTS(`Confirming your order: ${summary}`, 'en');
                                }}
                                className="px-3 py-2 rounded-xl border border-[var(--border-subtle)] text-xs inline-flex items-center gap-1"
                              >
                                <Volume2 className="w-3.5 h-3.5" aria-hidden="true" /> Read Back
                              </button>
                            </div>
                          </div>

                          <div className="flex gap-2 pt-1">
                            <button
                              type="button"
                              onClick={() => {
                                setDraftItems([]);
                                setDraftId(null);
                              }}
                              className="px-4 py-3 rounded-xl border border-[var(--border-subtle)] text-xs font-medium"
                            >
                              Cancel Draft
                            </button>
                            <button
                              type="button"
                              disabled={confirming || extracting || isRecording || audioProcessing || (clarifications.length > 0 && !reviewed)}
                              onClick={handleConfirmOrder}
                              className="flex-1 py-3 px-4 rounded-xl bg-[#0F766E] hover:bg-[#0d655e] text-white text-sm font-semibold inline-flex items-center justify-center gap-2 disabled:opacity-50"
                            >
                              <Check className="w-4 h-4" aria-hidden="true" />
                              {confirming ? 'Sending to Kitchen…' : 'Confirm & Send to Kitchen'}
                            </button>
                          </div>
                        </div>
                      )}
                    </section>
                  </div>
                )}

                {/* MODE B: TWO-WAY VOICE TRANSLATION */}
                {assistantMode === 'translation' && (
                  <div className="space-y-4">
                    {(audioProcessing ||
                      (isRecording &&
                        (recordingTargetRef.current === 'translation-customer' ||
                          recordingTargetRef.current === 'translation-waiter'))) && (
                      <p className="m-0 rounded-lg bg-[var(--bg-secondary)] px-3 py-2 text-xs" role="status">
                        {audioProcessing
                          ? 'Transcribing and translating audio…'
                          : `Recording ${recordingTargetRef.current === 'translation-customer' ? 'customer' : 'waiter'} speech (${recordSeconds}s)`}
                      </p>
                    )}
                    <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="text-[var(--text-muted)]">
                        Two-way translation never creates food orders automatically.
                      </span>
                      <div className="flex items-center gap-3">
                        <label className="inline-flex items-center gap-1.5 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={autoPlayTts}
                            onChange={(e) => setAutoPlayTts(e.target.checked)}
                          />
                          Auto-play audio
                        </label>
                        {isPlayingTts && (
                          <button
                            type="button"
                            onClick={() => {
                              window.speechSynthesis?.cancel();
                              setIsPlayingTts(false);
                            }}
                            className="px-2 py-1 rounded bg-red-600 text-white text-[11px]"
                          >
                            Stop Playback
                          </button>
                        )}
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      {/* Customer Panel */}
                      <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2.5">
                        <div className="flex items-center justify-between">
                          <h2 className="text-sm font-semibold m-0">Customer Panel</h2>
                          <select
                            aria-label="Customer language"
                            value={custLang}
                            onChange={(e) => setCustLang(e.target.value)}
                            className="text-xs px-2 py-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)]"
                          >
                            <option value="hi">Hindi (हिन्दी)</option>
                            <option value="te">Telugu (తెలుగు)</option>
                            <option value="en">English</option>
                          </select>
                        </div>
                        <textarea
                          rows={2}
                          value={custInput}
                          onChange={(e) => setCustInput(e.target.value)}
                          placeholder="Customer speech or phrase…"
                          className="w-full px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
                        />
                        <div className="grid grid-cols-2 gap-2">
                          <button
                            type="button"
                            onClick={() => toggleRecording('translation-customer')}
                            disabled={audioProcessing || (isRecording && recordingTargetRef.current !== 'translation-customer')}
                            className="py-2 rounded-xl border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center justify-center gap-1.5 disabled:opacity-50"
                          >
                            {isRecording && recordingTargetRef.current === 'translation-customer' ? (
                              <MicOff className="w-3.5 h-3.5" aria-hidden="true" />
                            ) : (
                              <Mic className="w-3.5 h-3.5" aria-hidden="true" />
                            )}
                            {isRecording && recordingTargetRef.current === 'translation-customer' ? 'Stop recording' : 'Record customer'}
                          </button>
                          <button
                            type="button"
                            onClick={() => handleTranslateTurn('customer')}
                            className="py-2 rounded-xl bg-[#0F766E] text-white text-xs font-medium inline-flex items-center justify-center gap-1.5"
                          >
                            <Send className="w-3.5 h-3.5" aria-hidden="true" /> Translate to Waiter
                          </button>
                        </div>
                      </section>

                      {/* Waiter Panel */}
                      <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2.5">
                        <div className="flex items-center justify-between">
                          <h2 className="text-sm font-semibold m-0">Waiter Panel</h2>
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              aria-label="Swap languages"
                              onClick={() => {
                                const c = custLang;
                                setCustLang(waiterLang);
                                setWaiterLang(c);
                              }}
                              className="px-2 py-1 rounded border border-[var(--border-subtle)] text-[11px]"
                            >
                              Swap
                            </button>
                            <select
                              aria-label="Waiter language"
                              value={waiterLang}
                              onChange={(e) => setWaiterLang(e.target.value)}
                              className="text-xs px-2 py-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)]"
                            >
                              <option value="te">Telugu (తెలుగు)</option>
                              <option value="hi">Hindi (हिन्दी)</option>
                              <option value="en">English</option>
                            </select>
                          </div>
                        </div>
                        <textarea
                          rows={2}
                          value={waiterInput}
                          onChange={(e) => setWaiterInput(e.target.value)}
                          placeholder="Waiter response (e.g. Your order will be ready in 10 minutes.)"
                          className="w-full px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
                        />
                        <div className="grid grid-cols-2 gap-2">
                          <button
                            type="button"
                            onClick={() => toggleRecording('translation-waiter')}
                            disabled={audioProcessing || (isRecording && recordingTargetRef.current !== 'translation-waiter')}
                            className="py-2 rounded-xl border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center justify-center gap-1.5 disabled:opacity-50"
                          >
                            {isRecording && recordingTargetRef.current === 'translation-waiter' ? (
                              <MicOff className="w-3.5 h-3.5" aria-hidden="true" />
                            ) : (
                              <Mic className="w-3.5 h-3.5" aria-hidden="true" />
                            )}
                            {isRecording && recordingTargetRef.current === 'translation-waiter' ? 'Stop recording' : 'Record waiter'}
                          </button>
                          <button
                            type="button"
                            onClick={() => handleTranslateTurn('waiter')}
                            className="py-2 rounded-xl bg-[#16191D] text-white text-xs font-medium inline-flex items-center justify-center gap-1.5"
                          >
                            <Send className="w-3.5 h-3.5" aria-hidden="true" /> Translate to Customer
                          </button>
                        </div>
                      </section>
                    </div>

                    <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2">
                      <h3 className="text-sm font-semibold m-0">Translation History</h3>
                      {transHistory.length === 0 ? (
                        <p className="text-xs text-[var(--text-muted)]">No translated turns yet.</p>
                      ) : (
                        transHistory.map((item) => (
                          <div key={item.id} className="p-3 rounded-xl bg-[var(--bg-secondary)] flex items-start justify-between gap-3">
                            <div className="space-y-0.5 text-xs">
                              <div className="font-semibold uppercase text-[10px] text-[#0F766E] dark:text-[#14B8A6]">
                                {item.speaker} ({item.source_language} → {item.target_language})
                              </div>
                              <div className="text-[var(--text-muted)]">Original: {item.original_text}</div>
                              <div className="font-medium text-sm text-[var(--text-primary)]">{item.translated_text}</div>
                            </div>
                            <button
                              type="button"
                              aria-label="Replay translation"
                              onClick={() => speakWithBrowserTTS(item.translated_text, item.target_language)}
                              className="p-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] shrink-0"
                            >
                              <Volume2 className="w-4 h-4" aria-hidden="true" />
                            </button>
                          </div>
                        ))
                      )}
                    </section>
                  </div>
                )}

                {/* MODE C: FEEDBACK MODE */}
                {assistantMode === 'feedback' && (
                  <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h2 className="text-base font-semibold m-0">Customer Feedback Capture</h2>
                      <button
                        type="button"
                        onClick={openQrModal}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--border-subtle)] text-xs font-medium"
                      >
                        <QrCode className="w-3.5 h-3.5" aria-hidden="true" /> Customer QR Link
                      </button>
                    </div>
                    <div className="rounded-xl bg-[var(--bg-secondary)] p-3 space-y-2">
                      <label className="block text-xs font-semibold">Question for the guest
                        <select aria-label="Feedback category" value={fbCategory}
                          disabled={isRecording || audioProcessing}
                          onChange={(e) => setFbCategory(e.target.value)}
                          className="mt-1 w-full text-sm rounded-lg p-2 bg-[var(--bg-page)]">
                          <option value="auto">Auto-detect topics from conversation</option>
                          {Object.keys(feedbackPrompts).map(key =>
                            <option key={key} value={key}>{key.replaceAll('_', ' ')}</option>)}
                        </select>
                      </label>
                      {fbCategory === 'auto' ?
                        <ol className="my-1 pl-5 text-sm space-y-1">
                          <li>How was the food?</li>
                          <li>How was the speed of service?</li>
                          <li>How was your overall experience?</li>
                        </ol> : <p className="text-sm m-0">{feedbackPrompts[fbCategory]}</p>}
                      <p className="text-xs m-0">Select a topic before recording a short answer. Each new answer is appended below.</p>
                      <p className="text-xs m-0">Optional follow-up · How many stars out of five would you give it?</p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <label htmlFor="feedback-language" className="text-xs font-medium">Customer language</label>
                      <select
                        id="feedback-language"
                        value={inputLang}
                        onChange={(e) => setInputLang(e.target.value)}
                        className="text-xs px-2 py-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)]"
                      >
                        <option value="auto">Auto-detect</option>
                        <option value="hi-en">Hindi + English</option>
                        <option value="te-en">Telugu + English</option>
                        <option value="en">English</option>
                        <option value="te">Telugu</option>
                        <option value="hi">Hindi</option>
                      </select>
                      <button
                        type="button"
                        onClick={() => toggleRecording()}
                        disabled={audioProcessing || (isRecording && recordingTargetRef.current !== 'feedback')}
                        className="ml-auto inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-[#0F766E] text-white text-xs font-medium disabled:opacity-50"
                      >
                        {isRecording && recordingTargetRef.current === 'feedback' ? (
                          <MicOff className="w-4 h-4" aria-hidden="true" />
                        ) : (
                          <Mic className="w-4 h-4" aria-hidden="true" />
                        )}
                        {isRecording && recordingTargetRef.current === 'feedback' ? 'Stop recording' : 'Record feedback'}
                      </button>
                    </div>
                    {(isRecording && recordingTargetRef.current === 'feedback' || audioProcessing) && (
                      <div className="rounded-lg bg-[var(--bg-secondary)] px-3 py-2 text-xs" role="status">
                        {isRecording ? `Recording customer feedback (${recordSeconds}s)` : 'Transcribing feedback audio…'}
                      </div>
                    )}
                    {isRecording && recordingTargetRef.current === 'feedback' && (
                      <div className="h-8 flex items-end gap-1" aria-label="Feedback audio waveform">
                        {waveBars.map((bar, index) => (
                          <span
                            key={index}
                            className="flex-1 rounded-full bg-[#14B8A6]"
                            style={{ height: `${Math.max(12, Math.round(bar * 100))}%` }}
                          />
                        ))}
                      </div>
                    )}
                    <div className="flex gap-2 items-center">
                      <span className="text-xs font-medium">Overall · optional</span>
                      {[1, 2, 3, 4, 5].map((star) => (
                        <button
                          key={star}
                          type="button"
                          onClick={() => setFbRating(fbRating === star ? null : star)}
                          className={`w-8 h-8 rounded-lg text-xs font-bold border ${
                            fbRating !== null && fbRating >= star
                              ? 'bg-amber-500 text-white border-amber-500'
                              : 'border-[var(--border-subtle)]'
                          }`}
                        >
                          {star}★
                        </button>
                      ))}
                    </div>
                    <textarea
                      rows={3}
                      value={fbText}
                      onChange={(e) => {
                        setFbText(e.target.value);
                        if (feedbackCaptureMethod !== 'VOICE') setFeedbackCaptureMethod('MANUAL');
                      }}
                      placeholder='e.g. "Biryani taste chala bagundi, kani service konchem late ayyindi."'
                      className="w-full px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
                    />
                    {fbPreview && (
                      <div className="p-3 rounded-xl bg-[var(--bg-secondary)] space-y-2 text-xs" aria-live="polite">
                        <strong>Overall · {fbPreview.score ? fbPreview.score + '/5 · ' : ''}{sourceLabel(fbPreview.source)}</strong>
                        {fbPreview.ratings.map(row =>
                          <div key={row.category}>
                            {row.category.replaceAll('_', ' ')} · {row.score}/5 · {sourceLabel(row.source)}
                            {row.evidence && <p className="m-0 text-[var(--text-muted)]">{row.evidence}</p>}
                          </div>
                        )}
                      </div>
                    )}
                    {scoreUnavailable && <p className="text-xs">Score preview unavailable. You can still save the comment.</p>}
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => handleSubmitFeedback(true)}
                        disabled={isRecording || audioProcessing || feedbackSubmitting}
                        className="px-4 py-2.5 rounded-xl border border-[var(--border-subtle)] text-xs font-medium"
                      >
                        Skip Feedback
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSubmitFeedback(false)}
                        disabled={isRecording || audioProcessing || feedbackSubmitting || !fbText.trim()}
                        className="flex-1 py-2.5 px-4 rounded-xl bg-[#0F766E] text-white text-sm font-medium disabled:opacity-50"
                      >
                        {feedbackSubmitting ? 'Saving Feedback…' : 'Submit & Analyze Sentiment'}
                      </button>
                    </div>
                  </section>
                )}

                {/* MODE D: SERVICE REQUEST MODE */}
                {assistantMode === 'service' && (
                  <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
                    <h2 className="text-base font-semibold m-0">Quick Service Requests</h2>
                    <p className="text-xs text-[var(--text-muted)] m-0">
                      Logged separately from food orders so bills stay accurate.
                    </p>
                    <div className="grid grid-cols-2 gap-2">
                      {[
                        { type: 'WATER', label: 'Bring Drinking Water' },
                        { type: 'SPOONS', label: 'Bring Extra Spoons' },
                        { type: 'PLATES', label: 'Bring Extra Plates' },
                        { type: 'CLEAN_TABLE', label: 'Clean Table' },
                        { type: 'CONDIMENTS', label: 'Bring Extra Chutney' },
                        { type: 'MANAGER', label: 'Call Manager' },
                      ].map((req) => (
                        <button
                          key={req.type}
                          type="button"
                          onClick={async () => {
                            await apiFetch('/api/service-requests', {
                              method: 'POST',
                              body: JSON.stringify({
                                session_id: activeSession.id,
                                request_type: req.type,
                                description: req.label,
                              }),
                            });
                            await qc.invalidateQueries({ queryKey: ['service-requests'] });
                            setBanner({ type: 'success', text: `Logged service request: ${req.label}` });
                          }}
                          className="p-3 rounded-xl border border-[var(--border-subtle)] hover:border-[#14B8A6] text-xs font-medium text-left bg-[var(--bg-page)]"
                        >
                          {req.label}
                        </button>
                      ))}
                    </div>
                    <button
                      type="button"
                      onClick={handleRequestBill}
                      className="w-full py-3 rounded-xl bg-[#16191D] text-white text-sm font-medium inline-flex items-center justify-center gap-2"
                    >
                      <Receipt className="w-4 h-4" aria-hidden="true" /> Request Table Bill
                    </button>
                  </section>
                )}
              </>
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
                    className="px-3 py-1.5 rounded-lg border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center gap-1"
                  >
                    <QrCode className="w-3.5 h-3.5" aria-hidden="true" /> QR Feedback
                  </button>
                  <button
                    type="button"
                    onClick={handleRequestBill}
                    className="px-3 py-1.5 rounded-lg bg-[#0F766E] text-white text-xs font-medium inline-flex items-center gap-1"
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
                      <div className="text-xs text-[var(--text-muted)]">{o.ticket_number} · {formatINR(o.subtotal_paise)}</div>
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
                    {o.items.map((it) => (
                      <li key={it.id} className="flex justify-between">
                        <span>
                          {it.item_name} × {it.quantity}
                          {it.notes && <span> · {it.notes}</span>}
                          {it.customizations.length > 0 && (
                            <span className="text-[var(--text-muted)]"> ({it.customizations.join(', ')})</span>
                          )}
                        </span>
                        <span>{formatINR(it.line_total_paise)}</span>
                      </li>
                    ))}
                  </ul>
                  {o.status === 'READY' && (
                    <button
                      type="button"
                      onClick={() => handleMarkOrderStatus(o.id, 'SERVED')}
                      className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5"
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
                  className="px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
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
                  className="px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
                />
                <button
                  type="button"
                  onClick={handlePairWearable}
                  className="px-4 py-2 rounded-lg bg-[#0F766E] text-white text-sm font-medium"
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
                className={`py-2.5 flex flex-col items-center gap-1 text-[11px] font-medium transition ${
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
            className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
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
              setBanner({ type: 'success', text: 'Table transferred.' });
            }}
            className="w-full py-2.5 rounded-xl bg-[#0F766E] text-white text-sm font-medium disabled:opacity-50"
          >
            Confirm Transfer
          </button>
        </div>
      </ModalDialog>
    </div>
  );
}
