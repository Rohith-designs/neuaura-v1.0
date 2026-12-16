import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, RefreshCw, ShieldAlert, Trash2 } from 'lucide-react';
import { apiFetch } from '../services/api';
import { AppTopBar } from '../components/AppTopBar';

export function AdminApp() {
  const qc = useQueryClient();
  const [msg, setMsg] = useState<string | null>(null);

  const healthQ = useQuery({ queryKey: ['health'], queryFn: () => apiFetch('/api/health') });
  const auditQ = useQuery({ queryKey: ['audit-logs'], queryFn: () => apiFetch<any[]>('/api/audit-logs?limit=100') });

  async function resetDemoTransactions() {
    await apiFetch('/api/admin/demo/reset-transactions', { method: 'POST' });
    setMsg('All demo transactional records cleared. Master menu, staff, tables, and wearables preserved.');
    qc.invalidateQueries();
  }

  return (
    <div className="min-h-dvh flex flex-col bg-[var(--bg-page)]">
      <AppTopBar title="Platform Administration" subtitle="Integrations, Health & Audit Logs" />
      <main className="flex-1 max-w-6xl w-full mx-auto px-4 py-6 space-y-6">
        {msg && (
          <div role="status" className="p-3 rounded-xl border border-emerald-500/40 bg-emerald-500/10 text-sm">
            {msg}
          </div>
        )}

        <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
            <div className="text-xs text-[var(--text-muted)]">Operating Mode</div>
            <div className="text-xl font-bold mt-1 uppercase">{healthQ.data?.mode || 'demo'}</div>
            <div className="text-xs text-[var(--text-muted)] mt-1">
              {healthQ.data?.currency} · {healthQ.data?.timezone}
            </div>
          </div>
          <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
            <div className="text-xs text-[var(--text-muted)]">Configured Providers</div>
            <div className="text-xs mt-2 space-y-1">
              <div>DB: <strong>{healthQ.data?.integrations?.database}</strong></div>
              <div>Speech: <strong>{healthQ.data?.integrations?.speech}</strong></div>
              <div>LLM: <strong>{healthQ.data?.integrations?.llm}</strong></div>
              <div>POS / Pay: <strong>{healthQ.data?.integrations?.pos} / {healthQ.data?.integrations?.payment}</strong></div>
            </div>
          </div>
          <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 flex flex-col justify-between">
            <div>
              <div className="text-xs font-semibold flex items-center gap-1.5 text-amber-600">
                <ShieldAlert className="w-4 h-4" aria-hidden="true" /> Demo Isolation Control
              </div>
              <p className="text-xs text-[var(--text-muted)] mt-1">
                Reset orders, bills, payments, sessions & feedback before running a clean isolated acceptance walkthrough.
              </p>
            </div>
            <button
              type="button"
              onClick={resetDemoTransactions}
              className="mt-3 px-3 py-2 rounded-xl border border-red-500/40 text-red-600 text-xs font-semibold inline-flex items-center justify-center gap-1.5"
            >
              <Trash2 className="w-3.5 h-3.5" aria-hidden="true" /> Reset Demo Transactions
            </button>
          </div>
        </section>

        <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h1 className="text-base font-semibold m-0 flex items-center gap-2">
              <Activity className="w-4 h-4 text-[#0F766E]" aria-hidden="true" /> Security & Operational Audit Logs
            </h1>
            <button
              type="button"
              onClick={() => qc.invalidateQueries({ queryKey: ['audit-logs'] })}
              className="px-2.5 py-1 rounded-lg border border-[var(--border-subtle)] text-xs inline-flex items-center gap-1"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" /> Refresh
            </button>
          </div>
          <div className="table-wrapper max-h-96">
            <table>
              <thead>
                <tr className="text-xs text-[var(--text-muted)]">
                  <th scope="col" className="p-2.5">Timestamp</th>
                  <th scope="col" className="p-2.5">Action</th>
                  <th scope="col" className="p-2.5">Actor Role</th>
                  <th scope="col" className="p-2.5">Resource</th>
                  <th scope="col" className="p-2.5">Details</th>
                </tr>
              </thead>
              <tbody className="text-xs divide-y divide-[var(--border-subtle)]">
                {(auditQ.data || []).map((l) => (
                  <tr key={l.id}>
                    <td className="p-2.5 whitespace-nowrap">{new Date(l.created_at).toLocaleString('en-IN')}</td>
                    <td className="p-2.5 font-mono font-semibold">{l.action}</td>
                    <td className="p-2.5">{l.actor_role}</td>
                    <td className="p-2.5">{l.resource_type}</td>
                    <td className="p-2.5 font-mono text-[11px] text-[var(--text-muted)]">{JSON.stringify(l.details)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </main>
    </div>
  );
}
