import { useEffect, useMemo, useRef, useState } from 'react';
import type { QueryClient } from '@tanstack/react-query';
import { apiFetch } from '../services/api';
import type { MenuItem } from '../types';

export type TranscriptSource = 'manual' | 'mic' | 'sample' | 'wearable';

export interface DraftItem {
  menu_item_id: string;
  item_code: string;
  item_name: string;
  quantity: number;
  unit_price_paise: number;
  line_total_paise: number;
  customizations: string[];
  notes?: string;
  confidence?: number;
  uncertain?: boolean;
}

interface SessionDraftSnapshot {
  draftId: string | null;
  draftIntent: string | null;
  translatedTranscript: string;
  draftItems: DraftItem[];
  draftUndoStack: DraftItem[][];
  clarifications: string[];
  unavailableItems: any[];
  specialInstructions: string;
  confirmKey: string;
  transcript: string;
  sessionTranscriptHistory: string;
}

export function createSubmissionKey(sessionId: string): string {
  const uid = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  return `ord-${sessionId.slice(0, 8)}-${uid}`;
}

export function useOrderDraft(
  activeSessionId: string | null,
  sessionDraftsData: any[] | undefined,
  qc: QueryClient,
  callbacks: {
    onBanner: (b: { type: 'success' | 'error' | 'info'; text: string }) => void;
    onRequestBill: () => Promise<void>;
    onSwitchToFeedback: (text: string, fromMic: boolean) => void;
    onOrderConfirmed: () => void;
  }
) {
  const [sessionDraftMap, setSessionDraftMap] = useState<Record<string, SessionDraftSnapshot>>({});
  const [transcript, setTranscript] = useState('');
  const [sessionTranscriptHistory, setSessionTranscriptHistory] = useState('');
  const [transcriptSource, setTranscriptSource] = useState<TranscriptSource>('manual');
  const [inputLang, setInputLang] = useState('auto');
  const [draftId, setDraftId] = useState<string | null>(null);
  const [draftIntent, setDraftIntent] = useState<string | null>(null);
  const [translatedTranscript, setTranslatedTranscript] = useState('');
  const [draftItems, setDraftItems] = useState<DraftItem[]>([]);
  const [draftUndoStack, setDraftUndoStack] = useState<DraftItem[][]>([]);
  const [clarifications, setClarifications] = useState<string[]>([]);
  const [unavailableItems, setUnavailableItems] = useState<any[]>([]);
  const [specialInstructions, setSpecialInstructions] = useState('');
  const [reviewed, setReviewed] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [confirmKey, setConfirmKey] = useState('');
  const [pipelineInfo, setPipelineInfo] = useState<any>(null);

  const captureKey = useRef('');
  const extractionLock = useRef(false);
  const confirmLockRef = useRef(false);
  const lastHydrated = useRef<string | null>(null);
  const activeUiSessionRef = useRef<string | null>(null);
  const activeSessionIdRef = useRef<string | null>(activeSessionId);
  activeSessionIdRef.current = activeSessionId;

  useEffect(() => {
    const prevSessionId = activeUiSessionRef.current;
    if (prevSessionId === activeSessionId) return;

    if (prevSessionId) {
      setSessionDraftMap((prev) => ({
        ...prev,
        [prevSessionId]: {
          draftId,
          draftIntent,
          translatedTranscript,
          draftItems,
          draftUndoStack,
          clarifications,
          unavailableItems,
          specialInstructions,
          confirmKey,
          transcript,
          sessionTranscriptHistory,
        },
      }));
    }

    activeUiSessionRef.current = activeSessionId;
    lastHydrated.current = null;
    setReviewed(false);
    captureKey.current = '';
    setTranscriptSource('manual');
    setInputLang('auto');
    setPipelineInfo(null);

    const saved = activeSessionId ? sessionDraftMap[activeSessionId] : undefined;
    if (saved) {
      setDraftId(saved.draftId);
      setDraftIntent(saved.draftIntent);
      setTranslatedTranscript(saved.translatedTranscript);
      setDraftItems(saved.draftItems);
      setDraftUndoStack(saved.draftUndoStack);
      setClarifications(saved.clarifications);
      setUnavailableItems(saved.unavailableItems);
      setSpecialInstructions(saved.specialInstructions);
      setConfirmKey(saved.confirmKey);
      setTranscript(saved.transcript);
      setSessionTranscriptHistory(saved.sessionTranscriptHistory);
    } else {
      setTranscript('');
      setSessionTranscriptHistory('');
      setDraftId(null);
      setDraftIntent(null);
      setTranslatedTranscript('');
      setDraftItems([]);
      setDraftUndoStack([]);
      setConfirmKey('');
      setClarifications([]);
      setUnavailableItems([]);
      setSpecialInstructions('');
    }
  }, [activeSessionId]);

  useEffect(() => {
    if (!activeSessionId || !sessionDraftsData) return;
    const latestDraft = sessionDraftsData.find((d) => d.status === 'DRAFT');
    if (!latestDraft || lastHydrated.current === latestDraft.id || draftItems.length || transcript.trim()) return;
    lastHydrated.current = latestDraft.id;
    setDraftId(latestDraft.id);
    setDraftIntent(latestDraft.intent);
    setTranscript('');
    setSessionTranscriptHistory(latestDraft.original_transcript || '');
    setTranscriptSource('manual');
    setTranslatedTranscript(latestDraft.translated_transcript || '');
    setDraftItems(latestDraft.items || []);
    setConfirmKey(createSubmissionKey(activeSessionId));
    setClarifications(latestDraft.clarification_questions || []);
    setUnavailableItems(latestDraft.unavailable_items || []);
  }, [activeSessionId, sessionDraftsData]);

  const draftTotalPaise = useMemo(
    () => draftItems.reduce((acc, i) => acc + i.unit_price_paise * i.quantity, 0),
    [draftItems]
  );

  function mutateDraft(updater: (items: DraftItem[]) => DraftItem[]) {
    setReviewed(false);
    setDraftUndoStack((prev) => [...prev, draftItems]);
    setDraftItems((prev) => updater(prev));
    if (!confirmKey && activeSessionId) {
      setConfirmKey(createSubmissionKey(activeSessionId));
    }
  }

  function addMenuItemToDraft(item: MenuItem) {
    if (!item.available) return;
    mutateDraft((prev) => {
      const idx = prev.findIndex(
        (p) => p.menu_item_id === item.id && p.customizations.length === 0 && !(p.notes || '').trim()
      );
      if (idx >= 0) {
        return prev.map((p, i) =>
          i === idx
            ? { ...p, quantity: p.quantity + 1, line_total_paise: p.unit_price_paise * (p.quantity + 1) }
            : p
        );
      }
      return [
        ...prev,
        {
          menu_item_id: item.id,
          item_code: item.item_code,
          item_name: item.name,
          quantity: 1,
          unit_price_paise: item.price_paise,
          line_total_paise: item.price_paise,
          customizations: [],
        },
      ];
    });
  }

  function clearDraft() {
    setDraftItems([]);
    setDraftId(null);
    setDraftIntent(null);
    setDraftUndoStack([]);
    setConfirmKey('');
    setClarifications([]);
    setUnavailableItems([]);
    setSpecialInstructions('');
    setPipelineInfo(null);
    if (activeSessionId) {
      setSessionDraftMap((prev) => {
        const next = { ...prev };
        delete next[activeSessionId];
        return next;
      });
    }
  }

  async function handleExtractOrder(
    customText?: string,
    overrides?: { language?: string; source?: TranscriptSource }
  ): Promise<boolean> {
    const textToUse = (customText ?? transcript).trim();
    const effectiveLanguage = overrides?.language ?? inputLang;
    const effectiveSource = overrides?.source ?? transcriptSource;
    if (!activeSessionId) {
      callbacks.onBanner({ type: 'error', text: 'Select a table with an active session first.' });
      return false;
    }
    if (!textToUse) {
      callbacks.onBanner({ type: 'error', text: 'Enter or capture customer conversation first.' });
      return false;
    }
    if (extractionLock.current) return false;
    extractionLock.current = true;
    if (!captureKey.current) {
      captureKey.current = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random()}`;
    }
    const sessionId = activeSessionId;
    setExtracting(true);
    try {
      const res = await apiFetch('/api/orders/extract', {
        method: 'POST',
        body: JSON.stringify({
          session_id: sessionId,
          transcript: textToUse,
          language: effectiveLanguage,
          source: effectiveSource,
          existing_draft_id: draftId,
          capture_id: captureKey.current,
          edited_items: draftItems.map(({ menu_item_id, quantity, customizations, notes }) => ({
            menu_item_id,
            quantity,
            customizations,
            notes: notes || '',
          })),
        }),
      });
      if (activeSessionIdRef.current !== sessionId) return false;
      if (!res.replayed) {
        setSessionTranscriptHistory((previous) => [previous, textToUse].filter(Boolean).join('\n'));
      }
      setReviewed(false);
      lastHydrated.current = res.draft_id;
      setDraftId(res.draft_id);
      setTranscript('');
      captureKey.current = '';
      setDraftIntent(res.intent);
      setTranslatedTranscript(res.translated_transcript || '');
      setClarifications(res.clarification_questions || []);
      setUnavailableItems(res.unavailable_items || []);
      setPipelineInfo(res.pipeline_stages || null);
      setDraftUndoStack([]);
      setDraftItems(res.items || []);
      setConfirmKey(createSubmissionKey(sessionId));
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
          callbacks.onBanner({ type: 'info', text: 'Service request logged (not added to food order).' });
        }
      }
      if (res.intent === 'REQUEST_BILL') {
        await callbacks.onRequestBill();
      } else if (res.intent === 'PROVIDE_FEEDBACK') {
        callbacks.onSwitchToFeedback(
          textToUse,
          effectiveSource === 'mic' || effectiveSource === 'wearable'
        );
      }
      return true;
    } catch (err: any) {
      callbacks.onBanner({ type: 'error', text: err.message });
      return false;
    } finally {
      extractionLock.current = false;
      setExtracting(false);
    }
  }

  async function handleConfirmOrder() {
    if (!activeSessionId || draftItems.length === 0 || confirmLockRef.current) return;
    confirmLockRef.current = true;
    const sessionId = activeSessionId;
    setConfirming(true);
    try {
      const key = confirmKey || createSubmissionKey(sessionId);
      if (!confirmKey) setConfirmKey(key);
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
          original_transcript: sessionTranscriptHistory || transcript,
        }),
      });
      await qc.invalidateQueries({ queryKey: ['orders'] });
      await qc.invalidateQueries({ queryKey: ['tables'] });
      await qc.invalidateQueries({ queryKey: ['devices'] });
      await qc.invalidateQueries({ queryKey: ['order-drafts', sessionId] });
      setSessionDraftMap((prev) => {
        const next = { ...prev };
        delete next[sessionId];
        return next;
      });
      if (activeSessionIdRef.current !== sessionId) {
        callbacks.onBanner({
          type: 'info',
          text: `Order ${res.order.order_number} was submitted for the previous table session.`,
        });
        return;
      }
      clearDraft();
      setTranslatedTranscript('');
      setTranscript('');
      callbacks.onBanner({
        type: 'success',
        text: res.duplicate_prevented
          ? `Order ${res.order.order_number} already submitted (duplicate prevented).`
          : `Confirmed ${res.order.order_number} (${res.order.round_number ? `Round ${res.order.round_number} · ` : ''}${res.order.items.length} line(s)) and sent to Kitchen!`,
      });
      callbacks.onOrderConfirmed();
    } catch (err: any) {
      if (String(err.message || '').toLowerCase().includes('idempotency key')) {
        setConfirmKey(createSubmissionKey(sessionId));
      }
      callbacks.onBanner({ type: 'error', text: err.message });
    } finally {
      confirmLockRef.current = false;
      setConfirming(false);
    }
  }

  return {
    transcript,
    setTranscript: (val: string) => {
      captureKey.current = '';
      setTranscript(val);
    },
    resetCaptureKey: () => {
      captureKey.current = '';
    },
    sessionTranscriptHistory,
    transcriptSource,
    setTranscriptSource,
    inputLang,
    setInputLang,
    draftId,
    draftIntent,
    translatedTranscript,
    draftItems,
    setDraftItems,
    draftUndoStack,
    setDraftUndoStack,
    clarifications,
    unavailableItems,
    specialInstructions,
    setSpecialInstructions,
    reviewed,
    setReviewed,
    extracting,
    confirming,
    pipelineInfo,
    draftTotalPaise,
    mutateDraft,
    addMenuItemToDraft,
    clearDraft,
    handleExtractOrder,
    handleConfirmOrder,
  };
}
