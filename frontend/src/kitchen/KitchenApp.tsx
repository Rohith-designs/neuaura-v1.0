import { useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, AlertTriangle, Ban, CheckCircle2, Clock, Flame, Printer, RefreshCw, Utensils } from 'lucide-react';
import { apiFetch } from '../services/api';
import { useWebSocketChannel } from '../hooks/useWebSocket';
import { AppTopBar } from '../components/AppTopBar';
import { ModalDialog } from '../components/ModalDialog';
import { elapsedMinutesSince, formatElapsedTimer, formatISTTime } from '../utils/time';
import type { MenuItem, Order } from '../types';

type KdsSection = 'ALL' | 'NEW' | 'PREPARING' | 'READY' | 'DELAYED' | 'COMPLETED';

const TERMINAL_ITEM_STATES = new Set(['SERVED', 'CANCELLED', 'UNAVAILABLE']);

export function KitchenApp() {
  const qc = useQueryClient();
  const [section, setSection] = useState<KdsSection>('ALL');
  const [nowTick, setNowTick] = useState(Date.now());
  const [printOrder, setPrintOrder] = useState<Order | null>(null);
  const [showAvailability, setShowAvailability] = useState(false);
  const [busyKeys, setBusyKeys] = useState<Record<string, boolean>>({});
  const [banner, setBanner] = useState<string | null>(null);

  useEffect(() => {
    const id = window.setInterval(() => setNowTick(Date.now()), 5000);
    return () => window.clearInterval(id);
  }, []);

  const ordersQ = useQuery({
    queryKey: ['kitchen-orders'],
    queryFn: () => apiFetch<Order[]>('/api/kitchen/orders'),
  });

  const menuQ = useQuery({
    queryKey: ['menu'],
    queryFn: () => apiFetch<{ items: MenuItem[] }>('/api/menu'),
  });

  const kdsWs = useWebSocketChannel(
    'kitchen',
    (msg) => {
      if (['ORDER_CREATED', 'ORDER_UPDATED', 'ORDER_ITEM_UPDATED', 'TABLE_TRANSFERRED', 'SESSION_CLOSED'].includes(msg.event)) {
        qc.invalidateQueries({ queryKey: ['kitchen-orders'] });
      }
      if (msg.event === 'MENU_UPDATED') {
        qc.invalidateQueries({ queryKey: ['menu'] });
      }
    },
    '',
    () => {
      qc.invalidateQueries({ queryKey: ['kitchen-orders'] });
      qc.invalidateQueries({ queryKey: ['menu'] });
    }
  );

  const isOrderAutoDelayed = (o: Order) =>
    !['SERVED', 'CANCELLED', 'REJECTED', 'READY'].includes(o.status) &&
    (o.is_delayed || elapsedMinutesSince(o.created_at, nowTick) >= 15);

  const filtered = useMemo(() => {
    const all = ordersQ.data || [];
    switch (section) {
      case 'NEW':
        return all.filter((o) => o.status === 'NEW');
      case 'PREPARING':
        return all.filter((o) => o.status === 'ACCEPTED' || o.status === 'PREPARING');
      case 'READY':
        return all.filter((o) => o.status === 'READY');
      case 'DELAYED':
        return all.filter(isOrderAutoDelayed);
      case 'COMPLETED':
        return all.filter((o) => ['SERVED', 'CANCELLED', 'REJECTED'].includes(o.status));
      default:
        return all.filter((o) => !['SERVED', 'CANCELLED', 'REJECTED'].includes(o.status));
    }
  }, [ordersQ.data, section, nowTick]);

  async function runAction(key: string, fn: () => Promise<void>) {
    if (busyKeys[key]) return;
    setBusyKeys((prev) => ({ ...prev, [key]: true }));
    setBanner(null);
    try {
      await fn();
    } catch (err: any) {
      setBanner(err.message || 'Kitchen action failed');
    } finally {
      setBusyKeys((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
    }
  }

  async function transitionOrder(orderId: string, status: string) {
    await runAction(`order-${orderId}`, async () => {
      await apiFetch(`/api/orders/${orderId}/status`, {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      });
      await qc.invalidateQueries({ queryKey: ['kitchen-orders'] });
    });
  }

  async function toggleDelay(order: Order) {
    await runAction(`delay-${order.id}`, async () => {
      await apiFetch(`/api/orders/${order.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_delayed: !order.is_delayed }),
      });
      await qc.invalidateQueries({ queryKey: ['kitchen-orders'] });
    });
  }

  async function setItemPrep(orderId: string, itemId: string, nextStatus: string) {
    await runAction(`item-${itemId}`, async () => {
      await apiFetch(`/api/orders/${orderId}/items/${itemId}`, {
        method: 'PATCH',
        body: JSON.stringify({ prep_status: nextStatus }),
      });
      await qc.invalidateQueries({ queryKey: ['kitchen-orders'] });
    });
  }

  const allOrders = ordersQ.data || [];
  const counts = {
    ALL: allOrders.filter((o) => !['SERVED', 'CANCELLED', 'REJECTED'].includes(o.status)).length,
    NEW: allOrders.filter((o) => o.status === 'NEW').length,
    PREPARING: allOrders.filter((o) => o.status === 'ACCEPTED' || o.status === 'PREPARING').length,
    READY: allOrders.filter((o) => o.status === 'READY').length,
    DELAYED: allOrders.filter(isOrderAutoDelayed).length,
    COMPLETED: allOrders.filter((o) => ['SERVED', 'CANCELLED', 'REJECTED'].includes(o.status)).length,
  };

  return (
    <div className="min-h-dvh flex flex-col bg-[var(--bg-page)]">
      <AppTopBar
        title="Kitchen Display System (KDS)"
        subtitle={`Real-time WS: ${kdsWs.status} · Active Tickets: ${counts.ALL} · IST`}
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 py-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Kitchen ticket sections">
            {(['ALL', 'NEW', 'PREPARING', 'READY', 'DELAYED', 'COMPLETED'] as const).map((sec) => (
              <button
                key={sec}
                type="button"
                role="tab"
                aria-selected={section === sec}
                onClick={() => setSection(sec)}
                className={`px-3.5 py-2 rounded-xl text-xs font-semibold transition ${
                  section === sec
                    ? 'bg-[#0F766E] text-white'
                    : 'bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-primary)]'
                }`}
              >
                {sec} ({counts[sec]})
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setShowAvailability((v) => !v)}
              className="px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-xs font-medium inline-flex items-center gap-1.5"
            >
              <Utensils className="w-3.5 h-3.5" aria-hidden="true" />
              {showAvailability ? 'Hide 86 / Availability' : '86 / Item Availability'}
            </button>
            <button
              type="button"
              onClick={() => qc.invalidateQueries({ queryKey: ['kitchen-orders'] })}
              className="px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-xs font-medium inline-flex items-center gap-1.5"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" /> Refresh
            </button>
          </div>
        </div>

        {banner && (
          <div role="alert" className="rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-2 text-xs text-red-700 dark:text-red-300 flex justify-between">
            <span>{banner}</span>
            <button type="button" onClick={() => setBanner(null)} className="underline">Dismiss</button>
          </div>
        )}

        {kdsWs.status !== 'connected' && (
          <div role="alert" className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2 text-xs text-amber-800 dark:text-amber-200 flex items-center gap-2">
            <AlertCircle className="w-4 h-4" aria-hidden="true" />
            WebSocket reconnecting ({kdsWs.status}). Auto-sync resumes on reconnect.
          </div>
        )}

        {showAvailability && (
          <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
            <h2 className="text-sm font-semibold mb-3">Quick Item Availability Toggle (Kitchen 86)</h2>
            <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-2 max-h-60 overflow-y-auto">
              {(menuQ.data?.items || []).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  disabled={Boolean(busyKeys[`avail-${m.id}`])}
                  onClick={() =>
                    runAction(`avail-${m.id}`, async () => {
                      await apiFetch(`/api/menu/items/${m.id}`, {
                        method: 'PATCH',
                        body: JSON.stringify({ available: !m.available }),
                      });
                      await qc.invalidateQueries({ queryKey: ['menu'] });
                    })
                  }
                  className={`p-2 rounded-lg border text-left text-xs transition ${
                    m.available
                      ? 'border-emerald-500/30 bg-emerald-500/10'
                      : 'border-red-500/40 bg-red-500/10 line-through opacity-75'
                  }`}
                >
                  <div className="font-medium truncate">{m.name}</div>
                  <div className="text-[10px]">{m.available ? 'AVAILABLE' : '86 / OUT'}</div>
                </button>
              ))}
            </div>
          </section>
        )}

        {filtered.length === 0 ? (
          <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-12 text-center text-sm text-[var(--text-muted)]">
            No kitchen tickets in {section}.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {filtered.map((order) => {
              const elapsedMin = elapsedMinutesSince(order.created_at, nowTick);
              const delayed = isOrderAutoDelayed(order);
              const orderBusy = Boolean(busyKeys[`order-${order.id}`]);
              const activeItems = order.items.filter((i) => !['CANCELLED', 'UNAVAILABLE'].includes(i.prep_status || 'NEW'));
              const readyCount = activeItems.filter((i) => i.prep_status === 'READY' || i.prep_status === 'SERVED').length;

              return (
                <article
                  key={order.id}
                  className={`rounded-2xl border-2 bg-[var(--bg-surface)] p-4 flex flex-col justify-between gap-3 shadow-xs ${
                    delayed
                      ? 'border-red-500'
                      : order.status === 'NEW'
                        ? 'border-amber-500'
                        : order.status === 'READY'
                          ? 'border-emerald-500'
                          : 'border-[var(--border-subtle)]'
                  }`}
                >
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-2 border-b border-[var(--border-subtle)] pb-2.5">
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="text-lg font-bold">Table {order.table_number}</span>
                          <span className="px-2 py-0.5 rounded bg-[var(--bg-secondary)] text-xs font-mono">
                            {order.ticket_number}
                          </span>
                          {order.priority !== 'NORMAL' && (
                            <span className="px-2 py-0.5 rounded bg-red-600 text-white text-[10px] font-bold uppercase">
                              {order.priority}
                            </span>
                          )}
                        </div>
                        <div className="text-xs text-[var(--text-muted)] mt-0.5">
                          {order.order_number} · Round {order.round_number} · {order.waiter_name}
                        </div>
                        <div className="text-[11px] text-[var(--text-muted)]">
                          Placed {formatISTTime(order.created_at)} · Ready {readyCount}/{activeItems.length}
                        </div>
                      </div>
                      <div className="text-right">
                        <span
                          className={`inline-block px-2.5 py-0.5 rounded-full text-xs font-bold ${
                            order.status === 'NEW'
                              ? 'bg-amber-500 text-white'
                              : order.status === 'READY'
                                ? 'bg-emerald-600 text-white'
                                : order.status === 'PREPARING' || order.status === 'ACCEPTED'
                                  ? 'bg-[#0F766E] text-white'
                                  : 'bg-slate-500 text-white'
                          }`}
                        >
                          {order.status}
                        </span>
                        <div
                          className={`text-xs mt-1 inline-flex items-center gap-1 justify-end w-full font-medium ${
                            delayed || elapsedMin >= 15 ? 'text-red-600 dark:text-red-400' : 'text-[var(--text-muted)]'
                          }`}
                        >
                          <Clock className="w-3 h-3" aria-hidden="true" /> {formatElapsedTimer(order.created_at, nowTick)}
                        </div>
                      </div>
                    </div>

                    {order.special_instructions && (
                      <div className="text-xs p-2.5 rounded-xl bg-amber-500/15 border border-amber-500/40 font-semibold flex items-start gap-2 text-amber-900 dark:text-amber-200">
                        <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                        <span>Special Note: {order.special_instructions}</span>
                      </div>
                    )}

                    <ul className="list-none p-0 m-0 space-y-2">
                      {order.items.map((it) => {
                        const prep = it.prep_status || 'NEW';
                        const isExcluded = prep === 'CANCELLED' || prep === 'UNAVAILABLE';
                        const isTerminal = TERMINAL_ITEM_STATES.has(prep);
                        const itemBusy = Boolean(busyKeys[`item-${it.id}`]);

                        return (
                          <li
                            key={it.id}
                            className={`p-2.5 rounded-xl flex items-start justify-between gap-2 ${
                              isExcluded
                                ? 'bg-red-500/10 border border-red-500/30 opacity-75'
                                : 'bg-[var(--bg-secondary)]'
                            }`}
                          >
                            <div className="min-w-0">
                              <div className={`font-semibold text-sm ${isExcluded ? 'line-through' : ''}`}>
                                {it.quantity} × {it.item_name}
                              </div>
                              <div className="text-[10px] font-mono uppercase text-[var(--text-muted)] mt-0.5">
                                Status: {prep}
                              </div>
                              {it.notes && (
                                <div className="text-xs font-semibold text-amber-700 dark:text-amber-300 mt-0.5">
                                  ★ {it.notes}
                                </div>
                              )}
                              {it.customizations.length > 0 && (
                                <div className="text-xs font-medium text-amber-700 dark:text-amber-300 mt-0.5">
                                  ★ {it.customizations.join(' · ')}
                                </div>
                              )}
                            </div>

                            {!['SERVED', 'CANCELLED', 'REJECTED'].includes(order.status) && it.id && !isTerminal && (
                              <div className="flex flex-col gap-1 shrink-0">
                                <button
                                  type="button"
                                  disabled={itemBusy}
                                  onClick={() => setItemPrep(order.id, it.id!, prep === 'READY' ? 'PREPARING' : 'READY')}
                                  className={`px-2 py-1 rounded-lg text-[11px] font-semibold disabled:opacity-50 ${
                                    prep === 'READY'
                                      ? 'bg-emerald-600 text-white'
                                      : 'border border-[var(--border-subtle)] bg-[var(--bg-surface)]'
                                  }`}
                                >
                                  {prep === 'READY' ? 'Item Ready ✓' : 'Mark Ready'}
                                </button>
                                <button
                                  type="button"
                                  disabled={itemBusy}
                                  onClick={() => setItemPrep(order.id, it.id!, 'UNAVAILABLE')}
                                  className="px-2 py-0.5 rounded-lg border border-red-500/40 text-red-600 dark:text-red-400 text-[10px] font-semibold inline-flex items-center justify-center gap-1 disabled:opacity-50"
                                >
                                  <Ban className="w-2.5 h-2.5" aria-hidden="true" /> 86 Unavail
                                </button>
                              </div>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  </div>

                  <div className="pt-2 border-t border-[var(--border-subtle)] space-y-2">
                    <div className="flex flex-wrap gap-2">
                      {order.status === 'NEW' && (
                        <>
                          <button
                            type="button"
                            disabled={orderBusy}
                            onClick={() => transitionOrder(order.id, 'ACCEPTED')}
                            className="flex-1 py-2.5 px-3 rounded-xl bg-[#0F766E] text-white text-xs font-semibold disabled:opacity-50"
                          >
                            Accept Ticket
                          </button>
                          <button
                            type="button"
                            disabled={orderBusy}
                            onClick={() => transitionOrder(order.id, 'REJECTED')}
                            className="py-2.5 px-3 rounded-xl border border-red-500/40 text-red-600 text-xs font-medium disabled:opacity-50"
                          >
                            Reject
                          </button>
                        </>
                      )}
                      {order.status === 'ACCEPTED' && (
                        <button
                          type="button"
                          disabled={orderBusy}
                          onClick={() => transitionOrder(order.id, 'PREPARING')}
                          className="flex-1 py-2.5 px-3 rounded-xl bg-amber-600 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 disabled:opacity-50"
                        >
                          <Flame className="w-4 h-4" aria-hidden="true" /> Start Preparing
                        </button>
                      )}
                      {order.status === 'PREPARING' && (
                        <button
                          type="button"
                          disabled={orderBusy || activeItems.length === 0}
                          onClick={() => transitionOrder(order.id, 'READY')}
                          className="flex-1 py-2.5 px-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 disabled:opacity-50"
                        >
                          <CheckCircle2 className="w-4 h-4" aria-hidden="true" /> Mark Order READY
                        </button>
                      )}
                      {order.status === 'READY' && (
                        <button
                          type="button"
                          disabled={orderBusy}
                          onClick={() => transitionOrder(order.id, 'SERVED')}
                          className="flex-1 py-2.5 px-3 rounded-xl bg-[#16191D] text-white text-xs font-semibold disabled:opacity-50"
                        >
                          Mark Served
                        </button>
                      )}
                    </div>

                    <div className="flex items-center justify-between text-xs">
                      <button
                        type="button"
                        disabled={Boolean(busyKeys[`delay-${order.id}`])}
                        onClick={() => toggleDelay(order)}
                        className={`px-2 py-1 rounded border text-[11px] ${
                          order.is_delayed ? 'border-red-500 text-red-600 font-semibold' : 'border-[var(--border-subtle)]'
                        }`}
                      >
                        {order.is_delayed ? 'Delayed Flagged' : 'Flag Delay'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setPrintOrder(order)}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded border border-[var(--border-subtle)] text-[11px]"
                      >
                        <Printer className="w-3 h-3" aria-hidden="true" /> Print KOT
                      </button>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </main>

      <ModalDialog
        open={Boolean(printOrder)}
        onClose={() => setPrintOrder(null)}
        title={printOrder ? `Printable KOT — ${printOrder.ticket_number}` : 'Printable KOT'}
      >
        {printOrder && (
          <div className="font-mono text-xs space-y-3">
            <div className="border-b border-dashed border-[var(--border-subtle)] pb-2">
              <div>NEUAURA KITCHEN ORDER TICKET</div>
              <div>Ticket: {printOrder.ticket_number} | Order: {printOrder.order_number}</div>
              <div>Table: {printOrder.table_number} | Round: {printOrder.round_number}</div>
              <div>Waiter: {printOrder.waiter_name} | Time: {formatISTTime(printOrder.created_at)} IST</div>
            </div>
            <div className="space-y-1">
              {printOrder.items
                .filter((it) => !['CANCELLED', 'UNAVAILABLE'].includes(it.prep_status || 'NEW'))
                .map((it) => (
                  <div key={it.id}>
                    {it.quantity}x {it.item_name}
                    {it.notes && ` · ${it.notes}`}
                    {it.customizations.length > 0 && ` [${it.customizations.join(', ')}]`}
                  </div>
                ))}
            </div>
            <button
              type="button"
              onClick={() => window.print()}
              className="w-full py-2 rounded-lg bg-[#0F766E] text-white font-sans font-medium"
            >
              Print Ticket
            </button>
          </div>
        )}
      </ModalDialog>
    </div>
  );
}
