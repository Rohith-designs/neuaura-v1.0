import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  ChefHat,
  Cpu,
  CreditCard,
  Lock,
  Shield,
  Smartphone,
  Store,
  UserCheck,
} from 'lucide-react';
import { apiFetch } from '../services/api';
import { useAuthStore } from '../stores/authStore';
import { ThemeToggle } from '../components/ThemeToggle';
import type { UserRole } from '../types';

const ROLE_ROUTE: Record<UserRole, string> = {
  platform_admin: '/admin',
  restaurant_owner: '/management',
  restaurant_manager: '/management',
  waiter: '/waiter',
  kitchen_staff: '/kitchen',
  cashier: '/cashier',
  customer_feedback: '/',
};

const ROLE_META: Record<string, { label: string; desc: string; Icon: typeof Smartphone }> = {
  waiter: { label: 'Waiter App', desc: 'Table sessions, wearable voice capture & order review', Icon: Smartphone },
  kitchen_staff: { label: 'Kitchen Display (KDS)', desc: 'Real-time order tickets & prep lifecycle', Icon: ChefHat },
  cashier: { label: 'Cashier & Billing', desc: 'Bill generation, split payments & session closure', Icon: CreditCard },
  restaurant_manager: { label: 'Restaurant Manager', desc: 'Menu, staff, devices & live analytics', Icon: Store },
  restaurant_owner: { label: 'Restaurant Owner', desc: 'Onboarding, outlets, insights & reports', Icon: UserCheck },
  platform_admin: { label: 'Platform Admin', desc: 'System health, integrations & audit logs', Icon: Shield },
};

export function LoginPage() {
  const navigate = useNavigate();
  const setSession = useAuthStore((s) => s.setSession);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const healthQ = useQuery({
    queryKey: ['health'],
    queryFn: () => apiFetch('/api/health'),
  });

  const demoQ = useQuery({
    queryKey: ['demo-accounts'],
    queryFn: () => apiFetch<{ enabled: boolean; accounts: any[] }>('/api/auth/demo-accounts'),
  });

  async function handleLogin(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await apiFetch('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username, password }),
      });
      setSession(res.access_token, res.user, res.mode);
      navigate(ROLE_ROUTE[res.user.role as UserRole] || '/management');
    } catch (err: any) {
      setError(err.message || 'Login failed');
    } finally {
      setLoading(false);
    }
  }

  async function handleDemoLogin(accountUsername: string, role: UserRole) {
    setError(null);
    setLoading(true);
    try {
      const res = await apiFetch('/api/auth/demo-login', {
        method: 'POST',
        body: JSON.stringify({ username: accountUsername }),
      });
      setSession(res.access_token, res.user, res.mode);
      navigate(ROLE_ROUTE[role] || '/management');
    } catch (err: any) {
      setError(err.message || 'Demo login failed');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-dvh flex flex-col bg-[var(--bg-page)]">
      <header className="border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]">
        <div className="max-w-6xl mx-auto px-4 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-[#16191D] text-[#14B8A6] flex items-center justify-center font-bold">
              NA
            </div>
            <div>
              <div className="font-bold text-base tracking-tight">NEUAURA V1.0</div>
              <div className="text-xs text-[var(--text-muted)]">Every conversation. Connected.</div>
            </div>
          </div>
          <div className="flex items-center gap-3">
            {healthQ.data && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
                <Activity className="w-3.5 h-3.5" aria-hidden="true" />
                {healthQ.data.mode === 'demo' ? 'Local Demo Mode' : 'Connected Mode'} · {healthQ.data.currency}
              </span>
            )}
            <ThemeToggle compact />
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-6xl w-full mx-auto px-4 py-8 grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        {/* Left: Staff Credential Login */}
        <section className="lg:col-span-5 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 shadow-xs">
          <div className="flex items-center gap-2 mb-1">
            <Lock className="w-4 h-4 text-[#0F766E]" aria-hidden="true" />
            <h1 className="text-xl font-semibold m-0">Staff Sign In</h1>
          </div>
          <p className="text-sm text-[var(--text-muted)] mb-5">
            NEUAURA Demo Restaurant · Hyderabad ({healthQ.data?.timezone || 'Asia/Kolkata'})
          </p>

          {error && (
            <div role="alert" className="mb-4 rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-sm text-red-600 dark:text-red-400">
              {error}
            </div>
          )}

          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label htmlFor="login-username" className="block text-sm font-medium mb-1">
                Username
              </label>
              <input
                id="login-username"
                type="text"
                autoComplete="username"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="e.g. waiter, kitchen, cashier, manager"
                className="w-full px-3 py-2.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
              />
            </div>

            <div>
              <label htmlFor="login-password" className="block text-sm font-medium mb-1">
                Password
              </label>
              <input
                id="login-password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter staff password"
                className="w-full px-3 py-2.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 px-4 rounded-lg bg-[#0F766E] hover:bg-[#0d655e] text-white font-medium text-sm transition disabled:opacity-60"
            >
              {loading ? 'Signing in…' : 'Sign In'}
            </button>
          </form>

          <div className="mt-6 pt-5 border-t border-[var(--border-subtle)]">
            <div className="flex items-center justify-between gap-3">
              <div>
                <div className="text-sm font-medium">NEUAURA One Wearable Simulator</div>
                <div className="text-xs text-[var(--text-muted)]">Test virtual badge, LEDs, vibration & microphone DSP</div>
              </div>
              <button
                type="button"
                onClick={async () => {
                  if (!useAuthStore.getState().token && demoQ.data?.enabled) {
                    await handleDemoLogin('waiter', 'waiter');
                    navigate('/simulator');
                  } else {
                    navigate('/simulator');
                  }
                }}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] hover:border-[#14B8A6] text-xs font-medium shrink-0"
              >
                <Cpu className="w-4 h-4 text-[#0F766E]" aria-hidden="true" />
                Open Simulator
              </button>
            </div>
          </div>
        </section>

        {/* Right: Development Demo Role Selector */}
        <section className="lg:col-span-7 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 shadow-xs">
          <div className="flex items-center justify-between gap-4 mb-4">
            <div>
              <h2 className="text-lg font-semibold m-0">Development Role Selector</h2>
              <p className="text-xs text-[var(--text-muted)] mt-0.5">
                Instant local demo authentication to evaluate each interconnected NEUAURA application.
              </p>
            </div>
            <span className="px-2 py-1 rounded-md bg-[var(--bg-secondary)] text-[11px] font-medium text-[var(--text-muted)]">
              Demo Mode Only
            </span>
          </div>

          {demoQ.isLoading && <div className="text-sm text-[var(--text-muted)] py-8">Loading demo accounts…</div>}
          {demoQ.data && !demoQ.data.enabled && (
            <div className="text-sm text-[var(--text-muted)] py-6">
              Demo quick-login is disabled in Connected Mode. Please sign in with staff credentials.
            </div>
          )}

          {demoQ.data?.enabled && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {demoQ.data.accounts.map((acc) => {
                const meta = ROLE_META[acc.role] || ROLE_META.waiter;
                const Icon = meta.Icon;
                return (
                  <button
                    key={acc.username}
                    type="button"
                    disabled={loading}
                    onClick={() => handleDemoLogin(acc.username, acc.role)}
                    className="text-left p-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] hover:border-[#14B8A6] hover:bg-[var(--bg-secondary)]/60 transition flex items-start gap-3"
                  >
                    <div className="w-10 h-10 rounded-lg bg-[#0F766E]/12 text-[#0F766E] dark:text-[#14B8A6] flex items-center justify-center shrink-0">
                      <Icon className="w-5 h-5" aria-hidden="true" />
                    </div>
                    <div className="min-w-0">
                      <div className="font-semibold text-sm text-[var(--text-primary)]">{acc.full_name}</div>
                      <div className="text-xs font-medium text-[#0F766E] dark:text-[#14B8A6]">{meta.label}</div>
                      <div className="text-[11px] text-[var(--text-muted)] mt-1 leading-snug">{meta.desc}</div>
                      <div className="text-[10px] font-mono text-[var(--text-muted)] mt-1.5">@{acc.username}</div>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
