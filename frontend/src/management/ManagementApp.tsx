import { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  BarChart3,
  Bot,
  ChefHat,
  ClipboardList,
  Cpu,
  CreditCard,
  Download,
  FileText,
  LayoutDashboard,
  Menu,
  MessageSquareHeart,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Receipt,
  Settings,
  SmilePlus,
  Store,
  Upload,
  Users,
  UtensilsCrossed,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiFetch, downloadProtectedFile } from '../services/api';
import { useWebSocketChannel } from '../hooks/useWebSocket';
import { AppTopBar } from '../components/AppTopBar';
import { ModalDialog } from '../components/ModalDialog';
import { ThemeToggle } from '../components/ThemeToggle';
import { formatISTTime } from '../utils/time';
import { formatINR, type Bill, type MenuItem, type Order, type TableInfo, type WearableDevice } from '../types';

type MgmtSection =
  | 'overview'
  | 'live_ops'
  | 'orders'
  | 'tables'
  | 'menu'
  | 'employees'
  | 'devices'
  | 'kitchen_perf'
  | 'billing'
  | 'payments'
  | 'feedback'
  | 'sentiment'
  | 'analytics'
  | 'ai_insights'
  | 'reports'
  | 'onboarding'
  | 'settings';

const SIDEBAR_ITEMS: { id: MgmtSection; label: string; Icon: typeof LayoutDashboard }[] = [
  { id: 'overview', label: 'Overview', Icon: LayoutDashboard },
  { id: 'live_ops', label: 'Live Operations', Icon: Activity },
  { id: 'orders', label: 'Orders', Icon: ClipboardList },
  { id: 'tables', label: 'Tables', Icon: Store },
  { id: 'menu', label: 'Menu Management', Icon: UtensilsCrossed },
  { id: 'employees', label: 'Employees', Icon: Users },
  { id: 'devices', label: 'Wearable Devices', Icon: Cpu },
  { id: 'kitchen_perf', label: 'Kitchen Performance', Icon: ChefHat },
  { id: 'billing', label: 'Billing', Icon: Receipt },
  { id: 'payments', label: 'Payments', Icon: CreditCard },
  { id: 'feedback', label: 'Customer Feedback', Icon: MessageSquareHeart },
  { id: 'sentiment', label: 'Sentiment Analysis', Icon: SmilePlus },
  { id: 'analytics', label: 'Business Analytics', Icon: BarChart3 },
  { id: 'ai_insights', label: 'AI Insights', Icon: Bot },
  { id: 'reports', label: 'Reports', Icon: FileText },
  { id: 'onboarding', label: 'Onboarding', Icon: Menu },
  { id: 'settings', label: 'Settings', Icon: Settings },
];

const CHART_COLORS = ['#0F766E', '#14B8A6', '#F59E0B', '#6366F1', '#DC2626'];

export function ManagementApp() {
  const qc = useQueryClient();
  const [section, setSection] = useState<MgmtSection>('overview');
  const [collapsed, setCollapsed] = useState(false);
  const [daysFilter, setDaysFilter] = useState(1);
  const [outletFilter, setOutletFilter] = useState('');
  const [menuSearch, setMenuSearch] = useState('');
  const [banner, setBanner] = useState<string | null>(null);

  // Add Menu Item modal
  const [newItemOpen, setNewItemOpen] = useState(false);
  const [newItemForm, setNewItemForm] = useState({
    category_name: 'Starters',
    item_code: '',
    name: '',
    price_rupees: '180',
    is_veg: true,
    aliases: '',
    customizations: 'Less spicy, Extra spicy',
  });

  // Add Employee modal
  const [newEmpOpen, setNewEmpOpen] = useState(false);
  const [newEmpForm, setNewEmpForm] = useState({
    username: '',
    email: '',
    full_name: '',
    password: 'Staff@123',
    role: 'waiter',
    employee_code: '',
    assigned_section: 'Main Hall',
  });

  const qs = `?days=${daysFilter}${outletFilter ? `&outlet_id=${outletFilter}` : ''}`;
  const outletQs = outletFilter ? `?outlet_id=${outletFilter}` : '';

  const restQ = useQuery({ queryKey: ['restaurant-current'], queryFn: () => apiFetch<any>('/api/restaurants/current') });
  const overviewQ = useQuery({
    queryKey: ['analytics-overview', daysFilter, outletFilter],
    queryFn: () => apiFetch<any>(`/api/analytics/overview${qs}`),
    enabled: section === 'overview',
  });
  const salesQ = useQuery({
    queryKey: ['analytics-sales', daysFilter, outletFilter],
    queryFn: () => apiFetch<any>(`/api/analytics/sales${qs}`),
    enabled: section === 'analytics',
  });
  const menuAnalyticsQ = useQuery({
    queryKey: ['analytics-menu', daysFilter, outletFilter],
    queryFn: () => apiFetch<any>(`/api/analytics/menu${qs}`),
    enabled: section === 'analytics',
  });
  const serviceQ = useQuery({
    queryKey: ['analytics-service', daysFilter, outletFilter],
    queryFn: () => apiFetch<any>(`/api/analytics/service${qs}`),
    enabled: section === 'kitchen_perf',
  });
  const fbAnalyticsQ = useQuery({
    queryKey: ['analytics-fb', daysFilter, outletFilter],
    queryFn: () => apiFetch<any>(`/api/analytics/feedback${qs}`),
    enabled: section === 'feedback' || section === 'sentiment',
  });
  const empAnalyticsQ = useQuery({
    queryKey: ['analytics-emp', outletFilter],
    queryFn: () => apiFetch<any[]>(`/api/analytics/employees${outletQs}`),
    enabled: section === 'analytics',
  });
  const devAnalyticsQ = useQuery({
    queryKey: ['analytics-dev', outletFilter],
    queryFn: () => apiFetch<any>(`/api/analytics/devices${outletQs}`),
    enabled: section === 'analytics',
  });
  const insightsQ = useQuery({
    queryKey: ['analytics-insights', daysFilter, outletFilter],
    queryFn: () => apiFetch<any[]>(`/api/analytics/insights${qs}`),
    enabled: section === 'ai_insights',
  });

  const ordersQ = useQuery({
    queryKey: ['orders'],
    queryFn: () => apiFetch<Order[]>('/api/orders'),
    enabled: section === 'orders' || section === 'live_ops',
  });
  const tablesQ = useQuery({
    queryKey: ['tables'],
    queryFn: () => apiFetch<TableInfo[]>('/api/tables'),
    enabled: section === 'live_ops' || section === 'tables',
  });
  const menuQ = useQuery({
    queryKey: ['menu'],
    queryFn: () => apiFetch<{ categories: any[]; items: MenuItem[] }>('/api/menu?include_inactive=true'),
    enabled: section === 'menu',
  });
  const employeesQ = useQuery({
    queryKey: ['employees'],
    queryFn: () => apiFetch<any[]>('/api/employees'),
    enabled: section === 'employees',
  });
  const devicesQ = useQuery({
    queryKey: ['devices'],
    queryFn: () => apiFetch<WearableDevice[]>('/api/devices'),
    enabled: section === 'devices',
  });
  const billsQ = useQuery({
    queryKey: ['bills'],
    queryFn: () => apiFetch<Bill[]>('/api/bills'),
    enabled: section === 'billing',
  });
  const paymentsQ = useQuery({
    queryKey: ['payments'],
    queryFn: () => apiFetch<any[]>('/api/payments'),
    enabled: section === 'payments',
  });
  const feedbackQ = useQuery({
    queryKey: ['feedback-list', outletFilter],
    queryFn: () => apiFetch<any[]>(`/api/feedback${outletQs}`),
    enabled: section === 'feedback' || section === 'sentiment',
  });

  const ws = useWebSocketChannel('management', () => {
    qc.invalidateQueries({ queryKey: ['analytics-overview'] });
    qc.invalidateQueries({ queryKey: ['analytics-sales'] });
    qc.invalidateQueries({ queryKey: ['analytics-service'] });
    qc.invalidateQueries({ queryKey: ['analytics-fb'] });
    qc.invalidateQueries({ queryKey: ['analytics-insights'] });
    qc.invalidateQueries({ queryKey: ['orders'] });
    qc.invalidateQueries({ queryKey: ['tables'] });
    qc.invalidateQueries({ queryKey: ['bills'] });
    qc.invalidateQueries({ queryKey: ['payments'] });
    qc.invalidateQueries({ queryKey: ['feedback-list'] });
  });

  const filteredMenu = useMemo(() => {
    const q = menuSearch.trim().toLowerCase();
    return (menuQ.data?.items || []).filter(
      (m) => !q || m.name.toLowerCase().includes(q) || m.item_code.toLowerCase().includes(q) || m.category.toLowerCase().includes(q)
    );
  }, [menuQ.data?.items, menuSearch]);

  const ov = overviewQ.data;

  return (
    <div className="min-h-dvh flex flex-col bg-[var(--bg-page)]">
      <AppTopBar
        title={restQ.data?.restaurant?.name || 'Restaurant Management'}
        subtitle={`Live WS: ${ws.status} · All metrics grounded in database records`}
      />

      <div className="flex-1 flex min-h-0">
        {/* Collapsible Sidebar */}
        <aside
          aria-label="Management navigation"
          className={`border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] transition-all shrink-0 flex flex-col ${
            collapsed ? 'w-16' : 'w-60'
          }`}
        >
          <div className="p-3 border-b border-[var(--border-subtle)] flex items-center justify-between">
            {!collapsed && <span className="text-xs font-semibold text-[var(--text-muted)] uppercase">Operations</span>}
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              className="p-1.5 rounded-lg hover:bg-[var(--bg-secondary)]"
            >
              {collapsed ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
            </button>
          </div>

          <nav className="flex-1 p-2 space-y-0.5 overflow-y-auto">
            {SIDEBAR_ITEMS.map(({ id, label, Icon }) => {
              const active = section === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => setSection(id)}
                  title={collapsed ? label : undefined}
                  className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium transition text-left ${
                    active
                      ? 'bg-[#0F766E] text-white'
                      : 'text-[var(--text-muted)] hover:bg-[var(--bg-secondary)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                  {!collapsed && <span className="truncate">{label}</span>}
                </button>
              );
            })}
          </nav>
        </aside>

        {/* Main Workspace */}
        <main className="flex-1 min-w-0 p-5 space-y-5 overflow-y-auto">
          {/* Global Filters Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h1 className="text-xl font-bold m-0">
              {SIDEBAR_ITEMS.find((s) => s.id === section)?.label}
            </h1>
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Date range filter"
                value={daysFilter}
                onChange={(e) => setDaysFilter(Number(e.target.value))}
                className="text-xs px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]"
              >
                <option value={1}>Today (24h)</option>
                <option value={7}>Last 7 Days</option>
                <option value={30}>Last 30 Days</option>
              </select>
              <select
                aria-label="Outlet filter"
                value={outletFilter}
                onChange={(e) => setOutletFilter(e.target.value)}
                className="text-xs px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]"
              >
                <option value="">All Outlets</option>
                {(restQ.data?.outlets || []).map((o: any) => (
                  <option key={o.id} value={o.id}>{o.name}</option>
                ))}
              </select>
            </div>
          </div>

          {banner && (
            <div role="status" className="p-3 rounded-xl border border-emerald-500/40 bg-emerald-500/10 text-xs flex justify-between">
              <span>{banner}</span>
              <button type="button" onClick={() => setBanner(null)} className="underline">Dismiss</button>
            </div>
          )}

          {/* OVERVIEW */}
          {section === 'overview' && ov && (
            <div className="space-y-5">
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
                {[
                  { label: "Settled Sales", value: formatINR(ov.settled_sales_paise) },
                  { label: "Total Orders", value: String(ov.total_orders) },
                  { label: "Kitchen Tickets", value: String(ov.kitchen_tickets_count) },
                  { label: "Closed Visits", value: String(ov.closed_visits) },
                  { label: "Pending Balance", value: formatINR(ov.pending_balance_paise) },
                  { label: "Unique Payments", value: String(ov.unique_payment_records) },
                  { label: "Active Tables", value: `${ov.active_tables}/${ov.total_tables}` },
                  { label: "Customers Served", value: String(ov.customers_served) },
                  { label: "Avg Order Value", value: formatINR(ov.average_order_value_paise) },
                  { label: "Connected Wearables", value: `${ov.connected_wearables}/${ov.total_wearables}` },
                  { label: "Avg Prep Time", value: `${ov.avg_prep_time_minutes} min` },
                  { label: "Pending Review", value: String(ov.pending_review_count ?? 0) },
                ].map((kpi) => (
                  <div key={kpi.label} className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3.5">
                    <div className="text-[11px] text-[var(--text-muted)]">{kpi.label}</div>
                    <div className="text-lg font-bold mt-1">{kpi.value}</div>
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                  <h2 className="text-sm font-semibold mb-3">Popular Dishes (Units Sold)</h2>
                  {ov.popular_dishes.length === 0 ? (
                    <p className="text-xs text-[var(--text-muted)] py-10 text-center">No dishes ordered yet in this period.</p>
                  ) : (
                    <div className="h-64">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={ov.popular_dishes}>
                          <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                          <XAxis dataKey="item_name" tick={{ fontSize: 11 }} />
                          <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                          <Tooltip />
                          <Legend />
                          <Bar dataKey="quantity" name="Units Ordered" fill="#0F766E" radius={[6, 6, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </section>

                <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                  <h2 className="text-sm font-semibold mb-3">Customer Feedback Distribution</h2>
                  {Object.keys(ov.feedback_distribution || {}).length === 0 ? (
                    <p className="text-xs text-[var(--text-muted)] py-10 text-center">No analyzed feedback records yet.</p>
                  ) : (
                    <div className="h-64">
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart>
                          <Pie
                            data={Object.entries(ov.feedback_distribution).map(([name, value]) => ({ name, value }))}
                            dataKey="value"
                            nameKey="name"
                            cx="50%"
                            cy="50%"
                            outerRadius={76}
                            label
                          >
                            {Object.keys(ov.feedback_distribution).map((_, idx) => (
                              <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                            ))}
                          </Pie>
                          <Tooltip />
                          <Legend />
                        </PieChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </section>
              </div>
            </div>
          )}

          {/* LIVE OPERATIONS */}
          {section === 'live_ops' && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3.5">
                  <div className="text-[11px] text-[var(--text-muted)]">Occupied Tables</div>
                  <div className="text-lg font-bold mt-1">
                    {(tablesQ.data || []).filter((t) => t.status === 'OCCUPIED').length} / {(tablesQ.data || []).length}
                  </div>
                </div>
                <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3.5">
                  <div className="text-[11px] text-[var(--text-muted)]">Active Kitchen Orders</div>
                  <div className="text-lg font-bold mt-1">
                    {(ordersQ.data || []).filter((o) => !['SERVED', 'CANCELLED', 'REJECTED'].includes(o.status)).length}
                  </div>
                </div>
                <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3.5">
                  <div className="text-[11px] text-[var(--text-muted)]">Ready For Pickup</div>
                  <div className="text-lg font-bold mt-1 text-emerald-600">
                    {(ordersQ.data || []).filter((o) => o.status === 'READY' || o.status === 'PARTIALLY_READY').length}
                  </div>
                </div>
                <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3.5">
                  <div className="text-[11px] text-[var(--text-muted)]">Stale Bills Open</div>
                  <div className="text-lg font-bold mt-1 text-amber-600">
                    {(tablesQ.data || []).filter((t) => t.active_session?.bill_is_stale).length}
                  </div>
                </div>
              </div>

              <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                <h2 className="text-sm font-semibold mb-3">Active Kitchen Queue</h2>
                {(ordersQ.data || []).filter((o) => !['SERVED', 'CANCELLED', 'REJECTED'].includes(o.status)).length === 0 ? (
                  <p className="text-xs text-[var(--text-muted)] py-6 text-center">No active orders in kitchen queue.</p>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                    {(ordersQ.data || [])
                      .filter((o) => !['SERVED', 'CANCELLED', 'REJECTED'].includes(o.status))
                      .map((o) => (
                        <div key={o.id} className="rounded-xl border border-[var(--border-subtle)] p-3 space-y-1 text-xs">
                          <div className="flex justify-between items-center font-semibold">
                            <span>{o.order_number} · Table {o.table_number}</span>
                            <span className="px-2 py-0.5 rounded bg-[var(--bg-secondary)]">{o.status}</span>
                          </div>
                          <div className="text-[var(--text-muted)]">
                            Waiter: {o.waiter_name || 'Staff'} · Created {formatISTTime(o.created_at)}
                          </div>
                          <div>
                            {o.items.map((it) => `${it.item_name} × ${it.quantity} (${it.prep_status || 'ORDERED'})`).join(', ')}
                          </div>
                        </div>
                      ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TABLES */}
          {section === 'tables' && (
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
              {(tablesQ.data || []).length === 0 ? (
                <p className="text-xs text-[var(--text-muted)] col-span-full py-10 text-center">No tables configured for this outlet.</p>
              ) : (tablesQ.data || []).map((t) => (
                <div key={t.id} className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-1.5">
                  <div className="flex justify-between items-center">
                    <span className="font-bold">Table {t.table_number}</span>
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-[var(--bg-secondary)] font-semibold">{t.status}</span>
                  </div>
                  <div className="text-xs text-[var(--text-muted)]">{t.section_name} · {t.capacity} seats</div>
                  <div className="text-xs">Assigned: {t.assigned_waiter_name || 'Unassigned'}</div>
                  {t.active_session && (
                    <div className="text-xs font-semibold text-[#0F766E] pt-1 space-y-0.5">
                      <div>{t.active_session.customer_count} guests · {formatINR(t.active_session.current_bill_paise)}</div>
                      <div className="text-[11px] font-normal text-[var(--text-muted)]">
                        Consent: {t.active_session.consent_status}
                        {t.active_session.bill_is_stale && (
                          <span className="ml-1.5 text-amber-600 font-semibold">· Bill Stale</span>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {/* ORDERS */}
          {section === 'orders' && (
            <div className="table-wrapper">
              <table>
                <thead>
                  <tr className="text-xs text-[var(--text-muted)]">
                    <th scope="col" className="p-3">Order #</th>
                    <th scope="col" className="p-3">Table</th>
                    <th scope="col" className="p-3">Round</th>
                    <th scope="col" className="p-3">Items</th>
                    <th scope="col" className="p-3">Subtotal</th>
                    <th scope="col" className="p-3">Status</th>
                  </tr>
                </thead>
                <tbody className="text-xs divide-y divide-[var(--border-subtle)]">
                  {(ordersQ.data || []).map((o) => (
                    <tr key={o.id}>
                      <td className="p-3 font-mono font-semibold">{o.order_number}</td>
                      <td className="p-3">Table {o.table_number}</td>
                      <td className="p-3">{o.round_number}</td>
                      <td className="p-3">{o.items.map((i) => `${i.item_name} × ${i.quantity}`).join(', ')}</td>
                      <td className="p-3 font-semibold">{formatINR(o.subtotal_paise)}</td>
                      <td className="p-3">{o.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* MENU MANAGEMENT */}
          {section === 'menu' && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <input
                  type="search"
                  value={menuSearch}
                  onChange={(e) => setMenuSearch(e.target.value)}
                  placeholder="Search menu items, codes, categories…"
                  className="px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-xs w-64"
                />
                <div className="flex gap-2">
                  <label className="px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-xs font-medium cursor-pointer inline-flex items-center gap-1.5">
                    <Upload className="w-3.5 h-3.5" aria-hidden="true" /> Import CSV
                    <input
                      type="file"
                      accept=".csv"
                      className="hidden"
                      onChange={async (e) => {
                        const f = e.target.files?.[0];
                        if (!f) return;
                        const fd = new FormData();
                        fd.append('file', f);
                        const res = await apiFetch('/api/menu/import-csv', { method: 'POST', body: fd });
                        qc.invalidateQueries({ queryKey: ['menu'] });
                        setBanner(`Imported ${res.imported_count} menu items from CSV.`);
                      }}
                    />
                  </label>
                  <button
                    type="button"
                    onClick={() => setNewItemOpen(true)}
                    className="px-3 py-2 rounded-xl bg-[#0F766E] text-white text-xs font-medium inline-flex items-center gap-1.5"
                  >
                    <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add Item
                  </button>
                </div>
              </div>

              <div className="table-wrapper max-h-[540px]">
                <table>
                  <thead>
                    <tr className="text-xs text-[var(--text-muted)]">
                      <th scope="col" className="p-3">Code</th>
                      <th scope="col" className="p-3">Dish</th>
                      <th scope="col" className="p-3">Category</th>
                      <th scope="col" className="p-3">Price</th>
                      <th scope="col" className="p-3">Prep</th>
                      <th scope="col" className="p-3">Available</th>
                    </tr>
                  </thead>
                  <tbody className="text-xs divide-y divide-[var(--border-subtle)]">
                    {filteredMenu.map((m) => (
                      <tr key={m.id}>
                        <td className="p-3 font-mono">{m.item_code}</td>
                        <td className="p-3">
                          <div className="font-semibold">{m.name}</div>
                          <div className="text-[11px] text-[var(--text-muted)]">
                            {m.multilingual_names?.te} · {m.multilingual_names?.hi}
                          </div>
                        </td>
                        <td className="p-3">{m.category}</td>
                        <td className="p-3 font-semibold">{formatINR(m.price_paise)}</td>
                        <td className="p-3">{m.prep_time_minutes}m</td>
                        <td className="p-3">
                          <button
                            type="button"
                            onClick={async () => {
                              await apiFetch(`/api/menu/items/${m.id}`, {
                                method: 'PATCH',
                                body: JSON.stringify({ available: !m.available }),
                              });
                              qc.invalidateQueries({ queryKey: ['menu'] });
                            }}
                            className={`px-2.5 py-1 rounded-full text-[11px] font-semibold ${
                              m.available ? 'bg-emerald-500/15 text-emerald-700' : 'bg-red-500/15 text-red-700'
                            }`}
                          >
                            {m.available ? 'Available' : 'Unavailable'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* EMPLOYEES */}
          {section === 'employees' && (
            <div className="space-y-4">
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() => setNewEmpOpen(true)}
                  className="px-3 py-2 rounded-xl bg-[#0F766E] text-white text-xs font-medium inline-flex items-center gap-1.5"
                >
                  <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add Employee
                </button>
              </div>
              <div className="table-wrapper">
                <table>
                  <thead>
                    <tr className="text-xs text-[var(--text-muted)]">
                      <th scope="col" className="p-3">Code</th>
                      <th scope="col" className="p-3">Name</th>
                      <th scope="col" className="p-3">Role</th>
                      <th scope="col" className="p-3">Section</th>
                      <th scope="col" className="p-3">Shift</th>
                      <th scope="col" className="p-3">Status</th>
                    </tr>
                  </thead>
                  <tbody className="text-xs divide-y divide-[var(--border-subtle)]">
                    {(employeesQ.data || []).map((e) => (
                      <tr key={e.id}>
                        <td className="p-3 font-mono">{e.employee_code}</td>
                        <td className="p-3 font-semibold">{e.full_name} (@{e.username})</td>
                        <td className="p-3 uppercase">{e.role}</td>
                        <td className="p-3">{e.assigned_section || '-'}</td>
                        <td className="p-3">{e.shift_label}</td>
                        <td className="p-3">
                          <button
                            type="button"
                            onClick={async () => {
                              await apiFetch(`/api/employees/${e.id}`, {
                                method: 'PATCH',
                                body: JSON.stringify({ is_active: !e.is_active }),
                              });
                              qc.invalidateQueries({ queryKey: ['employees'] });
                            }}
                            className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                              e.is_active ? 'bg-emerald-500/15 text-emerald-700' : 'bg-red-500/15 text-red-700'
                            }`}
                          >
                            {e.is_active ? 'Active' : 'Disabled'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* DEVICES */}
          {section === 'devices' && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {(devicesQ.data || []).map((d) => (
                <div key={d.id} className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2">
                  <div className="flex justify-between items-center">
                    <span className="font-bold">{d.device_code}</span>
                    <span className="text-xs px-2 py-0.5 rounded-full bg-[var(--bg-secondary)]">{d.connection_status}</span>
                  </div>
                  <div className="text-xs text-[var(--text-muted)]">{d.name} · {d.hardware_type} · FW {d.firmware_version}</div>
                  <div className="text-xs">Pairing PIN: <strong className="font-mono">{d.pairing_code}</strong> · Battery: {d.battery_percent}%</div>
                  <div className="text-xs">Assigned: {d.assigned_waiter_name || 'Unpaired'}</div>
                  <div className="flex gap-2 pt-2">
                    <button
                      type="button"
                      onClick={async () => {
                        await apiFetch(`/api/devices/${d.device_code}/event`, {
                          method: 'POST',
                          body: JSON.stringify({
                            device_code: d.device_code,
                            event_type: 'TEST_NOTIFICATION',
                            payload: { message: 'Management Test Ping' },
                          }),
                        });
                        qc.invalidateQueries({ queryKey: ['devices'] });
                      }}
                      className="px-2.5 py-1.5 rounded-lg border border-[var(--border-subtle)] text-xs"
                    >
                      Test Alert
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        await apiFetch(`/api/devices/${d.device_code}/event`, {
                          method: 'POST',
                          body: JSON.stringify({ device_code: d.device_code, event_type: 'MAINTENANCE_TOGGLE' }),
                        });
                        qc.invalidateQueries({ queryKey: ['devices'] });
                      }}
                      className="px-2.5 py-1.5 rounded-lg border border-[var(--border-subtle)] text-xs"
                    >
                      {d.is_maintenance ? 'Exit Maint.' : 'Maintenance'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* KITCHEN PERFORMANCE */}
          {section === 'kitchen_perf' && serviceQ.data && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                {[
                  {
                    label: 'Order Acceptance Time',
                    desc: 'Order creation to kitchen acceptance',
                    value: `${serviceQ.data.order_acceptance_time_minutes ?? serviceQ.data.avg_accept_minutes} min`,
                    n: serviceQ.data.timing_sample_sizes?.acceptance ?? serviceQ.data.sample_sizes?.acceptance ?? 0,
                  },
                  {
                    label: 'Kitchen Preparation Time',
                    desc: 'Kitchen acceptance to food readiness',
                    value: `${serviceQ.data.kitchen_preparation_time_minutes ?? serviceQ.data.avg_prep_minutes} min`,
                    n: serviceQ.data.timing_sample_sizes?.preparation ?? serviceQ.data.sample_sizes?.preparation ?? 0,
                  },
                  {
                    label: 'Serving Time',
                    desc: 'Food readiness to served',
                    value: `${serviceQ.data.serving_time_minutes ?? serviceQ.data.avg_ready_to_served_minutes} min`,
                    n: serviceQ.data.timing_sample_sizes?.serving ?? serviceQ.data.sample_sizes?.serving ?? 0,
                  },
                  {
                    label: 'Total Fulfillment Time',
                    desc: 'Order creation to served',
                    value: `${serviceQ.data.total_fulfillment_time_minutes ?? serviceQ.data.avg_total_fulfillment_minutes ?? 0} min`,
                    n: serviceQ.data.timing_sample_sizes?.total_fulfillment ?? serviceQ.data.sample_sizes?.fulfillment ?? 0,
                  },
                ].map((m) => (
                  <div key={m.label} className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                    <div className="text-xs font-semibold">{m.label}</div>
                    <div className="text-xl font-bold mt-1">{m.value}</div>
                    <div className="text-[11px] text-[var(--text-muted)] mt-1">{m.desc} (n={m.n})</div>
                  </div>
                ))}
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                {[
                  { label: 'Service Req Completion', value: `${serviceQ.data.avg_service_request_minutes} min` },
                  { label: 'Delayed Orders', value: String(serviceQ.data.delayed_orders) },
                  { label: 'Rejected Orders', value: String(serviceQ.data.rejected_orders) },
                  { label: 'Cancelled Orders', value: String(serviceQ.data.cancelled_orders) },
                  { label: 'Order Corrections', value: String(serviceQ.data.corrected_orders) },
                ].map((m) => (
                  <div key={m.label} className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                    <div className="text-xs text-[var(--text-muted)]">{m.label}</div>
                    <div className="text-xl font-bold mt-1">{m.value}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* BILLING & PAYMENTS */}
          {section === 'billing' && (
            <div className="table-wrapper">
              <table>
                <thead>
                  <tr className="text-xs text-[var(--text-muted)]">
                    <th scope="col" className="p-3">Bill #</th>
                    <th scope="col" className="p-3">Table</th>
                    <th scope="col" className="p-3">Total</th>
                    <th scope="col" className="p-3">Paid</th>
                    <th scope="col" className="p-3">Balance</th>
                    <th scope="col" className="p-3">Status</th>
                  </tr>
                </thead>
                <tbody className="text-xs divide-y divide-[var(--border-subtle)]">
                  {(billsQ.data || []).map((b) => (
                    <tr key={b.id}>
                      <td className="p-3 font-mono font-semibold">{b.bill_number}</td>
                      <td className="p-3">Table {b.table_number}</td>
                      <td className="p-3 font-semibold">{formatINR(b.total_paise)}</td>
                      <td className="p-3 text-emerald-600">{formatINR(b.paid_paise)}</td>
                      <td className="p-3">{formatINR(b.remaining_paise)}</td>
                      <td className="p-3">{b.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {section === 'payments' && (
            <div className="table-wrapper">
              <table>
                <thead>
                  <tr className="text-xs text-[var(--text-muted)]">
                    <th scope="col" className="p-3">Reference</th>
                    <th scope="col" className="p-3">Method</th>
                    <th scope="col" className="p-3">Amount</th>
                    <th scope="col" className="p-3">Provider</th>
                    <th scope="col" className="p-3">Status</th>
                  </tr>
                </thead>
                <tbody className="text-xs divide-y divide-[var(--border-subtle)]">
                  {(paymentsQ.data || []).map((p) => (
                    <tr key={p.id}>
                      <td className="p-3 font-mono font-semibold">{p.payment_reference}</td>
                      <td className="p-3">{p.method}</td>
                      <td className="p-3 font-semibold">{formatINR(p.amount_paise)}</td>
                      <td className="p-3">{p.provider} {p.is_simulated ? '(Simulated)' : ''}</td>
                      <td className="p-3">{p.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* CUSTOMER FEEDBACK SUBMISSIONS */}
          {section === 'feedback' && (
            <div className="space-y-4">
              {fbAnalyticsQ.data && (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                    <div className="text-xs text-[var(--text-muted)]">Total Feedback</div>
                    <div className="text-xl font-bold mt-1">{fbAnalyticsQ.data.total_feedback}</div>
                  </div>
                  <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                    <div className="text-xs text-[var(--text-muted)]">Customer Rating</div>
                    <div className="text-xl font-bold mt-1">
                      {fbAnalyticsQ.data.customer_average_rating != null ? `${fbAnalyticsQ.data.customer_average_rating}/5` : 'No rating'}
                    </div>
                    <div className="text-[11px] text-[var(--text-muted)]">n={fbAnalyticsQ.data.customer_rating_count ?? 0}</div>
                  </div>
                  <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                    <div className="text-xs text-[var(--text-muted)]">AI-Estimated Rating</div>
                    <div className="text-xl font-bold mt-1">
                      {fbAnalyticsQ.data.estimated_average_rating != null ? `${fbAnalyticsQ.data.estimated_average_rating}/5` : 'Insufficient evidence'}
                    </div>
                    <div className="text-[11px] text-[var(--text-muted)]">n={fbAnalyticsQ.data.estimated_rating_count ?? 0}</div>
                  </div>
                  <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                    <div className="text-xs text-[var(--text-muted)]">Pending Review</div>
                    <div className="text-xl font-bold mt-1">{fbAnalyticsQ.data.pending_review_count ?? 0}</div>
                  </div>
                </div>
              )}

              {(feedbackQ.data || []).length === 0 ? (
                <p className="text-xs text-[var(--text-muted)] py-10 text-center">No customer feedback records yet.</p>
              ) : (
                <div className="space-y-3">
                  {(feedbackQ.data || []).map((f) => (
                    <div key={f.id} className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="text-xs font-semibold">
                          {f.capture_method} · Lang: {f.language} ·{' '}
                          {f.rating != null
                            ? `Customer Rating: ${f.rating}/5`
                            : f.scoring?.score != null
                              ? `AI Estimated: ${f.scoring.score}/5`
                              : 'Unrated'}
                        </div>
                        <span className="text-xs px-2.5 py-0.5 rounded-full bg-[var(--bg-secondary)] font-semibold uppercase">
                          {f.overall_sentiment}
                        </span>
                      </div>
                      <p className="text-sm m-0">{f.translated_text || f.original_text || '(Skipped)'}</p>
                      {f.translated_text && f.translated_text !== f.original_text && (
                        <p className="text-xs text-[var(--text-muted)] m-0">Original: {f.original_text}</p>
                      )}
                      <div className="flex flex-wrap gap-1.5">
                        {(f.aspects || []).map((a: any, i: number) => (
                          <span key={i} className="text-[11px] px-2 py-0.5 rounded-lg bg-[var(--bg-secondary)]">
                            {a.category}: <strong>{a.sentiment}</strong> {a.evidence ? `("${a.evidence}")` : ''}
                          </span>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* SENTIMENT ANALYSIS & REVIEW QUEUE */}
          {section === 'sentiment' && (
            <div className="space-y-4">
              {fbAnalyticsQ.data && (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                    <h2 className="text-sm font-semibold mb-3">Sentiment Breakdown (n={fbAnalyticsQ.data.total_feedback})</h2>
                    {Object.keys(fbAnalyticsQ.data.sentiment_distribution || {}).length === 0 ? (
                      <p className="text-xs text-[var(--text-muted)] py-8 text-center">No sentiment data in selected window.</p>
                    ) : (
                      <div className="h-56">
                        <ResponsiveContainer width="100%" height="100%">
                          <PieChart>
                            <Pie
                              data={Object.entries(fbAnalyticsQ.data.sentiment_distribution).map(([name, value]) => ({ name, value }))}
                              dataKey="value"
                              nameKey="name"
                              cx="50%"
                              cy="50%"
                              outerRadius={70}
                              label
                            >
                              {Object.keys(fbAnalyticsQ.data.sentiment_distribution).map((_, idx) => (
                                <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                              ))}
                            </Pie>
                            <Tooltip />
                            <Legend />
                          </PieChart>
                        </ResponsiveContainer>
                      </div>
                    )}
                  </section>

                  <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h2 className="text-sm font-semibold m-0">Aspect Signals & Top Complaints</h2>
                      <span className="text-xs px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-700 dark:text-amber-300 font-semibold">
                        Pending Review: {fbAnalyticsQ.data.pending_review_count ?? 0}
                      </span>
                    </div>
                    {Object.keys(fbAnalyticsQ.data.aspect_breakdown || {}).length === 0 ? (
                      <p className="text-xs text-[var(--text-muted)] py-6 text-center">No multi-aspect signals extracted yet.</p>
                    ) : (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                        {Object.entries(fbAnalyticsQ.data.aspect_breakdown).map(([cat, counts]: [string, any]) => (
                          <div key={cat} className="rounded-xl bg-[var(--bg-secondary)] p-2.5 flex items-center justify-between">
                            <span className="font-semibold capitalize">{cat.replace(/_/g, ' ')}</span>
                            <span className="font-mono text-[11px]">
                              +{counts.positive || 0} / -{counts.negative || 0} / !{counts.needs_improvement || 0}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </section>
                </div>
              )}

              <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
                <h2 className="text-sm font-semibold m-0">Manager Review Queue</h2>
                {(feedbackQ.data || []).filter((f) => f.requires_manager_review).length === 0 ? (
                  <p className="text-xs text-[var(--text-muted)] py-6 text-center">All flagged feedback has been reviewed.</p>
                ) : (
                  (feedbackQ.data || [])
                    .filter((f) => f.requires_manager_review)
                    .map((f) => (
                      <div key={f.id} className="rounded-xl border border-amber-500/40 bg-amber-500/5 p-3 space-y-2">
                        <div className="flex justify-between text-xs">
                          <span className="font-semibold">Detected: {f.overall_sentiment} ({f.language})</span>
                          <span className="text-[var(--text-muted)]">{formatISTTime(f.created_at)}</span>
                        </div>
                        <p className="text-sm m-0">{f.translated_text || f.original_text}</p>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[11px] text-amber-600 font-medium">Confirm / override:</span>
                          {['positive', 'mixed', 'negative'].map((ovSent) => (
                            <button
                              key={ovSent}
                              type="button"
                              onClick={async () => {
                                await apiFetch(`/api/feedback/${f.id}/override-sentiment`, {
                                  method: 'PATCH',
                                  body: JSON.stringify({ overall_sentiment: ovSent }),
                                });
                                qc.invalidateQueries({ queryKey: ['feedback-list'] });
                                qc.invalidateQueries({ queryKey: ['analytics-fb'] });
                                qc.invalidateQueries({ queryKey: ['analytics-overview'] });
                              }}
                              className="px-2.5 py-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[11px] font-medium"
                            >
                              Mark {ovSent}
                            </button>
                          ))}
                        </div>
                      </div>
                    ))
                )}
              </section>
            </div>
          )}

          {/* BUSINESS ANALYTICS */}
          {section === 'analytics' && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                  <h2 className="text-sm font-semibold mb-3">Payment Method Distribution (INR)</h2>
                  <div className="h-60">
                    {(salesQ.data?.payment_methods || []).length === 0 ? (
                      <p className="text-xs text-[var(--text-muted)] py-10 text-center">No settled payments in this period.</p>
                    ) : (
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart
                          data={(salesQ.data?.payment_methods || []).map((p: any) => ({
                            method: p.method,
                            rupees: p.amount_paise / 100,
                          }))}
                        >
                          <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                          <XAxis dataKey="method" tick={{ fontSize: 11 }} />
                          <YAxis tick={{ fontSize: 11 }} />
                          <Tooltip formatter={(val: any) => [`₹${val}`, 'Amount']} />
                          <Legend />
                          <Bar dataKey="rupees" name="Collected Revenue (INR)" fill="#14B8A6" radius={[6, 6, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    )}
                  </div>
                </section>

                <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                  <h2 className="text-sm font-semibold mb-3">Employee Activity Comparison</h2>
                  <div className="table-wrapper">
                    <table>
                      <thead>
                        <tr className="text-xs text-[var(--text-muted)]">
                          <th scope="col" className="p-2.5">Waiter</th>
                          <th scope="col" className="p-2.5">Orders</th>
                          <th scope="col" className="p-2.5">Tables</th>
                          <th scope="col" className="p-2.5">Corrections</th>
                        </tr>
                      </thead>
                      <tbody className="text-xs divide-y divide-[var(--border-subtle)]">
                        {(empAnalyticsQ.data || []).map((w) => (
                          <tr key={w.waiter_id}>
                            <td className="p-2.5 font-semibold">{w.waiter_name}</td>
                            <td className="p-2.5">{w.orders_handled}</td>
                            <td className="p-2.5">{w.tables_served}</td>
                            <td className="p-2.5">{w.corrections}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              </div>
              {devAnalyticsQ.data && (
                <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 text-xs">
                  <h2 className="text-sm font-semibold mb-2">Wearable & Audio Fleet Metrics</h2>
                  <div className="flex flex-wrap gap-6">
                    <span>Total Devices: <strong>{devAnalyticsQ.data.total_devices}</strong></span>
                    <span>Connected: <strong>{devAnalyticsQ.data.connected_devices}</strong></span>
                    <span>Avg Audio Latency: <strong>{devAnalyticsQ.data.avg_audio_latency_ms} ms</strong></span>
                    <span>Recordings: <strong>{devAnalyticsQ.data.recording_count}</strong></span>
                    <span>Connection Failures: <strong>{devAnalyticsQ.data.connection_failures}</strong></span>
                  </div>
                </section>
              )}
            </div>
          )}

          {/* AI INSIGHTS */}
          {section === 'ai_insights' && (
            <div className="space-y-3">
              {(insightsQ.data || []).length === 0 ? (
                <p className="text-xs text-[var(--text-muted)] py-10 text-center">Insufficient operational records in this window to generate grounded insights.</p>
              ) : (insightsQ.data || []).map((ins, i) => (
                <article key={i} className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-base font-semibold m-0">{ins.title}</h2>
                    <span className="text-[11px] px-2 py-0.5 rounded bg-[var(--bg-secondary)] font-mono">
                      {ins.category} · n={ins.sample_size} · {ins.time_range}
                    </span>
                  </div>
                  <p className="text-sm m-0">{ins.summary}</p>
                  <p className="text-xs text-[#0F766E] dark:text-[#14B8A6] font-medium m-0">
                    Recommendation: {ins.recommendation}
                  </p>
                </article>
              ))}
            </div>
          )}

          {/* REPORTS */}
          {section === 'reports' && (
            <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 space-y-4">
              <h2 className="text-base font-semibold m-0">Operational Exports & Summaries</h2>
              <div className="flex flex-wrap gap-3">
                <button
                  type="button"
                  onClick={() => downloadProtectedFile(`/api/reports/export.csv${outletQs}`, 'neuaura_orders_report.csv')}
                  className="px-4 py-2.5 rounded-xl bg-[#0F766E] text-white text-xs font-semibold inline-flex items-center gap-2"
                >
                  <Download className="w-4 h-4" aria-hidden="true" /> Export Orders CSV
                </button>
                <button
                  type="button"
                  onClick={() => downloadProtectedFile(`/api/reports/daily.pdf${outletQs}`, 'neuaura_daily_report.pdf')}
                  className="px-4 py-2.5 rounded-xl border border-[var(--border-subtle)] text-xs font-semibold inline-flex items-center gap-2"
                >
                  <Download className="w-4 h-4" aria-hidden="true" /> Download Daily Performance PDF
                </button>
              </div>
            </div>
          )}

          {/* ONBOARDING */}
          {section === 'onboarding' && restQ.data && (
            <OnboardingPanel
              initial={restQ.data}
              onSaved={() => {
                qc.invalidateQueries({ queryKey: ['restaurant-current'] });
                setBanner('Restaurant onboarding configuration saved.');
              }}
            />
          )}

          {/* SETTINGS */}
          {section === 'settings' && restQ.data && (
            <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4 max-w-2xl">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-base font-semibold m-0">Appearance</h2>
                  <p className="text-xs text-[var(--text-muted)] m-0">Light, dark, or match OS setting</p>
                </div>
                <ThemeToggle />
              </div>
              <div className="border-t border-[var(--border-subtle)] pt-4 flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-semibold m-0">Demo Zero-Tax Billing Mode</h3>
                  <p className="text-xs text-[var(--text-muted)] m-0">
                    When enabled, CGST/SGST/discounts default to 0% for deterministic billing tests.
                  </p>
                </div>
                <input
                  type="checkbox"
                  aria-label="Enable demo zero-tax billing mode"
                  checked={restQ.data.settings.demo_zero_tax_mode}
                  onChange={async (e) => {
                    await apiFetch('/api/restaurants/settings', {
                      method: 'PATCH',
                      body: JSON.stringify({ demo_zero_tax_mode: e.target.checked }),
                    });
                    qc.invalidateQueries({ queryKey: ['restaurant-current'] });
                    setBanner('Billing tax mode updated.');
                  }}
                />
              </div>
              <div className="border-t border-[var(--border-subtle)] pt-4 flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-semibold m-0">Shared Food-Runner Mode</h3>
                  <p className="text-xs text-[var(--text-muted)] m-0">
                    When enabled, any floor waiter can mark ready orders served. Disable to enforce table-owner delivery.
                  </p>
                </div>
                <input
                  type="checkbox"
                  aria-label="Enable shared food runner mode"
                  checked={Boolean(restQ.data.settings.shared_food_runner_mode)}
                  onChange={async (e) => {
                    await apiFetch('/api/restaurants/settings', {
                      method: 'PATCH',
                      body: JSON.stringify({ shared_food_runner_mode: e.target.checked }),
                    });
                    qc.invalidateQueries({ queryKey: ['restaurant-current'] });
                    setBanner('Food-runner routing mode updated.');
                  }}
                />
              </div>
              <div className="border-t border-[var(--border-subtle)] pt-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-sm font-semibold m-0">Transcript Retention & Privacy</h3>
                  <p className="text-xs text-[var(--text-muted)] m-0">
                    Purge guest voice transcripts older than the configured retention window ({restQ.data.settings.transcript_retention_days ?? 30} days).
                  </p>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    const res = await apiFetch<{ purged_turns: number }>('/api/privacy/retention/purge', { method: 'POST' });
                    setBanner(`Purged ${res.purged_turns} expired transcript turns.`);
                  }}
                  className="px-3 py-2 rounded-xl border border-[var(--border-subtle)] text-xs font-semibold"
                >
                  Purge Expired Transcripts
                </button>
              </div>
            </div>
          )}
        </main>
      </div>

      {/* Add Menu Item Modal */}
      <ModalDialog open={newItemOpen} onClose={() => setNewItemOpen(false)} title="Add Menu Item">
        <form
          className="space-y-3"
          onSubmit={async (e) => {
            e.preventDefault();
            await apiFetch('/api/menu/items', {
              method: 'POST',
              body: JSON.stringify({
                category_name: newItemForm.category_name,
                item_code: newItemForm.item_code,
                name: newItemForm.name,
                price_paise: Math.round(parseFloat(newItemForm.price_rupees) * 100),
                is_veg: newItemForm.is_veg,
                aliases: newItemForm.aliases.split(',').map((s) => s.trim()).filter(Boolean),
                allowed_customizations: newItemForm.customizations.split(',').map((s) => s.trim()).filter(Boolean),
              }),
            });
            setNewItemOpen(false);
            qc.invalidateQueries({ queryKey: ['menu'] });
            setBanner(`Added ${newItemForm.name} to menu.`);
          }}
        >
          <input
            required
            placeholder="Item Code (e.g. CB002)"
            value={newItemForm.item_code}
            onChange={(e) => setNewItemForm({ ...newItemForm, item_code: e.target.value })}
            className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
          />
          <input
            required
            placeholder="Dish Name"
            value={newItemForm.name}
            onChange={(e) => setNewItemForm({ ...newItemForm, name: e.target.value })}
            className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              required
              placeholder="Category"
              value={newItemForm.category_name}
              onChange={(e) => setNewItemForm({ ...newItemForm, category_name: e.target.value })}
              className="px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
            />
            <input
              required
              type="number"
              placeholder="Price (INR)"
              value={newItemForm.price_rupees}
              onChange={(e) => setNewItemForm({ ...newItemForm, price_rupees: e.target.value })}
              className="px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
            />
          </div>
          <input
            placeholder="Multilingual aliases (comma-separated)"
            value={newItemForm.aliases}
            onChange={(e) => setNewItemForm({ ...newItemForm, aliases: e.target.value })}
            className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
          />
          <button type="submit" className="w-full py-2.5 rounded-xl bg-[#0F766E] text-white text-sm font-semibold">
            Save Menu Item
          </button>
        </form>
      </ModalDialog>

      {/* Add Employee Modal */}
      <ModalDialog open={newEmpOpen} onClose={() => setNewEmpOpen(false)} title="Add Staff Member">
        <form
          className="space-y-3"
          onSubmit={async (e) => {
            e.preventDefault();
            await apiFetch('/api/employees', {
              method: 'POST',
              body: JSON.stringify(newEmpForm),
            });
            setNewEmpOpen(false);
            qc.invalidateQueries({ queryKey: ['employees'] });
            setBanner(`Added staff member ${newEmpForm.full_name}.`);
          }}
        >
          <input
            required
            placeholder="Full Name"
            value={newEmpForm.full_name}
            onChange={(e) => setNewEmpForm({ ...newEmpForm, full_name: e.target.value })}
            className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              required
              placeholder="Username"
              value={newEmpForm.username}
              onChange={(e) => setNewEmpForm({ ...newEmpForm, username: e.target.value })}
              className="px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
            />
            <input
              required
              placeholder="Employee Code (EMP-010)"
              value={newEmpForm.employee_code}
              onChange={(e) => setNewEmpForm({ ...newEmpForm, employee_code: e.target.value })}
              className="px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
            />
          </div>
          <input
            required
            type="email"
            placeholder="Email"
            value={newEmpForm.email}
            onChange={(e) => setNewEmpForm({ ...newEmpForm, email: e.target.value })}
            className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
          />
          <select
            value={newEmpForm.role}
            onChange={(e) => setNewEmpForm({ ...newEmpForm, role: e.target.value })}
            className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
          >
            <option value="waiter">Waiter</option>
            <option value="kitchen_staff">Kitchen Staff</option>
            <option value="cashier">Cashier</option>
            <option value="restaurant_manager">Restaurant Manager</option>
          </select>
          <button type="submit" className="w-full py-2.5 rounded-xl bg-[#0F766E] text-white text-sm font-semibold">
            Create Employee
          </button>
        </form>
      </ModalDialog>
    </div>
  );
}

function OnboardingPanel({ initial, onSaved }: { initial: any; onSaved: () => void }) {
  const [step, setStep] = useState(initial.restaurant.onboarding_step || 1);
  const [name, setName] = useState(initial.restaurant.name);
  const [owner, setOwner] = useState(initial.restaurant.owner_name);
  const [address, setAddress] = useState(initial.restaurant.address);
  const [phone, setPhone] = useState(initial.restaurant.phone);

  async function save(nextStep: number, completed = false) {
    await apiFetch('/api/restaurants/onboarding', {
      method: 'POST',
      body: JSON.stringify({
        restaurant_name: name,
        owner_name: owner,
        city: initial.restaurant.city,
        address,
        phone,
        email: initial.restaurant.email,
        onboarding_step: nextStep,
        onboarding_completed: completed,
      }),
    });
    setStep(nextStep);
    onSaved();
  }

  return (
    <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 max-w-2xl space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold m-0">Guided Restaurant Onboarding</h2>
        <span className="text-xs font-medium text-[#0F766E]">Step {step} of 5</span>
      </div>
      <progress value={step} max={5} className="w-full h-2" />
      <div className="space-y-3">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Restaurant Name"
          className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
        />
        <input
          value={owner}
          onChange={(e) => setOwner(e.target.value)}
          placeholder="Owner Name"
          className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
        />
        <input
          value={address}
          onChange={(e) => setAddress(e.target.value)}
          placeholder="Restaurant Address"
          className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
        />
        <input
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          placeholder="Contact Phone"
          className="w-full px-3 py-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
        />
      </div>
      <div className="flex gap-2">
        <button
          type="button"
          onClick={() => save(Math.min(5, step + 1), step >= 4)}
          className="px-4 py-2 rounded-xl bg-[#0F766E] text-white text-xs font-semibold"
        >
          {step >= 5 ? 'Update Onboarding' : 'Save & Continue'}
        </button>
      </div>
    </section>
  );
}
