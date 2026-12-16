import { useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, CheckCircle2, Clock, Flame, Printer, RefreshCw, Utensils } from 'lucide-react';
import { apiFetch } from '../services/api';
import { useWebSocketChannel } from '../hooks/useWebSocket';
import { AppTopBar } from '../components/AppTopBar';
import { ModalDialog } from '../components/ModalDialog';
import type { MenuItem, Order } from '../types';

type KdsSection = 'ALL' | 'NEW' | 'PREPARING' | 'READY' | 'DELAYED' | 'COMPLETED';

export function KitchenApp() {
  const qc = useQueryClient();
  const [section, setSection] = useState<KdsSection>('ALL');
  const [nowTick, setNowTick] = useState(Date.now());
  const [printOrder, setPrintOrder] = useState<Order | null>(null);
  const [showAvailability, setShowAvailability] = useState(false);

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

  const kdsWs = useWebSocketChannel('kitchen', (msg) => {
    if (['ORDER_CREATED', 'ORDER_UPDATED', 'ORDER_ITEM_UPDATED'].includes(msg.event)) {
      qc.invalidateQueries({ queryKey: ['kitchen-orders'] });
    }
  });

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
        return all.filter((o) => o.is_delayed && !['SERVED', 'CANCELLED', 'REJECTED'].includes(o.status));
      case 'COMPLETED':
        return all.filter((o) => ['SERVED', 'CANCELLED', 'REJECTED'].includes(o.status));
      default:
        return all.filter((o) => !['SERVED', 'CANCELLED', 'REJECTED'].includes(o.status));
    }
  }, [ordersQ.data, section]);

  async function transitionOrder(orderId: string, status: string) {
    await apiFetch(`/api/orders/${orderId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    });
    await qc.invalidateQueries({ queryKey: ['kitchen-orders'] });
  }

  async function toggleDelay(order: Order) {
    await apiFetch(`/api/orders/${order.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ is_delayed: !order.is_delayed }),
    });
    await qc.invalidateQueries({ queryKey: ['kitchen-orders'] });
  }

  async function toggleItemPrep(orderId: string, itemId: string, current: string) {
    const next = current === 'READY' ? 'PREPARING' : 'READY';
    await apiFetch(`/api/orders/${orderId}/items/${itemId}`, {
      method: 'PATCH',
      body: JSON.stringify({ prep_status: next }),
    });
    await qc.invalidateQueries({ queryKey: ['kitchen-orders'] });
  }

  const allOrders = ordersQ.data || [];
  const counts = {
    ALL: allOrders.filter((o) => !['SERVED', 'CANCELLED', 'REJECTED'].includes(o.status)).length,
    NEW: allOrders.filter((o) => o.status === 'NEW').length,
    PREPARING: allOrders.filter((o) => o.status === 'ACCEPTED' || o.status === 'PREPARING').length,
    READY: allOrders.filter((o) => o.status === 'READY').length,
    DELAYED: allOrders.filter((o) => o.is_delayed).length,
    COMPLETED: allOrders.filter((o) => ['SERVED', 'CANCELLED', 'REJECTED'].includes(o.status)).length,
  };

  return (
    <div className="min-h-dvh flex flex-col bg-[var(--bg-page)]">
      <AppTopBar
        title="Kitchen Display System (KDS)"
        subtitle={`Real-time WS: ${kdsWs.status} · Active Tickets: ${counts.ALL}`}
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 py-4 space-y-4">
        {/* Section Tabs & Actions */}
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

        {kdsWs.status !== 'connected' && (
          <div role="alert" className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2 text-xs text-amber-800 dark:text-amber-200 flex items-center gap-2">
            <AlertCircle className="w-4 h-4" aria-hidden="true" />
            WebSocket reconnecting ({kdsWs.status}). Use Refresh if offline temporarily.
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
                  onClick={async () => {
                    await apiFetch(`/api/menu/items/${m.id}`, {
                      method: 'PATCH',
                      body: JSON.stringify({ available: !m.available }),
                    });
                    qc.invalidateQueries({ queryKey: ['menu'] });
                  }}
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

        {/* Kitchen Order Tickets Grid */}
        {filtered.length === 0 ? (
          <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-12 text-center text-sm text-[var(--text-muted)]">
            No kitchen tickets in {section}.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {filtered.map((order) => {
              const elapsedMin = Math.max(
                0,
                Math.floor((nowTick - new Date(order.created_at).getTime()) / 60000)
              );
              return (
                <article
                  key={order.id}
                  className={`rounded-2xl border-2 bg-[var(--bg-surface)] p-4 flex flex-col justify-between gap-3 shadow-xs ${
                    order.is_delayed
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
                        <div className="flex items-center gap-2">
                          <span className="text-lg font-bold">Table {order.table_number}</span>
                          <span className="px-2 py-0.5 rounded bg-[var(--bg-secondary)] text-xs font-mono">
                            {order.ticket_number}
                          </span>
                        </div>
                        <div className="text-xs text-[var(--text-muted)] mt-0.5">
                          {order.order_number} · Round {order.round_number} · {order.waiter_name}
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
                        <div className="text-xs text-[var(--text-muted)] mt-1 inline-flex items-center gap-1 justify-end w-full">
                          <Clock className="w-3 h-3" aria-hidden="true" /> {elapsedMin}m elapsed
                        </div>
                      </div>
                    </div>

                    <ul className="list-none p-0 m-0 space-y-2">
                      {order.items.map((it) => (
                        <li
                          key={it.id}
                          className="p-2.5 rounded-xl bg-[var(--bg-secondary)] flex items-start justify-between gap-2"
                        >
                          <div>
                            <div className="font-semibold text-sm">
                              {it.quantity} × {it.item_name}
                            </div>
                            {it.notes && <div className="text-sm font-semibold text-amber-700 dark:text-amber-300">{it.notes}</div>}
                            {it.customizations.length > 0 && (
                              <div className="text-xs font-medium text-amber-700 dark:text-amber-300 mt-0.5">
                                {it.customizations.join(' · ')}
                              </div>
                            )}
                          </div>
                          {!['SERVED', 'CANCELLED', 'REJECTED'].includes(order.status) && it.id && (
                            <button
                              type="button"
                              onClick={() => toggleItemPrep(order.id, it.id!, it.prep_status || 'NEW')}
                              className={`px-2 py-1 rounded-lg text-[11px] font-semibold shrink-0 ${
                                it.prep_status === 'READY'
                                  ? 'bg-emerald-600 text-white'
                                  : 'border border-[var(--border-subtle)] bg-[var(--bg-surface)]'
                              }`}
                            >
                              {it.prep_status === 'READY' ? 'Item Ready ✓' : 'Mark Item Ready'}
                            </button>
                          )}
                        </li>
                      ))}
                    </ul>

                    {order.special_instructions && (
                      <div className="text-xs p-2 rounded-lg bg-amber-500/10 border border-amber-500/30">
                        Note: {order.special_instructions}
                      </div>
                    )}
                  </div>

                  <div className="pt-2 border-t border-[var(--border-subtle)] space-y-2">
                    <div className="flex flex-wrap gap-2">
                      {order.status === 'NEW' && (
                        <>
                          <button
                            type="button"
                            onClick={() => transitionOrder(order.id, 'ACCEPTED')}
                            className="flex-1 py-2.5 px-3 rounded-xl bg-[#0F766E] text-white text-xs font-semibold"
                          >
                            Accept Ticket
                          </button>
                          <button
                            type="button"
                            onClick={() => transitionOrder(order.id, 'REJECTED')}
                            className="py-2.5 px-3 rounded-xl border border-red-500/40 text-red-600 text-xs font-medium"
                          >
                            Reject
                          </button>
                        </>
                      )}
                      {order.status === 'ACCEPTED' && (
                        <button
                          type="button"
                          onClick={() => transitionOrder(order.id, 'PREPARING')}
                          className="flex-1 py-2.5 px-3 rounded-xl bg-amber-600 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5"
                        >
                          <Flame className="w-4 h-4" aria-hidden="true" /> Start Preparing
                        </button>
                      )}
                      {order.status === 'PREPARING' && (
                        <button
                          type="button"
                          onClick={() => transitionOrder(order.id, 'READY')}
                          className="flex-1 py-2.5 px-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5"
                        >
                          <CheckCircle2 className="w-4 h-4" aria-hidden="true" /> Mark Order READY
                        </button>
                      )}
                      {order.status === 'READY' && (
                        <button
                          type="button"
                          onClick={() => transitionOrder(order.id, 'SERVED')}
                          className="flex-1 py-2.5 px-3 rounded-xl bg-[#16191D] text-white text-xs font-semibold"
                        >
                          Mark Served
                        </button>
                      )}
                    </div>

                    <div className="flex items-center justify-between text-xs">
                      <button
                        type="button"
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
              <div>Waiter: {printOrder.waiter_name}</div>
            </div>
            <div className="space-y-1">
              {printOrder.items.map((it) => (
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
