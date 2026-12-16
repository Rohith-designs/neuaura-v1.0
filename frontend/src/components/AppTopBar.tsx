import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  ChefHat,
  Cpu,
  CreditCard,
  LogOut,
  Shield,
  Smartphone,
} from 'lucide-react';
import { useAuthStore } from '../stores/authStore';

export function AppTopBar({ title, subtitle }: { title: string; subtitle?: string }) {
  const { user, mode, logout } = useAuthStore();
  const location = useLocation();
  const navigate = useNavigate();

  const navItems = [
    { path: '/waiter', label: 'Waiter', Icon: Smartphone, roles: ['waiter', 'restaurant_manager', 'restaurant_owner', 'platform_admin'] },
    { path: '/kitchen', label: 'Kitchen', Icon: ChefHat, roles: ['kitchen_staff', 'restaurant_manager', 'restaurant_owner', 'platform_admin'] },
    { path: '/cashier', label: 'Cashier', Icon: CreditCard, roles: ['cashier', 'restaurant_manager', 'restaurant_owner', 'platform_admin'] },
    { path: '/simulator', label: 'Simulator', Icon: Cpu, roles: ['waiter', 'kitchen_staff', 'cashier', 'restaurant_manager', 'restaurant_owner', 'platform_admin'] },
    { path: '/management', label: 'Manage', Icon: BarChart3, roles: ['restaurant_manager', 'restaurant_owner', 'platform_admin'] },
    { path: '/admin', label: 'Admin', Icon: Shield, roles: ['platform_admin', 'restaurant_owner', 'restaurant_manager'] },
  ].filter((item) => !user || item.roles.includes(user.role));

  return (
    <header className="sticky top-0 z-30 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/95 backdrop-blur">
      <div className="max-w-7xl mx-auto px-4 h-14 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 shrink-0">
          <Link to="/" className="flex items-center gap-2 shrink-0 no-underline text-[var(--text-primary)]">
            <span className="w-8 h-8 rounded-lg bg-[#16191D] text-[#14B8A6] inline-flex items-center justify-center font-bold text-sm tracking-tight shrink-0">
              NA
            </span>
            <span className="font-semibold text-sm hidden sm:inline whitespace-nowrap">NEUAURA</span>
          </Link>
          <span className="text-[var(--border-subtle)] hidden sm:inline">/</span>
          <div className="min-w-0 max-w-[180px] xl:max-w-[260px]">
            <div className="font-semibold text-sm truncate text-[var(--text-primary)]">{title}</div>
            {subtitle && <div className="text-[11px] text-[var(--text-muted)] truncate">{subtitle}</div>}
          </div>
        </div>

        <nav aria-label="Workspace applications" className="hidden lg:flex items-center gap-1 shrink-0">
          {navItems.map(({ path, label, Icon }) => {
            const active = location.pathname.startsWith(path);
            return (
              <Link
                key={path}
                to={path}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium no-underline whitespace-nowrap shrink-0 transition ${
                  active
                    ? 'bg-[#0F766E] text-white'
                    : 'text-[var(--text-muted)] hover:bg-[var(--bg-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                <Icon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span>{label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="flex items-center gap-2 shrink-0">
          <span
            className={`hidden xl:inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium whitespace-nowrap ${
              mode === 'demo'
                ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                : 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
            }`}
          >
            <Activity className="w-3 h-3" aria-hidden="true" />
            {mode === 'demo' ? 'DEMO MODE' : 'CONNECTED'}
          </span>
          {user && (
            <div className="hidden 2xl:flex items-center gap-2 text-xs text-[var(--text-muted)] whitespace-nowrap">
              <span className="font-medium text-[var(--text-primary)]">{user.full_name}</span>
              <span className="px-1.5 py-0.5 rounded bg-[var(--bg-secondary)] text-[10px] uppercase">
                {user.role.replace('_', ' ')}
              </span>
            </div>
          )}
          {user && (
            <button
              type="button"
              onClick={() => {
                logout();
                navigate('/');
              }}
              aria-label="Log out"
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-[var(--border-subtle)] text-xs font-medium hover:bg-[var(--bg-secondary)]"
            >
              <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Logout</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
