import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { WaiterApp } from './WaiterApp';
import { useAuthStore } from '../stores/authStore';
import {
  isIgnorableWearableTranscript,
  normalizeWearableLanguage,
} from '../hooks/useWearableTranscript';

class MockWebSocket {
  static OPEN = 1;
  readyState = 1;
  onopen: (() => void) | null = null;
  onmessage: ((evt: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(_url: string) {
    queueMicrotask(() => this.onopen?.());
  }
  send() {}
  close() {}
}

function makeTables(consentA = 'GRANTED', consentB = 'GRANTED') {
  return [
    {
      id: 'table-1',
      outlet_id: 'outlet-1',
      table_number: '01',
      section_name: 'Main Hall',
      capacity: 4,
      status: 'OCCUPIED',
      assigned_waiter_id: 'waiter-1',
      assigned_waiter_name: 'Demo Waiter',
      active_session: {
        id: 'session-1',
        customer_count: 2,
        consent_status: consentA,
        started_at: '2026-12-16T15:00:00Z',
        feedback_token: 'fb-1',
        active_order_count: 0,
        current_bill_paise: 0,
      },
    },
    {
      id: 'table-2',
      outlet_id: 'outlet-1',
      table_number: '02',
      section_name: 'Main Hall',
      capacity: 4,
      status: 'OCCUPIED',
      assigned_waiter_id: 'waiter-1',
      assigned_waiter_name: 'Demo Waiter',
      active_session: {
        id: 'session-2',
        customer_count: 3,
        consent_status: consentB,
        started_at: '2026-12-16T15:05:00Z',
        feedback_token: 'fb-2',
        active_order_count: 0,
        current_bill_paise: 0,
      },
    },
  ];
}

const MENU_ITEMS = [
  {
    id: 'menu-cb001',
    item_code: 'CB001',
    name: 'Chicken Biryani',
    category_id: 'cat-1',
    category: 'Biryani',
    description: 'Hyderabadi Chicken Biryani',
    price_paise: 32000,
    prep_time_minutes: 15,
    is_veg: false,
    available: true,
    is_active: true,
    ingredients: [],
    allergens: [],
    multilingual_names: {},
    aliases: ['chicken biryani'],
    variants: [],
    allowed_customizations: ['Less spicy', 'Extra spicy'],
  },
  {
    id: 'menu-sb003',
    item_code: 'SB003',
    name: 'Masala Dosa',
    category_id: 'cat-2',
    category: 'South Indian',
    description: 'Crispy dosa with potato masala',
    price_paise: 12000,
    prep_time_minutes: 10,
    is_veg: true,
    available: true,
    is_active: true,
    ingredients: [],
    allergens: [],
    multilingual_names: {},
    aliases: ['masala dosa'],
    variants: [],
    allowed_customizations: ['No onions', 'Less spicy'],
  },
];

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

async function renderWaiterApp() {
  const qc = new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: 0 },
    },
  });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <WaiterApp />
      </MemoryRouter>
    </QueryClientProvider>
  );
  // Flush React Query's initial notifications before working with the table UI.
  if (vi.isFakeTimers()) {
    await act(async () => { await vi.advanceTimersByTimeAsync(10); });
  }
}

describe('Waiter NEUAURA Wearable Integration', () => {
  beforeEach(() => {
    vi.stubGlobal('WebSocket', MockWebSocket as any);
    useAuthStore.getState().setSession(
      'waiter-jwt-token',
      {
        id: 'waiter-1',
        username: 'waiter',
        email: 'waiter@neuaura.local',
        full_name: 'Demo Waiter',
        role: 'waiter',
        restaurant_id: 'rest-1',
        outlet_id: 'outlet-1',
        preferred_language: 'te',
        phone: '+91-98490-12345',
        is_active: true,
        is_demo_user: true,
      },
      'demo'
    );
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    useAuthStore.getState().logout();
  });

  function mockTranslationFeed(consent = 'GRANTED') {
    let latest = { id: 'baseline', transcript: 'Already received', language: 'en-IN' };
    const turns: any[] = [];
    const speech: any[] = [];
    let polls = 0;
    const extract = vi.fn();
    const translate = vi.fn(async (body: any, _signal?: AbortSignal | null) => jsonResponse({
      original_text: body.text, translated_text: 'Translated ' + body.text,
      source_language: body.source_language, target_language: body.target_language,
    }));
    vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input);
      if (path === '/api/hardware/waiter/transcript') {
        polls++;
        return jsonResponse({ success: true, data: { ...latest, device_id: 'NEUAURA-001', source: 'wearable' } });
      }
      if (path === '/api/translate-message') {
        const body = JSON.parse(String(init?.body));
        turns.push(body);
        return translate(body, init?.signal);
      }
      if (path === '/api/speak') {
        speech.push(JSON.parse(String(init?.body)));
        return jsonResponse({ use_browser_tts: true });
      }
      if (path === '/api/orders/extract' || path === '/api/orders/confirm') extract();
      if (path === '/api/tables') return jsonResponse(makeTables(consent));
      if (path === '/api/menu') return jsonResponse({ items: MENU_ITEMS });
      if (path === '/api/sessions') return jsonResponse({ already_active: true });
      return jsonResponse([]);
    });
    return {
      turns, speech, extract, translate, polls: () => polls,
      next: async (id: string, transcript: string, language: string) => {
        latest = { id, transcript, language };
        await act(async () => { await vi.advanceTimersByTimeAsync(1100); });
      },
    };
  }

  it('routes fresh wearable turns in both directions without touching a pending order', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const feed = mockTranslationFeed();
    await renderWaiterApp();
    fireEvent.click(await screen.findByRole('button', { name: 'Assistant' }));
    fireEvent.click(await screen.findByRole('button', { name: 'NEUAURA Wearable' }));
    fireEvent.click(screen.getByLabelText('Auto Extract Order'));
    fireEvent.change(screen.getByLabelText(/conversation transcript/i), { target: { value: 'Keep this draft' } });
    fireEvent.click(screen.getByRole('tab', { name: 'Translate' }));
    expect(screen.getByRole('button', { name: 'NEUAURA Wearable' })).toHaveAttribute('aria-pressed', 'true');
    await waitFor(() => expect(feed.polls()).toBeGreaterThanOrEqual(2));
    await feed.next('boot', 'ESP32 booted', 'en-IN');
    expect(feed.turns).toEqual([]);
    await feed.next('a', 'पानी चाहिए', 'hi-IN');
    await feed.next('a', 'पानी चाहिए', 'hi-IN');
    expect(feed.turns).toEqual([{
      text: 'पानी चाहिए', speaker: 'customer', source_language: 'hi', target_language: 'te', session_id: 'session-1',
    }]);
    expect(feed.speech).toEqual([{ text: 'Translated पानी चाहिए', language: 'te' }]);
    fireEvent.click(screen.getByLabelText('Auto-play audio'));
    await feed.next('b', 'మీ ఆర్డర్ సిద్ధంగా ఉంది', 'te-IN');
    expect(feed.turns[1]).toMatchObject({ speaker: 'waiter', source_language: 'te', target_language: 'hi' });
    expect(feed.speech).toHaveLength(1);
    expect(screen.getByLabelText('Latest wearable translation')).toHaveTextContent('Translated మీ ఆర్డర్ సిద్ధంగా ఉంది');
    fireEvent.change(screen.getByLabelText('Wearable speaker'), { target: { value: 'waiter' } });
    fireEvent.change(screen.getByLabelText('Waiter language'), { target: { value: 'en' } });
    await feed.next('c', 'Please wait', 'unknown');
    expect(feed.turns[2]).toMatchObject({ speaker: 'waiter', source_language: 'en', target_language: 'hi' });
    fireEvent.click(screen.getByRole('tab', { name: 'Order' }));
    await feed.next('c', 'Please wait', 'unknown');
    expect(screen.getByLabelText(/conversation transcript/i)).toHaveValue('Keep this draft');
    expect(feed.extract).not.toHaveBeenCalled();
    expect(feed.turns).toHaveLength(3);
  });

  it('allows selecting the wearable from Translate and requires recording consent', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const feed = mockTranslationFeed('PENDING');
    await renderWaiterApp();
    fireEvent.click(await screen.findByRole('button', { name: 'Assistant' }));
    fireEvent.click(await screen.findByRole('tab', { name: 'Translate' }));
    fireEvent.click(screen.getByRole('button', { name: 'NEUAURA Wearable' }));
    await feed.next('no-consent', 'Please wait', 'en-IN');
    expect(feed.polls()).toBe(0);
    expect(feed.turns).toEqual([]);
    fireEvent.click(screen.getByRole('button', { name: 'Browser Microphone' }));
    expect(screen.getByRole('button', { name: 'Record customer' })).toBeDisabled();
  });

  it('cancels late wearable translations on exit and resumes after a failed translation', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const feed = mockTranslationFeed();
    await renderWaiterApp();
    fireEvent.click(await screen.findByRole('button', { name: 'Assistant' }));
    fireEvent.click(await screen.findByRole('tab', { name: 'Translate' }));
    fireEvent.click(screen.getByRole('button', { name: 'NEUAURA Wearable' }));
    await waitFor(() => expect(feed.polls()).toBe(1));
    feed.translate.mockResolvedValueOnce(jsonResponse({ detail: 'Provider busy' }, 502));
    await feed.next('error', 'Water please', 'en-IN');
    expect(screen.getByText('Provider busy')).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/Customer speech/)).toHaveValue('Water please');
    let finish!: (value: Response) => void;
    feed.translate.mockImplementationOnce(() => new Promise<Response>(resolve => { finish = resolve; }));
    await feed.next('late', 'Tea', 'en-IN');
    expect(feed.turns).toHaveLength(2);
    fireEvent.click(screen.getByRole('button', { name: 'Browser Microphone' }));
    expect(feed.translate.mock.calls[1][1]?.aborted).toBe(true);
    const count = feed.polls();
    await act(async () => { finish(jsonResponse({ original_text: 'Tea', translated_text: 'Late result' })); });
    await feed.next('other', 'Anything else', 'en-IN');
    expect(feed.polls()).toBe(count);
    expect(feed.speech).toHaveLength(0);
    expect(screen.queryByText('Late result')).toBeNull();
    expect(feed.extract).not.toHaveBeenCalled();
  });

  it('ignores empty/startup messages and normalizes wearable languages', () => {
    expect(isIgnorableWearableTranscript('')).toBe(true);
    expect(isIgnorableWearableTranscript('   ')).toBe(true);
    expect(isIgnorableWearableTranscript('...')).toBe(true);
    expect(isIgnorableWearableTranscript('ESP32 booted')).toBe(true);
    expect(isIgnorableWearableTranscript('[SYSTEM] WiFi connected')).toBe(true);
    expect(isIgnorableWearableTranscript('NEUAURA-001 ready')).toBe(true);
    expect(isIgnorableWearableTranscript('Hello sir, did you like the video?')).toBe(false);
    expect(isIgnorableWearableTranscript('రెండు మసాలా దోసలు')).toBe(false);
    expect(isIgnorableWearableTranscript('दो चिकन बिरयानी')).toBe(false);

    expect(normalizeWearableLanguage('en-IN')).toBe('en');
    expect(normalizeWearableLanguage('te-IN')).toBe('te');
    expect(normalizeWearableLanguage('hi-IN')).toBe('hi');
    expect(normalizeWearableLanguage('te-en')).toBe('te-en');
    expect(normalizeWearableLanguage('hi-en')).toBe('hi-en');
    expect(normalizeWearableLanguage('unknown')).toBe('auto');
    expect(normalizeWearableLanguage('')).toBe('auto');
  });

  it('requires recording consent before polling and preserves browser mic option', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const hardwareCalls: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/api/hardware/waiter/transcript')) {
          hardwareCalls.push(url);
          return jsonResponse({ success: true, data: null });
        }
        if (url.includes('/api/tables')) return jsonResponse(makeTables('PENDING', 'PENDING'));
        if (url.includes('/api/menu')) return jsonResponse({ items: MENU_ITEMS });
        if (url.includes('/api/devices')) return jsonResponse([]);
        if (url.includes('/api/orders/drafts/')) return jsonResponse([]);
        if (url.includes('/api/orders')) return jsonResponse([]);
        if (url.includes('/api/notifications')) return jsonResponse([]);
        if (url.includes('/api/service-requests')) return jsonResponse([]);
        if (url.includes('/api/ai/samples')) return jsonResponse([]);
        if (url.includes('/api/employees')) return jsonResponse([]);
        return jsonResponse({});
      })
    );

    await renderWaiterApp();

    fireEvent.click(await screen.findByRole('button', { name: /assistant/i }));
    expect(await screen.findByRole('button', { name: /browser microphone/i })).toBeInTheDocument();
    const wearableBtn = screen.getByRole('button', { name: /neuaura wearable/i });
    expect(wearableBtn).toBeInTheDocument();

    // Browser mic button is visible by default
    expect(screen.getByRole('button', { name: /start voice recording/i })).toBeInTheDocument();

    // Switch to NEUAURA Wearable while consent is PENDING
    fireEvent.click(wearableBtn);
    expect(screen.getByText(/Device ID: NEUAURA-001/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Grant recording consent above to listen for NEUAURA Wearable transcripts/i)
    ).toBeInTheDocument();
    expect(screen.queryByText(/battery/i)).not.toBeInTheDocument();
    expect(hardwareCalls).toHaveLength(0);
  });

  it('establishes baseline, receives new transcripts once, ignores startup/duplicate/busy overwrites, and stops on exit', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let hwResponse: any = {
      id: 'old-baseline-1',
      device_id: 'NEUAURA-001',
      transcript: 'Old transcript before wearable mode',
      language: 'en-IN',
      source: 'wearable',
      timestamp: '2026-12-16T15:10:00+00:00',
    };
    let hwPollCount = 0;

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/api/hardware/waiter/transcript')) {
          hwPollCount += 1;
          return jsonResponse({ success: true, data: hwResponse });
        }
        if (url.includes('/api/tables')) return jsonResponse(makeTables('GRANTED', 'GRANTED'));
        if (url.includes('/api/menu')) return jsonResponse({ items: MENU_ITEMS });
        if (url.includes('/api/devices')) return jsonResponse([]);
        if (url.includes('/api/orders/drafts/')) return jsonResponse([]);
        if (url.includes('/api/orders')) return jsonResponse([]);
        if (url.includes('/api/notifications')) return jsonResponse([]);
        if (url.includes('/api/service-requests')) return jsonResponse([]);
        if (url.includes('/api/ai/samples')) return jsonResponse([]);
        if (url.includes('/api/employees')) return jsonResponse([]);
        return jsonResponse({});
      })
    );

    await renderWaiterApp();
    fireEvent.click(await screen.findByRole('button', { name: /assistant/i }));
    fireEvent.click(await screen.findByRole('button', { name: /neuaura wearable/i }));

    await waitFor(() => expect(hwPollCount).toBeGreaterThanOrEqual(1));
    const textarea = screen.getByLabelText(/conversation transcript/i) as HTMLTextAreaElement;
    // Baseline old transcript must NOT populate the field
    expect(textarea.value).toBe('');
    expect(screen.getAllByText('Waiting for wearable input').length).toBeGreaterThan(0);

    // Temporary startup message should be ignored
    hwResponse = {
      id: 'startup-1',
      device_id: 'NEUAURA-001',
      transcript: 'ESP32 booted',
      language: 'en-IN',
      source: 'wearable',
      timestamp: '2026-12-16T15:11:00+00:00',
    };
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });
    expect(textarea.value).toBe('');

    // New valid transcript arrives
    hwResponse = {
      id: 'new-order-1',
      device_id: 'NEUAURA-001',
      transcript: 'Two chicken biryani please',
      language: 'en-IN',
      source: 'wearable',
      timestamp: '2026-12-16T15:12:00+00:00',
    };
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });

    await waitFor(() => expect(textarea.value).toBe('Two chicken biryani please'));
    expect(screen.getByText('en-IN')).toBeInTheDocument();
    expect(screen.getByText('NEUAURA WEARABLE')).toBeInTheDocument();

    // User edits unsaved transcript; subsequent poll with same ID or new ID must NOT overwrite
    fireEvent.change(textarea, { target: { value: 'Two chicken biryani, less spicy' } });
    hwResponse = {
      id: 'new-order-2',
      device_id: 'NEUAURA-001',
      transcript: 'One masala dosa',
      language: 'en-IN',
      source: 'wearable',
      timestamp: '2026-12-16T15:13:00+00:00',
    };
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });
    expect(textarea.value).toBe('Two chicken biryani, less spicy');
    expect(screen.getAllByText(/unsaved transcript or extraction was active/i).length).toBeGreaterThan(0);

    // Leaving wearable mode stops polling
    fireEvent.click(screen.getByRole('button', { name: /browser microphone/i }));
    const countOnExit = hwPollCount;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3500);
    });
    expect(hwPollCount).toBe(countOnExit);
  });

  it('handles backend disconnection and automatic recovery, plus table switching reset', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let failBackend = false;
    let hwResponse: any = {
      id: 'base-1',
      device_id: 'NEUAURA-001',
      transcript: 'Initial baseline',
      language: 'en-IN',
      source: 'wearable',
      timestamp: '2026-12-16T15:10:00+00:00',
    };

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/api/hardware/waiter/transcript')) {
          if (failBackend) {
            return jsonResponse({ detail: 'Backend temporarily unavailable' }, 503);
          }
          return jsonResponse({ success: true, data: hwResponse });
        }
        if (url.includes('/api/tables')) return jsonResponse(makeTables('GRANTED', 'GRANTED'));
        if (url.includes('/api/menu')) return jsonResponse({ items: MENU_ITEMS });
        if (url.includes('/api/devices')) return jsonResponse([]);
        if (url.includes('/api/orders/drafts/')) return jsonResponse([]);
        if (url.includes('/api/orders')) return jsonResponse([]);
        if (url.includes('/api/notifications')) return jsonResponse([]);
        if (url.includes('/api/service-requests')) return jsonResponse([]);
        if (url.includes('/api/ai/samples')) return jsonResponse([]);
        if (url.includes('/api/employees')) return jsonResponse([]);
        if (url.includes('/api/sessions')) {
          return jsonResponse({
            already_active: true,
            session: makeTables('GRANTED', 'GRANTED')[1].active_session,
          });
        }
        return jsonResponse({});
      })
    );

    await renderWaiterApp();
    fireEvent.click(await screen.findByRole('button', { name: /assistant/i }));
    fireEvent.click(await screen.findByRole('button', { name: /neuaura wearable/i }));
    await waitFor(() => expect(screen.getAllByText('Waiting for wearable input').length).toBeGreaterThan(0));

    // Simulate backend disconnection
    failBackend = true;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });
    expect(await screen.findByRole('alert')).toHaveTextContent(/Backend temporarily unavailable/i);

    // Recover backend and deliver Telugu transcript
    failBackend = false;
    hwResponse = {
      id: 'te-order-1',
      device_id: 'NEUAURA-001',
      transcript: 'రెండు మసాలా దోసలు',
      language: 'te-IN',
      source: 'wearable',
      timestamp: '2026-12-16T15:14:00+00:00',
    };
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument());
    const textarea = screen.getByLabelText(/conversation transcript/i) as HTMLTextAreaElement;
    expect(textarea.value).toBe('రెండు మసాలా దోసలు');

    // Switch to Table 02 -> listener resets and establishes new baseline (ignoring te-order-1)
    fireEvent.click(screen.getByRole('button', { name: /tables/i }));
    const openButtons = await screen.findAllByRole('button', { name: /open session/i });
    fireEvent.click(openButtons[1]);

    await waitFor(() => expect(screen.getByText(/Table 02/i)).toBeInTheDocument());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });
    const newTextarea = screen.getByLabelText(/conversation transcript/i) as HTMLTextAreaElement;
    expect(newTextarea.value).toBe('');
    expect(screen.getByText('No transcript received yet.')).toBeInTheDocument();
  });

  it('auto-extracts Hindi/English/Telugu wearable orders without stale state and lets waiter confirm to kitchen', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let hwResponse: any = null;
    const extractCalls: any[] = [];
    const confirmCalls: any[] = [];

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes('/api/hardware/waiter/transcript')) {
          return jsonResponse({ success: true, data: hwResponse });
        }
        if (url.includes('/api/orders/extract')) {
          const body = JSON.parse(String(init?.body || '{}'));
          extractCalls.push(body);
          return jsonResponse({
            draft_id: 'draft-1',
            conversation_id: 'conv-1',
            intent: 'PLACE_ORDER',
            original_transcript: body.transcript,
            translated_transcript: 'Two chicken biryani',
            items: [
              {
                menu_item_id: 'menu-cb001',
                item_code: 'CB001',
                item_name: 'Chicken Biryani',
                quantity: 2,
                unit_price_paise: 32000,
                line_total_paise: 64000,
                customizations: [],
                notes: '',
              },
            ],
            clarification_questions: [],
            unavailable_items: [],
            service_requests: [],
            estimated_total_paise: 64000,
            pipeline_stages: {
              language_detected: body.language,
              extraction_provider: 'deterministic_menu_nlp',
              fallback_used: false,
              latency_ms: 4.2,
            },
          });
        }
        if (url.includes('/api/orders/confirm')) {
          const body = JSON.parse(String(init?.body || '{}'));
          confirmCalls.push(body);
          return jsonResponse({
            duplicate_prevented: false,
            order: {
              id: 'order-1',
              order_number: 'ORD-101',
              round_number: 1,
              items: body.items,
            },
          });
        }
        if (url.includes('/api/tables')) return jsonResponse(makeTables('GRANTED', 'GRANTED'));
        if (url.includes('/api/menu')) return jsonResponse({ items: MENU_ITEMS });
        if (url.includes('/api/devices')) return jsonResponse([]);
        if (url.includes('/api/orders/drafts/')) return jsonResponse([]);
        if (url.includes('/api/orders')) return jsonResponse([]);
        if (url.includes('/api/notifications')) return jsonResponse([]);
        if (url.includes('/api/service-requests')) return jsonResponse([]);
        if (url.includes('/api/ai/samples')) return jsonResponse([]);
        if (url.includes('/api/employees')) return jsonResponse([]);
        return jsonResponse({});
      })
    );

    await renderWaiterApp();
    fireEvent.click(await screen.findByRole('button', { name: /assistant/i }));
    fireEvent.click(await screen.findByRole('button', { name: /neuaura wearable/i }));
    await waitFor(() => expect(screen.getAllByText('Waiting for wearable input').length).toBeGreaterThan(0));

    // Enable Auto Extract Order
    const toggle = screen.getByLabelText(/auto extract order/i) as HTMLInputElement;
    fireEvent.click(toggle);
    expect(toggle.checked).toBe(true);

    // Send Hindi transcript from wearable
    hwResponse = {
      id: 'hi-order-1',
      device_id: 'NEUAURA-001',
      transcript: 'दो चिकन बिरयानी',
      language: 'hi-IN',
      source: 'wearable',
      timestamp: '2026-12-16T15:15:00+00:00',
    };

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });

    await waitFor(() => expect(extractCalls).toHaveLength(1));
    expect(extractCalls[0].transcript).toBe('दो चिकन बिरयानी');
    expect(extractCalls[0].language).toBe('hi');
    expect(extractCalls[0].source).toBe('wearable');
    // Must NEVER auto-confirm
    expect(confirmCalls).toHaveLength(0);

    // Waiter reviews draft and clicks Confirm & Send to Kitchen
    const confirmBtn = await screen.findByRole('button', { name: /confirm & send to kitchen/i });
    fireEvent.click(confirmBtn);
    await waitFor(() => expect(confirmCalls).toHaveLength(1));
    expect(confirmCalls[0].items[0].menu_item_id).toBe('menu-cb001');
  });

  it('supports manual extraction mode and prevents overlapping polling requests', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let resolveSlowPoll: ((res: Response) => void) | null = null;
    let pollStep = 0;
    let inFlightCount = 0;
    let maxConcurrentPolls = 0;
    const extractCalls: any[] = [];

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes('/api/hardware/waiter/transcript')) {
          pollStep += 1;
          inFlightCount += 1;
          maxConcurrentPolls = Math.max(maxConcurrentPolls, inFlightCount);
          try {
            if (pollStep === 1) {
              return jsonResponse({ success: true, data: null });
            }
            if (pollStep === 2) {
              return await new Promise<Response>((resolve) => {
                resolveSlowPoll = resolve;
              });
            }
            return jsonResponse({
              success: true,
              data: {
                id: 'manual-order-1',
                device_id: 'NEUAURA-001',
                transcript: 'Two masala dosa',
                language: 'en-IN',
                source: 'wearable',
                timestamp: '2026-12-16T15:16:00+00:00',
              },
            });
          } finally {
            if (pollStep !== 2) {
              inFlightCount -= 1;
            }
          }
        }
        if (url.includes('/api/orders/extract')) {
          const body = JSON.parse(String(init?.body || '{}'));
          extractCalls.push(body);
          return jsonResponse({
            draft_id: 'draft-manual-1',
            conversation_id: 'conv-manual-1',
            intent: 'PLACE_ORDER',
            original_transcript: body.transcript,
            translated_transcript: 'Two masala dosa',
            items: [
              {
                menu_item_id: 'menu-sb003',
                item_code: 'SB003',
                item_name: 'Masala Dosa',
                quantity: 2,
                unit_price_paise: 12000,
                line_total_paise: 24000,
                customizations: [],
                notes: '',
              },
            ],
            clarification_questions: [],
            unavailable_items: [],
            service_requests: [],
            estimated_total_paise: 24000,
          });
        }
        if (url.includes('/api/tables')) return jsonResponse(makeTables('GRANTED', 'GRANTED'));
        if (url.includes('/api/menu')) return jsonResponse({ items: MENU_ITEMS });
        if (url.includes('/api/devices')) return jsonResponse([]);
        if (url.includes('/api/orders/drafts/')) return jsonResponse([]);
        if (url.includes('/api/orders')) return jsonResponse([]);
        if (url.includes('/api/notifications')) return jsonResponse([]);
        if (url.includes('/api/service-requests')) return jsonResponse([]);
        if (url.includes('/api/ai/samples')) return jsonResponse([]);
        if (url.includes('/api/employees')) return jsonResponse([]);
        return jsonResponse({});
      })
    );

    await renderWaiterApp();
    fireEvent.click(await screen.findByRole('button', { name: /assistant/i }));
    fireEvent.click(await screen.findByRole('button', { name: /neuaura wearable/i }));
    await waitFor(() => expect(pollStep).toBe(1));

    // Trigger slow poll #2 and advance 3 seconds while it is still pending -> no overlap!
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });
    expect(pollStep).toBe(2);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(pollStep).toBe(2);
    expect(maxConcurrentPolls).toBe(1);

    // Resolve slow poll #2 with incoming wearable transcript while Auto Extract Order is OFF
    inFlightCount -= 1;
    resolveSlowPoll!(
      jsonResponse({
        success: true,
        data: {
          id: 'manual-order-1',
          device_id: 'NEUAURA-001',
          transcript: 'Two masala dosa',
          language: 'en-IN',
          source: 'wearable',
          timestamp: '2026-12-16T15:16:00+00:00',
        },
      })
    );

    const textarea = screen.getByLabelText(/conversation transcript/i) as HTMLTextAreaElement;
    await waitFor(() => expect(textarea.value).toBe('Two masala dosa'));
    expect(extractCalls).toHaveLength(0);

    // Waiter manually clicks Extract Structured Order
    fireEvent.click(screen.getByRole('button', { name: /extract structured order/i }));
    await waitFor(() => expect(extractCalls).toHaveLength(1));
    expect(extractCalls[0].source).toBe('wearable');
    expect(extractCalls[0].language).toBe('en');
  });
});
