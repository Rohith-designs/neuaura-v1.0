import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { type ReactNode } from 'react';
import { useAuthStore } from './stores/authStore';
import { LoginPage } from './pages/LoginPage';
import { WaiterApp } from './waiter/WaiterApp';
import { KitchenApp } from './kitchen/KitchenApp';
import { CashierApp } from './cashier/CashierApp';
import { WearableSimulatorApp } from './simulator/WearableSimulatorApp';
import { ManagementApp } from './management/ManagementApp';
import { AdminApp } from './admin/AdminApp';
import { PublicFeedbackPage } from './feedback/PublicFeedbackPage';
import type { UserRole } from './types';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 3000,
      retry: 1,
    },
  },
});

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
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
