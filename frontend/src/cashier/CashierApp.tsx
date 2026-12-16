import { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Download, IndianRupee, Receipt, RefreshCw, ShieldCheck } from 'lucide-react';
import { apiFetch, downloadProtectedFile } from '../services/api';
import { useWebSocketChannel } from '../hooks/useWebSocket';
import { AppTopBar } from '../components/AppTopBar';
import { formatINR, type Bill, type TableInfo } from '../types';

export function CashierApp() {
  const qc = useQueryClient();
  const [selectedSessionId, setSelectedSessionId] = useState<string>('');
  const [splitCount, setSplitCount] = useState(1);
  const [payMethod, setPayMethod] = useState<'UPI' | 'CASH' | 'CARD'>('UPI');
  const [payAmountRupees, setPayAmountRupees] = useState('');
  const [simOutcome, setSimOutcome] = useState<'SUCCEEDED' | 'PENDING' | 'FAILED' | 'TIMEOUT'>('SUCCEEDED');
  const [banner, setBanner] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const tablesQ = useQuery({ queryKey: ['tables'], queryFn: () => apiFetch<TableInfo[]>('/api/tables') });
  const billsQ = useQuery({ queryKey: ['bills'], queryFn: () => apiFetch<Bill[]>('/api/bills') });
  const posQ = useQuery({ queryKey: ['pos-status'], queryFn: () => apiFetch<any>('/api/pos/status') });

  useWebSocketChannel('management', () => {
    qc.invalidateQueries({ queryKey: ['tables'] });
    qc.invalidateQueries({ queryKey: ['bills'] });
  });

  const activeTables = useMemo(
    () => (tablesQ.data || []).filter((t) => Boolean(t.active_session)),
    [tablesQ.data]
  );

  const selectedBill = useMemo(() => {
    const bills = billsQ.data || [];
    if (selectedSessionId) {
      return bills.find((b) => b.session_id === selectedSessionId) || null;
    }
    return bills.find((b) => b.status !== 'PAID') || bills[0] || null;
  }, [billsQ.data, selectedSessionId]);

  async function handleGenerateBill(sessionId: string) {
    try {
      const bill = await apiFetch<Bill>('/api/bills/generate', {
        method: 'POST',
        body: JSON.stringify({ session_id: sessionId, split_count: splitCount }),
      });
      setSelectedSessionId(sessionId);
      setPayAmountRupees(String(bill.remaining_paise / 100));
      await qc.invalidateQueries({ queryKey: ['bills'] });
      await qc.invalidateQueries({ queryKey: ['tables'] });
      setBanner({ type: 'success', text: `Generated ${bill.bill_number} for ${formatINR(bill.total_paise)}.` });
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    }
  }

  async function handleRecordPayment() {
    if (!selectedBill) return;
    const rupees = parseFloat(payAmountRupees);
    if (!Number.isFinite(rupees) || rupees <= 0) {
      setBanner({ type: 'error', text: 'Enter a valid payment amount in INR.' });
      return;
    }
    const amountPaise = Math.round(rupees * 100);
    try {
      const res = await apiFetch('/api/payments', {
        method: 'POST',
        body: JSON.stringify({
          bill_id: selectedBill.id,
          method: payMethod,
          amount_paise: amountPaise,
          idempotency_key: `cashier-${selectedBill.id}-${payMethod}-${amountPaise}-${Date.now()}`,
          simulate_outcome: simOutcome,
        }),
      });
      await qc.invalidateQueries({ queryKey: ['bills'] });
      await qc.invalidateQueries({ queryKey: ['tables'] });
      await qc.invalidateQueries({ queryKey: ['pos-status'] });
      setPayAmountRupees(String(res.bill.remaining_paise / 100));
      setBanner({
        type: 'success',
        text: `${payMethod} payment (${formatINR(amountPaise)}) recorded as ${res.status}${
          res.is_simulated ? ' [SIMULATED]' : ''
        }. Remaining: ${formatINR(res.bill.remaining_paise)}`,
      });
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    }
  }

  async function handleCloseSession(sessionId: string) {
    try {
      await apiFetch(`/api/sessions/${sessionId}/close`, { method: 'POST' });
      await qc.invalidateQueries({ queryKey: ['tables'] });
      await qc.invalidateQueries({ queryKey: ['bills'] });
      setBanner({ type: 'success', text: 'Table session reconciled and closed!' });
    } catch (err: any) {
      setBanner({ type: 'error', text: err.message });
    }
  }

  return (
    <div className="min-h-dvh flex flex-col bg-[var(--bg-page)]">
      <AppTopBar
        title="Cashier & POS Billing"
        subtitle={`POS Provider: ${posQ.data?.provider || 'simulator'} (${posQ.data?.connection_status || 'SIMULATED_CONNECTED'})`}
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 py-5 space-y-4">
        {banner && (
          <div
            role="status"
            className={`rounded-xl px-4 py-2.5 text-sm border flex justify-between items-center ${
              banner.type === 'error'
                ? 'border-red-500/40 bg-red-500/10 text-red-700 dark:text-red-300'
                : 'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
            }`}
          >
            <span>{banner.text}</span>
            <button type="button" onClick={() => setBanner(null)} className="text-xs underline">
              Dismiss
            </button>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Left: Active Tables & Bills */}
          <section className="lg:col-span-5 space-y-4">
            <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h1 className="text-base font-semibold m-0">Active Table Sessions</h1>
                <button
                  type="button"
                  onClick={() => {
                    qc.invalidateQueries({ queryKey: ['tables'] });
                    qc.invalidateQueries({ queryKey: ['bills'] });
                  }}
                  className="px-2.5 py-1 rounded-lg border border-[var(--border-subtle)] text-xs inline-flex items-center gap-1"
                >
                  <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" /> Sync
                </button>
              </div>
              {activeTables.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)]">No active occupied tables right now.</p>
              ) : (
                <div className="space-y-2">
                  {activeTables.map((t) => (
                    <div
                      key={t.id}
                      className="p-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] flex items-center justify-between gap-2"
                    >
                      <div>
                        <div className="font-semibold text-sm">
                          Table {t.table_number} <span className="text-xs font-normal text-[var(--text-muted)]">({t.status})</span>
                        </div>
                        <div className="text-xs text-[var(--text-muted)]">
                          {t.active_session?.active_order_count} order(s) · Running: {formatINR(t.active_session?.current_bill_paise || 0)}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => t.active_session && handleGenerateBill(t.active_session.id)}
                        className="px-3 py-1.5 rounded-lg bg-[#0F766E] text-white text-xs font-medium shrink-0"
                      >
                        Generate / Refresh Bill
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2.5">
              <h2 className="text-sm font-semibold m-0">Recent Bills</h2>
              {(billsQ.data || []).length === 0 ? (
                <p className="text-xs text-[var(--text-muted)]">No bills generated yet.</p>
              ) : (
                (billsQ.data || []).map((b) => (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => {
                      setSelectedSessionId(b.session_id);
                      setPayAmountRupees(String(b.remaining_paise / 100));
                    }}
                    className={`w-full text-left p-3 rounded-xl border transition flex items-center justify-between ${
                      selectedBill?.id === b.id
                        ? 'border-[#14B8A6] bg-[#14B8A6]/10'
                        : 'border-[var(--border-subtle)] bg-[var(--bg-page)]'
                    }`}
                  >
                    <div>
                      <div className="font-semibold text-sm">{b.bill_number} · Table {b.table_number}</div>
                      <div className="text-xs text-[var(--text-muted)]">
                        Total {formatINR(b.total_paise)} · Remaining {formatINR(b.remaining_paise)}
                      </div>
                    </div>
                    <span className="text-[11px] px-2 py-0.5 rounded-full bg-[var(--bg-secondary)] font-semibold">
                      {b.status}
                    </span>
                  </button>
                ))
              )}
            </div>
          </section>

          {/* Right: Itemized Bill, Split Payments & Reconciliation */}
          <section className="lg:col-span-7 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
            {!selectedBill ? (
              <div className="py-16 text-center text-sm text-[var(--text-muted)]">
                Select an active table or bill on the left to review itemized charges and process split payments.
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <Receipt className="w-5 h-5 text-[#0F766E]" aria-hidden="true" />
                      <h2 className="text-lg font-bold m-0">{selectedBill.bill_number}</h2>
                      <span className="text-xs px-2 py-0.5 rounded-full bg-[var(--bg-secondary)] font-semibold">
                        {selectedBill.status}
                      </span>
                    </div>
                    <p className="text-xs text-[var(--text-muted)] mt-0.5">
                      Table {selectedBill.table_number} · Split count: {selectedBill.split_count}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => downloadProtectedFile(`/api/bills/${selectedBill.id}/receipt.pdf`, `${selectedBill.bill_number}.pdf`)}
                      className="px-3 py-1.5 rounded-lg border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center gap-1.5"
                    >
                      <Download className="w-3.5 h-3.5" aria-hidden="true" /> PDF Receipt
                    </button>
                    {selectedBill.remaining_paise === 0 && (
                      <button
                        type="button"
                        onClick={() => handleCloseSession(selectedBill.session_id)}
                        className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold inline-flex items-center gap-1.5"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" /> Close Session
                      </button>
                    )}
                  </div>
                </div>

                {/* Itemized Lines */}
                <div className="table-wrapper">
                  <table>
                    <thead>
                      <tr className="text-xs text-[var(--text-muted)]">
                        <th scope="col" className="p-2.5">Item</th>
                        <th scope="col" className="p-2.5">Qty</th>
                        <th scope="col" className="p-2.5">Rate</th>
                        <th scope="col" className="p-2.5 text-right">Amount</th>
                      </tr>
                    </thead>
                    <tbody className="text-sm divide-y divide-[var(--border-subtle)]">
                      {selectedBill.items.map((it) => (
                        <tr key={it.id}>
                          <td className="p-2.5">
                            <div className="font-medium">{it.item_name}</div>
                            {it.customizations.length > 0 && (
                              <div className="text-xs text-[var(--text-muted)]">{it.customizations.join(', ')}</div>
                            )}
                          </td>
                          <td className="p-2.5">{it.quantity}</td>
                          <td className="p-2.5">{formatINR(it.unit_price_paise)}</td>
                          <td className="p-2.5 text-right font-medium">{formatINR(it.line_total_paise)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Totals */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 p-3.5 rounded-xl bg-[var(--bg-secondary)] text-xs">
                  <div>
                    <div className="text-[var(--text-muted)]">Subtotal</div>
                    <div className="text-base font-bold">{formatINR(selectedBill.subtotal_paise)}</div>
                  </div>
                  <div>
                    <div className="text-[var(--text-muted)]">Taxes & Discount</div>
                    <div className="text-base font-bold">
                      {formatINR(selectedBill.cgst_paise + selectedBill.sgst_paise - selectedBill.discount_paise)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[var(--text-muted)]">Paid</div>
                    <div className="text-base font-bold text-emerald-600">{formatINR(selectedBill.paid_paise)}</div>
                  </div>
                  <div>
                    <div className="text-[var(--text-muted)]">Remaining Balance</div>
                    <div className="text-base font-bold text-[#0F766E] dark:text-[#14B8A6]">
                      {formatINR(selectedBill.remaining_paise)}
                    </div>
                  </div>
                </div>

                {/* Payment Form (Supports Split Payments) */}
                {selectedBill.remaining_paise > 0 && (
                  <div className="p-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="text-sm font-semibold m-0 flex items-center gap-1.5">
                        <IndianRupee className="w-4 h-4 text-[#0F766E]" aria-hidden="true" /> Collect / Split Payment
                      </h3>
                      <span className="text-[11px] px-2 py-0.5 rounded bg-amber-500/15 text-amber-700 dark:text-amber-300">
                        Simulated POS / Payment Mode
                      </span>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                      <div>
                        <label htmlFor="pay-method" className="block text-xs font-medium mb-1">Method</label>
                        <select
                          id="pay-method"
                          value={payMethod}
                          onChange={(e) => setPayMethod(e.target.value as any)}
                          className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-sm"
                        >
                          <option value="UPI">UPI</option>
                          <option value="CASH">Cash</option>
                          <option value="CARD">Card</option>
                        </select>
                      </div>
                      <div>
                        <label htmlFor="pay-amount" className="block text-xs font-medium mb-1">Amount (INR ₹)</label>
                        <input
                          id="pay-amount"
                          type="number"
                          min="1"
                          step="1"
                          value={payAmountRupees}
                          onChange={(e) => setPayAmountRupees(e.target.value)}
                          className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-sm"
                        />
                      </div>
                      <div>
                        <label htmlFor="sim-outcome" className="block text-xs font-medium mb-1">Simulated Gateway</label>
                        <select
                          id="sim-outcome"
                          value={simOutcome}
                          onChange={(e) => setSimOutcome(e.target.value as any)}
                          className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-sm"
                        >
                          <option value="SUCCEEDED">Succeeded</option>
                          <option value="PENDING">Pending Verification</option>
                          <option value="FAILED">Failed</option>
                          <option value="TIMEOUT">Timeout</option>
                        </select>
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={handleRecordPayment}
                        className="px-4 py-2.5 rounded-xl bg-[#0F766E] hover:bg-[#0d655e] text-white text-sm font-semibold"
                      >
                        Process {payMethod} Payment
                      </button>
                      <button
                        type="button"
                        onClick={() => setPayAmountRupees(String(selectedBill.remaining_paise / 100))}
                        className="px-3 py-2.5 rounded-xl border border-[var(--border-subtle)] text-xs font-medium"
                      >
                        Fill Remaining ({formatINR(selectedBill.remaining_paise)})
                      </button>
                    </div>
                  </div>
                )}

                {/* Payment History */}
                <div className="space-y-2">
                  <h3 className="text-sm font-semibold m-0">Payment Transactions</h3>
                  {selectedBill.payments.length === 0 ? (
                    <p className="text-xs text-[var(--text-muted)]">No payments recorded yet.</p>
                  ) : (
                    selectedBill.payments.map((p) => (
                      <div key={p.id} className="p-2.5 rounded-xl bg-[var(--bg-secondary)] flex items-center justify-between text-xs">
                        <div>
                          <span className="font-semibold">{p.payment_reference}</span> · {p.method} ·{' '}
                          <span className="font-bold">{formatINR(p.amount_paise)}</span>{' '}
                          {p.is_simulated && <span className="text-[10px] text-amber-600">(SIMULATED)</span>}
                        </div>
                        <div className="flex items-center gap-2">
                          <span
                            className={`px-2 py-0.5 rounded-full font-semibold ${
                              p.status === 'SUCCEEDED'
                                ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                                : p.status === 'PENDING'
                                  ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                                  : 'bg-red-500/15 text-red-700 dark:text-red-300'
                            }`}
                          >
                            {p.status}
                          </span>
                          {p.status === 'PENDING' && (
                            <button
                              type="button"
                              onClick={async () => {
                                await apiFetch('/api/payments/verify', {
                                  method: 'POST',
                                  body: JSON.stringify({ payment_id: p.id, outcome: 'SUCCEEDED' }),
                                });
                                qc.invalidateQueries({ queryKey: ['bills'] });
                              }}
                              className="px-2 py-1 rounded bg-[#0F766E] text-white inline-flex items-center gap-1"
                            >
                              <ShieldCheck className="w-3 h-3" aria-hidden="true" /> Verify
                            </button>
                          )}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </>
            )}
          </section>
        </div>
      </main>
    </div>
  );
}
