import { Suspense, lazy, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useAuthStore } from './stores/authStore';
import { LoginPage } from './pages/LoginPage';
import type { UserRole } from './types';

const WaiterApp = lazy(() => import('./waiter/WaiterApp').then((m) => ({ default: m.WaiterApp })));
const KitchenApp = lazy(() => import('./kitchen/KitchenApp').then((m) => ({ default: m.KitchenApp })));
const CashierApp = lazy(() => import('./cashier/CashierApp').then((m) => ({ default: m.CashierApp })));
const WearableSimulatorApp = lazy(() =>
  import('./simulator/WearableSimulatorApp').then((m) => ({ default: m.WearableSimulatorApp }))
);
const ManagementApp = lazy(() => import('./management/ManagementApp').then((m) => ({ default: m.ManagementApp })));
const AdminApp = lazy(() => import('./admin/AdminApp').then((m) => ({ default: m.AdminApp })));
const PublicFeedbackPage = lazy(() =>
  import('./feedback/PublicFeedbackPage').then((m) => ({ default: m.PublicFeedbackPage }))
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 3000,
      retry: 1,
    },
  },
});

function RouteLoader() {
  return (
    <div className="min-h-dvh flex items-center justify-center bg-[var(--bg-page)] text-sm text-[var(--text-muted)]">
      Loading NEUAURA workspace…
    </div>
  );
}

function ProtectedRoute({ children, allowedRoles }: { children: ReactNode; allowedRoles?: UserRole[] }) {
  const { token, user } = useAuthStore();
  if (!token || !user) {
    return <Navigate to="/" replace />;
  }
  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return <Navigate to="/" replace />;
  }
  return <>{children}</>;
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Suspense fallback={<RouteLoader />}>
          <Routes>
            <Route path="/" element={<LoginPage />} />
            <Route path="/feedback/public/:token" element={<PublicFeedbackPage />} />
            <Route
              path="/waiter"
              element={
                <ProtectedRoute allowedRoles={['waiter', 'restaurant_manager', 'restaurant_owner', 'platform_admin']}>
                  <WaiterApp />
                </ProtectedRoute>
              }
            />
            <Route
              path="/kitchen"
              element={
                <ProtectedRoute allowedRoles={['kitchen_staff', 'restaurant_manager', 'restaurant_owner', 'platform_admin']}>
                  <KitchenApp />
                </ProtectedRoute>
              }
            />
            <Route
              path="/cashier"
              element={
                <ProtectedRoute allowedRoles={['cashier', 'restaurant_manager', 'restaurant_owner', 'platform_admin']}>
                  <CashierApp />
                </ProtectedRoute>
              }
            />
            <Route
              path="/simulator"
              element={
                <ProtectedRoute>
                  <WearableSimulatorApp />
                </ProtectedRoute>
              }
            />
            <Route
              path="/management"
              element={
                <ProtectedRoute allowedRoles={['restaurant_manager', 'restaurant_owner', 'platform_admin']}>
                  <ManagementApp />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin"
              element={
                <ProtectedRoute allowedRoles={['platform_admin', 'restaurant_owner', 'restaurant_manager']}>
                  <AdminApp />
                </ProtectedRoute>
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
