import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  Check,
  Languages,
  MessageSquareHeart,
  Mic,
  MicOff,
  Minus,
  Plus,
  QrCode,
  Radio,
  Receipt,
  Search,
  Send,
  Sparkles,
  Trash2,
  UtensilsCrossed,
  Volume2,
} from 'lucide-react';
import { ConsentBanner } from '../components/ConsentBanner';
import type { DraftItem, TranscriptSource } from '../hooks/useOrderDraft';
import type { RecordingTarget } from '../hooks/useVoiceCapture';
import type { WearableTranscriptState } from '../hooks/useWearableTranscript';
import { speakWithBrowserTTS } from '../services/audioCapture';
import { formatISTTimeWithSeconds } from '../utils/time';
import { formatINR, type MenuItem } from '../types';

export type AssistantMode = 'order' | 'translation' | 'feedback' | 'service';
export type OrderInputSourceMode = 'browser_mic' | 'wearable';

const FREQUENT_CODES = ['SB003', 'SB001', 'CB001', 'IB001', 'FL001', 'BV002', 'BV004'];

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

const sourceLabel = (source: string) =>
  source === 'customer'
    ? 'Guest rating'
    : source === 'estimated'
      ? 'Estimated from comments'
      : source === 'manual'
        ? 'Entered by staff'
        : 'No clear rating';

interface WaiterAssistantViewProps {
  activeTable: { table_number: string; section_name: string } | null;
  activeSession: {
    id: string;
    consent_status: string;
    customer_count: number;
    current_bill_paise: number;
  };
  assistantMode: AssistantMode;
  setAssistantMode: (m: AssistantMode) => void;
  onConsentUpdate: (granted: boolean, method: string) => Promise<void>;
  menuItems: MenuItem[];
  samples: any[];
  inputSourceMode: OrderInputSourceMode;
  onChangeInputSourceMode: (mode: OrderInputSourceMode) => void;
  autoExtractOrder: boolean;
  onChangeAutoExtractOrder: (enabled: boolean) => void;
  wearable: WearableTranscriptState;
  voice: {
    isRecording: boolean;
    audioProcessing: boolean;
    recordSeconds: number;
    waveBars: number[];
    audioMetrics: any;
    recordingTargetRef: React.MutableRefObject<RecordingTarget>;
    onToggleRecording: (target: RecordingTarget) => void;
  };
  orderDraft: {
    transcript: string;
    setTranscript: (s: string) => void;
    sessionTranscriptHistory: string;
    transcriptSource: TranscriptSource;
    setTranscriptSource: (s: TranscriptSource) => void;
    inputLang: string;
    setInputLang: (l: string) => void;
    draftIntent: string | null;
    translatedTranscript: string;
    draftItems: DraftItem[];
    setDraftItems: React.Dispatch<React.SetStateAction<DraftItem[]>>;
    draftUndoStack: DraftItem[][];
    setDraftUndoStack: React.Dispatch<React.SetStateAction<DraftItem[][]>>;
    clarifications: string[];
    unavailableItems: any[];
    specialInstructions: string;
    setSpecialInstructions: (s: string) => void;
    reviewed: boolean;
    setReviewed: (b: boolean) => void;
    extracting: boolean;
    confirming: boolean;
    pipelineInfo: any;
    draftTotalPaise: number;
    mutateDraft: (fn: (items: DraftItem[]) => DraftItem[]) => void;
    addMenuItemToDraft: (item: MenuItem) => void;
    clearDraft: () => void;
    handleExtractOrder: (
      customText?: string,
      overrides?: { language?: string; source?: TranscriptSource }
    ) => Promise<boolean>;
    handleConfirmOrder: () => Promise<void>;
  };
  translation: {
    wearableSpeaker: 'auto' | 'customer' | 'waiter';
    setWearableSpeaker: (value: 'auto' | 'customer' | 'waiter') => void;
    custLang: string;
    setCustLang: (l: string) => void;
    waiterLang: string;
    setWaiterLang: (l: string) => void;
    custInput: string;
    setCustInput: (s: string) => void;
    waiterInput: string;
    setWaiterInput: (s: string) => void;
    autoPlayTts: boolean;
    setAutoPlayTts: (b: boolean) => void;
    isPlayingTts: boolean;
    stopPlayback: () => void;
    transHistory: any[];
    onTranslateTurn: (speaker: 'customer' | 'waiter') => Promise<boolean>;
  };
  feedback: {
    fbText: string;
    setFbText: (s: string) => void;
    fbRating: number | null;
    setFbRating: (n: number | null) => void;
    fbCategory: string;
    setFbCategory: (c: string) => void;
    fbPreview: any;
    scoreUnavailable: boolean;
    feedbackSubmitting: boolean;
    setFeedbackCaptureMethod: (m: 'VOICE' | 'MANUAL') => void;
    onSubmitFeedback: (skipped: boolean) => Promise<void>;
    onOpenQrModal: () => void;
  };
  onServiceRequest: (type: string, label: string) => Promise<void>;
  onRequestBill: () => Promise<void>;
}

export function WaiterAssistantView({
  activeTable,
  activeSession,
  assistantMode,
  setAssistantMode,
  onConsentUpdate,
  menuItems,
  samples,
  inputSourceMode,
  onChangeInputSourceMode,
  autoExtractOrder,
  onChangeAutoExtractOrder,
  wearable,
  voice,
  orderDraft,
  translation,
  feedback,
  onServiceRequest,
  onRequestBill,
}: WaiterAssistantViewProps) {
  const [menuQuery, setMenuQuery] = useState('');
  const [manualAddItemId, setManualAddItemId] = useState('');

  const consentGranted = activeSession.consent_status === 'GRANTED';
  const latest = translation.transHistory[0];

  const frequentMenuItems = useMemo(() => {
    const byCode = new Map(menuItems.filter((m) => m.available).map((m) => [m.item_code, m]));
    const hits = FREQUENT_CODES.map((c) => byCode.get(c)).filter(Boolean) as MenuItem[];
    return hits.length > 0 ? hits : menuItems.filter((m) => m.available).slice(0, 6);
  }, [menuItems]);

  const filteredMenuSearch = useMemo(() => {
    const q = menuQuery.trim().toLowerCase();
    if (!q) return [];
    return menuItems
      .filter(
        (m) =>
          m.available &&
          (m.name.toLowerCase().includes(q) ||
            m.item_code.toLowerCase().includes(q) ||
            m.aliases.some((a) => a.toLowerCase().includes(q)))
      )
      .slice(0, 8);
  }, [menuItems, menuQuery]);

  return (
    <div className="space-y-4 pb-20">
      <ConsentBanner
        consentStatus={activeSession.consent_status}
        isRecording={voice.isRecording}
        onGrant={() => onConsentUpdate(true, 'waiter_prompt')}
        onRefuse={() => onConsentUpdate(false, 'manual_fallback')}
        onWithdraw={() => onConsentUpdate(false, 'consent_withdrawn')}
      />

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
            className={`min-h-[44px] py-2 px-2 rounded-lg text-xs font-medium inline-flex items-center justify-center gap-1 transition ${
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

      {(assistantMode === 'order' || assistantMode === 'translation') && (
        <div
          className="grid grid-cols-2 gap-1.5 p-1 rounded-xl bg-[var(--bg-secondary)]"
          role="group"
          aria-label={assistantMode === 'order' ? 'Order input source' : 'Translation input source'}
        >
          <button
            type="button"
            aria-pressed={inputSourceMode === 'browser_mic'}
            onClick={() => onChangeInputSourceMode('browser_mic')}
            className={`min-h-[40px] px-3 py-1.5 rounded-lg text-xs font-medium inline-flex items-center justify-center gap-1.5 transition ${
              inputSourceMode === 'browser_mic'
                ? 'bg-[var(--bg-surface)] text-[#0F766E] dark:text-[#14B8A6] shadow-xs'
                : 'text-[var(--text-muted)]'
            }`}
          >
            <Mic className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Browser Microphone</span>
          </button>
          <button
            type="button"
            aria-pressed={inputSourceMode === 'wearable'}
            onClick={() => onChangeInputSourceMode('wearable')}
            className={`min-h-[40px] px-3 py-1.5 rounded-lg text-xs font-medium inline-flex items-center justify-center gap-1.5 transition ${
              inputSourceMode === 'wearable'
                ? 'bg-[var(--bg-surface)] text-[#0F766E] dark:text-[#14B8A6] shadow-xs'
                : 'text-[var(--text-muted)]'
            }`}
          >
            <Radio className="w-3.5 h-3.5" aria-hidden="true" />
            <span>NEUAURA Wearable</span>
          </button>
        </div>
      )}

      {/* MODE A: ORDER CAPTURE & DRAFT REVIEW */}
      {assistantMode === 'order' && (
        <div className="space-y-4">
          <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <label htmlFor="order-lang" className="text-xs font-medium">Language</label>
                <select
                  id="order-lang"
                  value={orderDraft.inputLang}
                  onChange={(e) => orderDraft.setInputLang(e.target.value)}
                  className="min-h-[40px] text-xs px-2.5 py-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)]"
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
                  const sample = samples.find((s) => s.id === e.target.value);
                  if (sample) {
                    orderDraft.setTranscript(sample.transcript);
                    orderDraft.setTranscriptSource('sample');
                    orderDraft.setInputLang(sample.language);
                  }
                }}
                className="min-h-[40px] text-xs px-2.5 py-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] max-w-[230px]"
              >
                <option value="">Load Demo Sample Utterance…</option>
                {samples.map((s) => (
                  <option key={s.id} value={s.id}>{s.label}</option>
                ))}
              </select>
            </div>

            {inputSourceMode === 'browser_mic' ? (
              <>
                {/* Recording Button & Live Waveform */}
                <div className="flex items-center gap-3 p-3 rounded-xl bg-[var(--bg-secondary)]">
                  <button
                    type="button"
                    onClick={() => voice.onToggleRecording('order')}
                    disabled={voice.audioProcessing || (!voice.isRecording && !consentGranted)}
                    className={`w-14 h-14 rounded-full inline-flex items-center justify-center shrink-0 font-medium transition ${
                      voice.isRecording
                        ? 'bg-red-600 text-white animate-pulse'
                        : 'bg-[#0F766E] hover:bg-[#0d655e] text-white disabled:opacity-40'
                    }`}
                    aria-label={voice.isRecording ? 'Stop voice recording' : 'Start voice recording'}
                  >
                    {voice.isRecording ? <MicOff className="w-6 h-6" /> : <Mic className="w-6 h-6" />}
                  </button>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center justify-between text-xs mb-1">
                      <span className="font-medium">
                        {voice.audioProcessing
                          ? 'Transcribing audio…'
                          : voice.isRecording
                            ? `Recording live audio… (${voice.recordSeconds}s)`
                            : !consentGranted
                              ? 'Grant consent above to enable mic'
                              : 'Tap mic to capture authorized order'}
                      </span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--bg-surface)] text-[var(--text-muted)]">
                        {orderDraft.transcriptSource === 'sample'
                          ? 'SIMULATED SAMPLE'
                          : orderDraft.transcriptSource === 'mic'
                            ? 'LIVE MIC'
                            : orderDraft.transcriptSource === 'wearable'
                              ? 'NEUAURA WEARABLE'
                              : 'MANUAL INPUT'}
                      </span>
                    </div>
                    <div className="h-6 flex items-end gap-1" aria-hidden="true">
                      {voice.waveBars.map((b, i) => (
                        <span
                          key={i}
                          className="flex-1 rounded-full bg-[#14B8A6] transition-all"
                          style={{ height: `${Math.max(12, Math.round(b * 100))}%` }}
                        />
                      ))}
                    </div>
                  </div>
                </div>

                {voice.audioMetrics && (
                  <div className="text-[11px] text-[var(--text-muted)] flex flex-wrap gap-3">
                    <span>DSP: {voice.audioMetrics.noise_suppression_method}</span>
                    <span>RMS: {voice.audioMetrics.rms_db_before} dB → {voice.audioMetrics.rms_db_after} dB</span>
                    <span>VAD segments: {voice.audioMetrics.speech_segments?.length || 0}</span>
                    <span>Latency: {voice.audioMetrics.processing_latency_ms} ms</span>
                  </div>
                )}
              </>
            ) : (
              <div
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3.5 space-y-3"
                aria-label="NEUAURA Wearable transcript listener"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Radio className="w-4 h-4 text-[#0F766E] dark:text-[#14B8A6]" aria-hidden="true" />
                    <span className="text-xs font-semibold">Device ID: {wearable.deviceId}</span>
                  </div>
                  <label className="inline-flex items-center gap-2 text-xs font-medium cursor-pointer select-none min-h-[32px]">
                    <input
                      type="checkbox"
                      checked={autoExtractOrder}
                      onChange={(e) => onChangeAutoExtractOrder(e.target.checked)}
                      className="h-4 w-4 rounded accent-[#0F766E]"
                    />
                    <span>Auto Extract Order</span>
                  </label>
                </div>

                <div className="rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)] px-3 py-2 flex items-center gap-2 text-xs">
                  {consentGranted && !wearable.error && wearable.status === 'waiting' && (
                    <span className="w-2 h-2 rounded-full bg-[#14B8A6] animate-pulse shrink-0" aria-hidden="true" />
                  )}
                  <span className="font-medium">
                    {!consentGranted
                      ? 'Grant recording consent above to listen for NEUAURA Wearable transcripts.'
                      : wearable.status === 'waiting'
                        ? 'Waiting for wearable input'
                        : wearable.statusMessage}
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                  <div className="rounded-lg bg-[var(--bg-page)] border border-[var(--border-subtle)] px-3 py-2">
                    <div className="text-[11px] text-[var(--text-muted)]">Last transcript received time</div>
                    <div className="font-medium mt-0.5">
                      {wearable.lastReceivedAt ? formatISTTimeWithSeconds(wearable.lastReceivedAt) : '—'}
                    </div>
                  </div>
                  <div className="rounded-lg bg-[var(--bg-page)] border border-[var(--border-subtle)] px-3 py-2">
                    <div className="text-[11px] text-[var(--text-muted)]">Detected language</div>
                    <div className="font-medium mt-0.5">{wearable.lastLanguage || '—'}</div>
                  </div>
                </div>

                <div className="rounded-lg bg-[var(--bg-page)] border border-[var(--border-subtle)] px-3 py-2 text-xs space-y-1">
                  <div className="text-[11px] text-[var(--text-muted)]">Received transcript</div>
                  <div className="font-medium whitespace-pre-wrap break-words" dir="auto">
                    {wearable.lastTranscript || 'No transcript received yet.'}
                  </div>
                </div>

                <div className="text-[11px] text-[var(--text-muted)] flex flex-wrap items-center justify-between gap-2">
                  <span>
                    Processing status: <strong className="text-[var(--text-primary)]">{wearable.statusMessage}</strong>
                  </span>
                </div>

                {wearable.error && (
                  <div
                    role="alert"
                    className="rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-700 dark:text-red-300"
                  >
                    Backend error: {wearable.error}
                  </div>
                )}
              </div>
            )}

            <div>
              <div className="flex items-center justify-between gap-2 mb-1">
                <label htmlFor="order-transcript" className="block text-xs font-medium">
                  Conversation Transcript (Editable)
                </label>
                {inputSourceMode === 'wearable' && (
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--bg-secondary)] text-[var(--text-muted)]">
                    {orderDraft.transcriptSource === 'sample'
                      ? 'SIMULATED SAMPLE'
                      : orderDraft.transcriptSource === 'mic'
                        ? 'LIVE MIC'
                        : orderDraft.transcriptSource === 'wearable'
                          ? 'NEUAURA WEARABLE'
                          : 'MANUAL INPUT'}
                  </span>
                )}
              </div>
              {orderDraft.sessionTranscriptHistory && (
                <details className="mb-2 rounded-lg bg-[var(--bg-secondary)] px-3 py-2 text-xs">
                  <summary className="cursor-pointer font-medium">Previous session transcript</summary>
                  <p className="mb-0 mt-2 whitespace-pre-wrap" dir="auto">{orderDraft.sessionTranscriptHistory}</p>
                </details>
              )}
              <textarea
                id="order-transcript"
                rows={2}
                value={orderDraft.transcript}
                onChange={(e) => {
                  orderDraft.setTranscript(e.target.value);
                  orderDraft.setTranscriptSource('manual');
                }}
                placeholder='e.g. "Do chicken biryani, ek less spicy, ek bina onion ke, aur do fresh lime soda."'
                className="w-full px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
              />
            </div>

            <button
              type="button"
              disabled={orderDraft.extracting || voice.isRecording || voice.audioProcessing || !orderDraft.transcript.trim()}
              onClick={() => orderDraft.handleExtractOrder()}
              className="w-full min-h-[44px] py-2.5 px-4 rounded-xl bg-[#0F766E] hover:bg-[#0d655e] text-white text-sm font-semibold disabled:opacity-50"
            >
              {orderDraft.extracting ? 'Extracting Order…' : 'Extract Structured Order'}
            </button>
          </section>

          {/* Clarifications & Unavailable Alerts */}
          {(orderDraft.clarifications.length > 0 || orderDraft.unavailableItems.length > 0) && (
            <section className="rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 space-y-2">
              <div className="flex items-center gap-2 text-sm font-semibold text-amber-800 dark:text-amber-200">
                <AlertTriangle className="w-4 h-4" aria-hidden="true" /> Clarification Required Before Kitchen Submission
              </div>
              {orderDraft.clarifications.map((q, i) => (
                <p key={i} className="text-xs m-0">{q}</p>
              ))}
              {orderDraft.clarifications.length > 0 && (
                <label className="flex gap-2 items-center text-xs font-medium min-h-[36px]">
                  <input
                    type="checkbox"
                    checked={orderDraft.reviewed}
                    onChange={(e) => orderDraft.setReviewed(e.target.checked)}
                  />
                  I checked these details with the guest
                </label>
              )}
              {orderDraft.unavailableItems.map((u, i) => (
                <p key={i} className="text-xs text-red-700 dark:text-red-300 m-0">
                  Unavailable: {u.item_name} — {u.reason}
                </p>
              ))}
            </section>
          )}

          {/* Quick Menu Search & Frequently Ordered */}
          <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold m-0">Quick Menu Add</h2>
              <span className="text-[11px] text-[var(--text-muted)]">
                Table {activeTable?.table_number || '?'} · Running: {formatINR(activeSession.current_bill_paise)}
              </span>
            </div>

            <div className="relative">
              <Search className="w-4 h-4 text-[var(--text-muted)] absolute left-3 top-3" aria-hidden="true" />
              <input
                type="search"
                aria-label="Quick search menu items"
                value={menuQuery}
                onChange={(e) => setMenuQuery(e.target.value)}
                placeholder="Search dish name or code (e.g. dosa, CB001, lassi)…"
                className="w-full min-h-[42px] pl-9 pr-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] text-xs"
              />
            </div>

            {filteredMenuSearch.length > 0 && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                {filteredMenuSearch.map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => {
                      orderDraft.addMenuItemToDraft(m);
                      setMenuQuery('');
                    }}
                    className="min-h-[44px] px-3 py-2 rounded-xl border border-[#14B8A6]/40 bg-[#14B8A6]/10 text-left text-xs flex items-center justify-between gap-2"
                  >
                    <span className="font-semibold truncate">{m.name}</span>
                    <span className="font-mono shrink-0">+ {formatINR(m.price_paise)}</span>
                  </button>
                ))}
              </div>
            )}

            <div className="space-y-1.5">
              <div className="text-[11px] font-medium text-[var(--text-muted)]">Frequently Ordered</div>
              <div className="flex flex-wrap gap-1.5">
                {frequentMenuItems.map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => orderDraft.addMenuItemToDraft(m)}
                    className="min-h-[38px] px-3 py-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] hover:border-[#14B8A6] text-xs font-medium"
                  >
                    + {m.name} ({formatINR(m.price_paise)})
                  </button>
                ))}
              </div>
            </div>

            <div className="flex gap-2">
              <select
                aria-label="Add menu item manually"
                value={manualAddItemId}
                onChange={(e) => setManualAddItemId(e.target.value)}
                className="flex-1 min-h-[42px] text-xs px-2.5 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)]"
              >
                <option value="">Browse full menu…</option>
                {menuItems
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
                  const found = menuItems.find((m) => m.id === manualAddItemId);
                  if (found) orderDraft.addMenuItemToDraft(found);
                }}
                className="min-h-[42px] px-4 py-2 rounded-lg border border-[var(--border-subtle)] text-xs font-semibold hover:bg-[var(--bg-secondary)]"
              >
                + Add
              </button>
            </div>
          </section>

          {/* Editable Order Draft Review */}
          <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-base font-semibold m-0">Order Draft Review</h2>
                {orderDraft.translatedTranscript && (
                  <p className="text-xs text-[var(--text-muted)] m-0 mt-0.5">
                    Translated: “{orderDraft.translatedTranscript}”
                  </p>
                )}
                {orderDraft.pipelineInfo && (
                  <p className="text-[10px] text-[var(--text-muted)] m-0 mt-0.5">
                    Pipeline: {orderDraft.pipelineInfo.language_detected} · {orderDraft.pipelineInfo.extraction_provider}
                    {orderDraft.pipelineInfo.fallback_used ? ' (fallback)' : ''} · {orderDraft.pipelineInfo.latency_ms}ms
                  </p>
                )}
              </div>
              {orderDraft.draftIntent && (
                <span className="text-[11px] px-2 py-0.5 rounded bg-[var(--bg-secondary)] font-mono">
                  {orderDraft.draftIntent}
                </span>
              )}
            </div>

            {orderDraft.draftItems.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)] py-3 text-center">
                No items in draft yet. Capture speech or tap a dish above.
              </p>
            ) : (
              <div className="space-y-2.5">
                {orderDraft.draftItems.map((it, idx) => {
                  const menuDef = menuItems.find((m) => m.id === it.menu_item_id);
                  const hasMods = it.customizations.length > 0 || Boolean((it.notes || '').trim());
                  return (
                    <div
                      key={`${it.menu_item_id}-${idx}`}
                      className={`p-3 rounded-xl border space-y-2 ${
                        it.uncertain
                          ? 'border-amber-500 bg-amber-500/10'
                          : hasMods
                            ? 'border-[#14B8A6]/60 bg-[#14B8A6]/5'
                            : 'border-[var(--border-subtle)] bg-[var(--bg-page)]'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div>
                          <div className="font-semibold text-sm flex items-center gap-1.5">
                            <span>{it.item_name}</span>
                            {it.uncertain && (
                              <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500 text-white font-bold">
                                CHECK
                              </span>
                            )}
                            {hasMods && (
                              <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#0F766E]/15 text-[#0F766E] dark:text-[#14B8A6] font-semibold">
                                MODIFIED
                              </span>
                            )}
                          </div>
                          <div className="text-xs text-[var(--text-muted)]">
                            {formatINR(it.unit_price_paise)} each · Line: {formatINR(it.unit_price_paise * it.quantity)}
                          </div>
                        </div>
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            aria-label={`Decrease ${it.item_name}`}
                            onClick={() =>
                              orderDraft.mutateDraft((prev) =>
                                prev.map((p, i) =>
                                  i === idx && p.quantity > 1
                                    ? { ...p, quantity: p.quantity - 1, line_total_paise: p.unit_price_paise * (p.quantity - 1) }
                                    : p
                                )
                              )
                            }
                            className="w-10 h-10 rounded-lg border border-[var(--border-subtle)] inline-flex items-center justify-center"
                          >
                            <Minus className="w-4 h-4" />
                          </button>
                          <span className="w-7 text-center text-sm font-bold">{it.quantity}</span>
                          <button
                            type="button"
                            aria-label={`Increase ${it.item_name}`}
                            onClick={() =>
                              orderDraft.mutateDraft((prev) =>
                                prev.map((p, i) =>
                                  i === idx
                                    ? { ...p, quantity: p.quantity + 1, line_total_paise: p.unit_price_paise * (p.quantity + 1) }
                                    : p
                                )
                              )
                            }
                            className="w-10 h-10 rounded-lg border border-[var(--border-subtle)] inline-flex items-center justify-center"
                          >
                            <Plus className="w-4 h-4" />
                          </button>
                          <button
                            type="button"
                            aria-label={`Remove ${it.item_name}`}
                            onClick={() => orderDraft.mutateDraft((prev) => prev.filter((_, i) => i !== idx))}
                            className="w-10 h-10 rounded-lg border border-red-500/30 text-red-600 inline-flex items-center justify-center"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </div>

                      {menuDef && menuDef.allowed_customizations.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {menuDef.allowed_customizations.map((cust) => {
                            const active = it.customizations.includes(cust);
                            return (
                              <button
                                key={cust}
                                type="button"
                                onClick={() =>
                                  orderDraft.mutateDraft((prev) =>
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
                                className={`min-h-[32px] px-2.5 py-1 rounded-full text-[11px] border transition ${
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
                          onChange={(e) => {
                            const note = e.currentTarget.value;
                            orderDraft.mutateDraft((prev) =>
                              prev.map((item, i) => (i === idx ? { ...item, notes: note } : item))
                            );
                          }}
                          placeholder="Less onions, extra lemon…"
                          className="mt-1 w-full min-h-[38px] px-3 py-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]"
                        />
                      </label>
                    </div>
                  );
                })}

                <input
                  type="text"
                  value={orderDraft.specialInstructions}
                  onChange={(e) => orderDraft.setSpecialInstructions(e.target.value)}
                  placeholder="Optional kitchen instructions (e.g., serve starters first)"
                  className="w-full min-h-[40px] px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-xs"
                />

                <div className="flex items-center justify-between pt-2 border-t border-[var(--border-subtle)]">
                  <div className="text-sm">
                    Draft Subtotal: <strong className="text-base">{formatINR(orderDraft.draftTotalPaise)}</strong>
                  </div>
                  <div className="flex gap-2">
                    {orderDraft.draftUndoStack.length > 0 && (
                      <button
                        type="button"
                        onClick={() => {
                          const prev = orderDraft.draftUndoStack[orderDraft.draftUndoStack.length - 1];
                          orderDraft.setDraftUndoStack((s) => s.slice(0, -1));
                          orderDraft.setDraftItems(prev);
                        }}
                        className="min-h-[38px] px-3 py-1.5 rounded-xl border border-[var(--border-subtle)] text-xs"
                      >
                        Undo
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        const summary = orderDraft.draftItems
                          .map((i) => `${i.quantity} ${i.item_name} ${i.customizations.join(' ')} ${i.notes || ''}`)
                          .join(', ');
                        speakWithBrowserTTS(`Confirming your order: ${summary}`, 'en');
                      }}
                      className="min-h-[38px] px-3 py-1.5 rounded-xl border border-[var(--border-subtle)] text-xs inline-flex items-center gap-1"
                    >
                      <Volume2 className="w-3.5 h-3.5" aria-hidden="true" /> Read Back
                    </button>
                    <button
                      type="button"
                      onClick={orderDraft.clearDraft}
                      className="min-h-[38px] px-3 py-1.5 rounded-xl border border-red-500/30 text-red-600 text-xs font-medium"
                    >
                      Cancel Draft
                    </button>
                  </div>
                </div>
              </div>
            )}
          </section>

          {/* Sticky Confirm Order Bar */}
          {orderDraft.draftItems.length > 0 && (
            <div className="sticky bottom-16 z-20 rounded-2xl border border-[#14B8A6]/40 bg-[var(--bg-surface)]/95 backdrop-blur p-3 shadow-lg flex items-center justify-between gap-3">
              <div>
                <div className="text-xs text-[var(--text-muted)]">
                  Table {activeTable?.table_number || '?'} · {orderDraft.draftItems.reduce((a, b) => a + b.quantity, 0)} item(s)
                </div>
                <div className="text-base font-bold text-[#0F766E] dark:text-[#14B8A6]">
                  {formatINR(orderDraft.draftTotalPaise)}
                </div>
              </div>
              <button
                type="button"
                disabled={
                  orderDraft.confirming ||
                  orderDraft.extracting ||
                  voice.isRecording ||
                  voice.audioProcessing ||
                  (orderDraft.clarifications.length > 0 && !orderDraft.reviewed)
                }
                onClick={orderDraft.handleConfirmOrder}
                className="min-h-[46px] px-5 py-2.5 rounded-xl bg-[#0F766E] hover:bg-[#0d655e] text-white text-sm font-semibold inline-flex items-center justify-center gap-2 disabled:opacity-50"
              >
                <Check className="w-4 h-4" aria-hidden="true" />
                {orderDraft.confirming ? 'Sending to Kitchen…' : 'Confirm & Send to Kitchen'}
              </button>
            </div>
          )}
        </div>
      )}

      {/* MODE B: TWO-WAY VOICE TRANSLATION */}
      {assistantMode === 'translation' && (
        <div className="space-y-4">
          {inputSourceMode === 'wearable' && (
            <section aria-label="Wearable translation" className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-semibold">
                  <Radio className="h-4 w-4 text-teal-600" aria-hidden="true" />
                  {wearable.deviceId}
                </span>
                <label className="flex items-center gap-2">
                  Speaker
                  <select
                    aria-label="Wearable speaker"
                    value={translation.wearableSpeaker}
                    onChange={(e) => translation.setWearableSpeaker(e.target.value as 'auto' | 'customer' | 'waiter')}
                    className="min-h-10 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] px-2"
                  >
                    <option value="auto">Auto by language</option>
                    <option value="customer">Customer → Waiter</option>
                    <option value="waiter">Waiter → Customer</option>
                  </select>
                </label>
              </div>
              <div role="status" className="text-[var(--text-muted)]">
                {!consentGranted ? 'Grant recording consent to receive wearable speech.'
                  : wearable.error ? wearable.error
                  : !wearable.baselineReady ? 'Connecting to wearable…'
                  : wearable.status === 'waiting' ? 'Ready for wearable speech'
                  : wearable.statusMessage}
              </div>
              {consentGranted && translation.custLang === translation.waiterLang && (
                <p className="text-amber-700 dark:text-amber-300">Choose different customer and waiter languages to translate.</p>
              )}
              {consentGranted && wearable.lastTranscript && (
                <div aria-label="Latest wearable translation" aria-live="polite"
                  className="rounded-xl bg-teal-500/10 p-3 space-y-1 break-words">
                  <div dir="auto" className="text-sm text-[var(--text-muted)]">{wearable.lastTranscript}</div>
                  {wearable.status === 'translated' && latest?.wearable && (
                    <>
                      <div className="font-semibold uppercase text-teal-700 dark:text-teal-300">
                        {latest.speaker} · {latest.source_language} → {latest.target_language}
                      </div>
                      <div dir="auto" className="font-semibold text-base">{latest.translated_text}</div>
                    </>
                  )}
                </div>
              )}
            </section>
          )}
          {(voice.audioProcessing ||
            (voice.isRecording &&
              (voice.recordingTargetRef.current === 'translation-customer' ||
                voice.recordingTargetRef.current === 'translation-waiter'))) && (
            <p className="m-0 rounded-lg bg-[var(--bg-secondary)] px-3 py-2 text-xs" role="status">
              {voice.audioProcessing
                ? 'Transcribing and translating audio…'
                : `Recording ${voice.recordingTargetRef.current === 'translation-customer' ? 'customer' : 'waiter'} speech (${voice.recordSeconds}s)`}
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
                  checked={translation.autoPlayTts}
                  onChange={(e) => translation.setAutoPlayTts(e.target.checked)}
                />
                Auto-play audio
              </label>
              {translation.isPlayingTts && (
                <button
                  type="button"
                  onClick={translation.stopPlayback}
                  className="px-2 py-1 rounded bg-red-600 text-white text-[11px]"
                >
                  Stop Playback
                </button>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold m-0">Customer Panel</h2>
                <select
                  aria-label="Customer language"
                  value={translation.custLang}
                  onChange={(e) => translation.setCustLang(e.target.value)}
                  className="text-xs px-2 py-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)]"
                >
                  <option value="hi">Hindi (हिन्दी)</option>
                  <option value="te">Telugu (తెలుగు)</option>
                  <option value="en">English</option>
                </select>
              </div>
              <textarea
                rows={2}
                value={translation.custInput}
                onChange={(e) => translation.setCustInput(e.target.value)}
                placeholder="Customer speech or phrase…"
                className="w-full px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
              />
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => voice.onToggleRecording('translation-customer')}
                  disabled={
                    inputSourceMode === 'wearable' ||
                    voice.audioProcessing ||
                    (!voice.isRecording && !consentGranted) ||
                    (voice.isRecording && voice.recordingTargetRef.current !== 'translation-customer')
                  }
                  className="min-h-[42px] py-2 rounded-xl border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center justify-center gap-1.5 disabled:opacity-50"
                >
                  {voice.isRecording && voice.recordingTargetRef.current === 'translation-customer' ? (
                    <MicOff className="w-3.5 h-3.5" aria-hidden="true" />
                  ) : (
                    <Mic className="w-3.5 h-3.5" aria-hidden="true" />
                  )}
                  {voice.isRecording && voice.recordingTargetRef.current === 'translation-customer' ? 'Stop recording' : 'Record customer'}
                </button>
                <button
                  type="button"
                  onClick={() => translation.onTranslateTurn('customer')}
                  className="min-h-[42px] py-2 rounded-xl bg-[#0F766E] text-white text-xs font-medium inline-flex items-center justify-center gap-1.5"
                >
                  <Send className="w-3.5 h-3.5" aria-hidden="true" /> Translate to Waiter
                </button>
              </div>
            </section>

            <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold m-0">Waiter Panel</h2>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    aria-label="Swap languages"
                    onClick={() => {
                      const c = translation.custLang;
                      translation.setCustLang(translation.waiterLang);
                      translation.setWaiterLang(c);
                    }}
                    className="px-2 py-1 rounded border border-[var(--border-subtle)] text-[11px]"
                  >
                    Swap
                  </button>
                  <select
                    aria-label="Waiter language"
                    value={translation.waiterLang}
                    onChange={(e) => translation.setWaiterLang(e.target.value)}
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
                value={translation.waiterInput}
                onChange={(e) => translation.setWaiterInput(e.target.value)}
                placeholder="Waiter response (e.g. Your order will be ready in 10 minutes.)"
                className="w-full px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
              />
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => voice.onToggleRecording('translation-waiter')}
                  disabled={
                    inputSourceMode === 'wearable' ||
                    voice.audioProcessing ||
                    (!voice.isRecording && !consentGranted) ||
                    (voice.isRecording && voice.recordingTargetRef.current !== 'translation-waiter')
                  }
                  className="min-h-[42px] py-2 rounded-xl border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center justify-center gap-1.5 disabled:opacity-50"
                >
                  {voice.isRecording && voice.recordingTargetRef.current === 'translation-waiter' ? (
                    <MicOff className="w-3.5 h-3.5" aria-hidden="true" />
                  ) : (
                    <Mic className="w-3.5 h-3.5" aria-hidden="true" />
                  )}
                  {voice.isRecording && voice.recordingTargetRef.current === 'translation-waiter' ? 'Stop recording' : 'Record waiter'}
                </button>
                <button
                  type="button"
                  onClick={() => translation.onTranslateTurn('waiter')}
                  className="min-h-[42px] py-2 rounded-xl bg-[#16191D] text-white text-xs font-medium inline-flex items-center justify-center gap-1.5"
                >
                  <Send className="w-3.5 h-3.5" aria-hidden="true" /> Translate to Customer
                </button>
              </div>
            </section>
          </div>

          <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2">
            <h3 className="text-sm font-semibold m-0">Translation History</h3>
            {translation.transHistory.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">No translated turns yet.</p>
            ) : (
              translation.transHistory.map((item) => (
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
              onClick={feedback.onOpenQrModal}
              className="min-h-[38px] inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--border-subtle)] text-xs font-medium"
            >
              <QrCode className="w-3.5 h-3.5" aria-hidden="true" /> Customer QR Link
            </button>
          </div>
          <div className="rounded-xl bg-[var(--bg-secondary)] p-3 space-y-2">
            <label className="block text-xs font-semibold">
              Question for the guest
              <select
                aria-label="Feedback category"
                value={feedback.fbCategory}
                disabled={voice.isRecording || voice.audioProcessing}
                onChange={(e) => feedback.setFbCategory(e.target.value)}
                className="mt-1 w-full text-sm rounded-lg p-2 bg-[var(--bg-page)]"
              >
                <option value="auto">Auto-detect topics from conversation</option>
                {Object.keys(feedbackPrompts).map((key) => (
                  <option key={key} value={key}>{key.replaceAll('_', ' ')}</option>
                ))}
              </select>
            </label>
            {feedback.fbCategory === 'auto' ? (
              <ol className="my-1 pl-5 text-sm space-y-1">
                <li>How was the food?</li>
                <li>How was the speed of service?</li>
                <li>How was your overall experience?</li>
              </ol>
            ) : (
              <p className="text-sm m-0">{feedbackPrompts[feedback.fbCategory]}</p>
            )}
            <p className="text-xs m-0">Select a topic before recording a short answer. Each new answer is appended below.</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="feedback-language" className="text-xs font-medium">Customer language</label>
            <select
              id="feedback-language"
              value={orderDraft.inputLang}
              onChange={(e) => orderDraft.setInputLang(e.target.value)}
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
              onClick={() => voice.onToggleRecording('feedback')}
              disabled={
                voice.audioProcessing ||
                (!voice.isRecording && !consentGranted) ||
                (voice.isRecording && voice.recordingTargetRef.current !== 'feedback')
              }
              className="ml-auto min-h-[42px] inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-[#0F766E] text-white text-xs font-medium disabled:opacity-50"
            >
              {voice.isRecording && voice.recordingTargetRef.current === 'feedback' ? (
                <MicOff className="w-4 h-4" aria-hidden="true" />
              ) : (
                <Mic className="w-4 h-4" aria-hidden="true" />
              )}
              {voice.isRecording && voice.recordingTargetRef.current === 'feedback' ? 'Stop recording' : 'Record feedback'}
            </button>
          </div>
          {(voice.isRecording && voice.recordingTargetRef.current === 'feedback' || voice.audioProcessing) && (
            <div className="rounded-lg bg-[var(--bg-secondary)] px-3 py-2 text-xs" role="status">
              {voice.isRecording ? `Recording customer feedback (${voice.recordSeconds}s)` : 'Transcribing feedback audio…'}
            </div>
          )}
          <div className="flex gap-2 items-center">
            <span className="text-xs font-medium">Guest Rating · optional</span>
            {[1, 2, 3, 4, 5].map((star) => (
              <button
                key={star}
                type="button"
                onClick={() => feedback.setFbRating(feedback.fbRating === star ? null : star)}
                className={`w-10 h-10 rounded-lg text-xs font-bold border ${
                  feedback.fbRating !== null && feedback.fbRating >= star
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
            value={feedback.fbText}
            onChange={(e) => {
              feedback.setFbText(e.target.value);
              feedback.setFeedbackCaptureMethod('MANUAL');
            }}
            placeholder='e.g. "Biryani taste chala bagundi, kani service konchem late ayyindi."'
            className="w-full px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
          />
          {feedback.fbPreview && (
            <div className="p-3 rounded-xl bg-[var(--bg-secondary)] space-y-2 text-xs" aria-live="polite">
              <strong>
                Overall · {feedback.fbPreview.score ? `${feedback.fbPreview.score}/5 · ` : ''}
                {sourceLabel(feedback.fbPreview.source)}
              </strong>
              {feedback.fbPreview.ratings.map((row: any) => (
                <div key={row.category}>
                  {row.category.replaceAll('_', ' ')} · {row.score}/5 · {sourceLabel(row.source)}
                  {row.evidence && <p className="m-0 text-[var(--text-muted)]">{row.evidence}</p>}
                </div>
              ))}
            </div>
          )}
          {feedback.scoreUnavailable && <p className="text-xs">Score preview unavailable. You can still save the comment.</p>}
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => feedback.onSubmitFeedback(true)}
              disabled={voice.isRecording || voice.audioProcessing || feedback.feedbackSubmitting}
              className="min-h-[44px] px-4 py-2.5 rounded-xl border border-[var(--border-subtle)] text-xs font-medium"
            >
              Skip Feedback
            </button>
            <button
              type="button"
              onClick={() => feedback.onSubmitFeedback(false)}
              disabled={voice.isRecording || voice.audioProcessing || feedback.feedbackSubmitting || !feedback.fbText.trim()}
              className="min-h-[44px] flex-1 py-2.5 px-4 rounded-xl bg-[#0F766E] text-white text-sm font-medium disabled:opacity-50"
            >
              {feedback.feedbackSubmitting ? 'Saving Feedback…' : 'Submit & Analyze Sentiment'}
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
          <div className="grid grid-cols-2 gap-2.5">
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
                onClick={() => onServiceRequest(req.type, req.label)}
                className="min-h-[46px] p-3 rounded-xl border border-[var(--border-subtle)] hover:border-[#14B8A6] text-xs font-medium text-left bg-[var(--bg-page)]"
              >
                {req.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={onRequestBill}
            className="w-full min-h-[46px] py-3 rounded-xl bg-[#16191D] text-white text-sm font-medium inline-flex items-center justify-center gap-2"
          >
            <Receipt className="w-4 h-4" aria-hidden="true" /> Request Table Bill
          </button>
        </section>
      )}
    </div>
  );
}
