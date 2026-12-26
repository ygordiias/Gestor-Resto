import React from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { ehAparelho, rotaDoSetor } from './lib/aparelhos';
import { paginaDeEntrada } from './lib/session';
import { Toaster } from './components/ui/sonner';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import ErrorBoundary from './components/ErrorBoundary';
import Layout from './components/Layout';
import api from './lib/api';
import { CriarPinDialog } from './components/PinAdmin';

// Pages
import LoginPage from './pages/LoginPage';
import DashboardPage from './pages/DashboardPage';
import TablesPage from './pages/TablesPage';
import OrderPage from './pages/OrderPage';
import KitchenPage from './pages/KitchenPage';
import BarPage from './pages/BarPage';
import CashierPage from './pages/CashierPage';
import MenuPage from './pages/MenuPage';
import StockPage from './pages/StockPage';
import ReportsPage from './pages/ReportsPage';
import UsersPage from './pages/UsersPage';
import InvoicesPage from './pages/InvoicesPage';
import SettingsPage from './pages/SettingsPage';
import TechnicalSheetsPage from './pages/TechnicalSheetsPage';
import TechnicalSheetFormPage from './pages/TechnicalSheetFormPage';
import TechnicalSheetViewPage from './pages/TechnicalSheetViewPage';
import CMVReportPage from './pages/CMVReportPage';
import BotPage from './pages/BotPage';
import WhatsAppPage from './pages/WhatsAppPage';
import FinanceiroPage from './pages/FinanceiroPage';
import ProductionPage from './pages/ProductionPage';
import ClienteApp from './cliente/ClienteApp';
import RedirecionaLoja from './cliente/RedirecionaLoja';
import ReservarPage from './reservar/ReservarPage';
import PrivacidadePage from './reservar/PrivacidadePage';
import GrillPage from './pages/GrillPage';
import AparelhosPage from './pages/AparelhosPage';
import AtivarAparelhoPage from './pages/AtivarAparelhoPage';
import TasksPage from './pages/TasksPage';
import ReservationsPage from './pages/ReservationsPage';
import InvoiceHistoryPage from './pages/InvoiceHistoryPage';
import CartasPage from './pages/CartasPage';
import CartaPublicaPage from './pages/CartaPublicaPage';

// Protected Route Component
function ProtectedRoute({ children, allowedRoles }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center parchment-bg">
        <div className="animate-pulse text-primary font-heading text-2xl">
          Carregando...
        </div>
      </div>
    );
  }

  if (!user) {
    return <Navigate to={paginaDeEntrada()} replace />;
  }

  // Aparelho fixo: só a tela do setor (o backend recusa o resto com 403).
  if (ehAparelho(user) && location.pathname !== rotaDoSetor(user.role, location.pathname)) {
    return <Navigate to={rotaDoSetor(user.role)} replace />;
  }

  if (allowedRoles && !allowedRoles.includes(user.role) && user.role !== 'superadmin') {
    // Redirect to appropriate page based on role
    const roleRoutes = {
      superadmin: '/dashboard',
      admin: '/dashboard',
      waiter: '/tables',
      cashier: '/cashier',
      kitchen: '/kitchen',
      bar: '/bar',
      grill: '/grill',
    };
    return <Navigate to={roleRoutes[user.role] || '/login'} replace />;
  }

  return children;
}

function AppRoutes() {
  const { user } = useAuth();

  // Redirect authenticated users based on role
  const getDefaultRoute = () => {
    if (!user) return paginaDeEntrada();
    if (ehAparelho(user)) return rotaDoSetor(user.role);
    const roleRoutes = {
      superadmin: '/dashboard',
      admin: '/dashboard',
      waiter: '/tables',
      cashier: '/cashier',
      kitchen: '/kitchen',
      bar: '/bar',
      grill: '/grill',
    };
    return roleRoutes[user.role] || '/dashboard';
  };

  return (
    <Routes>
      {/* Frontend Cliente — público, sem auth */}
      <Route path="/pedir/*" element={<ClienteApp />} />
      {/* Links antigos da loja continuam valendo (decisão 0001). */}
      <Route path="/cliente/*" element={<RedirecionaLoja />} />
      {/* Página pública de reservas (link da bio) e política de privacidade: sem login */}
      <Route path="/reservar" element={<ReservarPage />} />
      <Route path="/privacidade" element={<PrivacidadePage />} />
      {/* Carta aos de EMAÚS: o cliente abre pelo QR, sem login */}
      <Route path="/carta/:codigo" element={<CartaPublicaPage api={api} />} />

      <Route path="/login" element={<LoginPage />} />
      {/* Tablet fixo entra com o código de Aparelhos (sem senha). */}
      <Route path="/ativar" element={<AtivarAparelhoPage />} />

      {/* Endereços fixos das telas de pedidos (aparelho fixo): sem sessão, vão para /ativar. */}
      <Route
        path="/kds/kitchen"
        element={
          <ProtectedRoute allowedRoles={['admin', 'kitchen']}>
            <KitchenPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/kds/grill"
        element={
          <ProtectedRoute allowedRoles={['admin', 'kitchen', 'grill']}>
            <GrillPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/kds/bar"
        element={
          <ProtectedRoute allowedRoles={['admin', 'bar']}>
            <BarPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/dashboard"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <DashboardPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/tables"
        element={
          <ProtectedRoute allowedRoles={['admin', 'waiter']}>
            <TablesPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/order/:tableId"
        element={
          <ProtectedRoute allowedRoles={['admin', 'waiter']}>
            <OrderPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/kitchen"
        element={
          <ProtectedRoute allowedRoles={['admin', 'kitchen']}>
            <KitchenPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/bar"
        element={
          <ProtectedRoute allowedRoles={['admin', 'bar']}>
            <BarPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/cashier"
        element={
          <ProtectedRoute allowedRoles={['admin', 'cashier']}>
            <CashierPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/menu"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <MenuPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/stock"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <StockPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/reports"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <ReportsPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/aparelhos"
        element={
          <ProtectedRoute allowedRoles={['superadmin']}>
            <AparelhosPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/users"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <UsersPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/invoices"
        element={
          <ProtectedRoute allowedRoles={['admin', 'cashier']}>
            <InvoicesPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/settings"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <SettingsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/technical-sheets"
        element={
          <ProtectedRoute allowedRoles={['admin', 'waiter', 'cashier', 'kitchen', 'bar']}>
            <TechnicalSheetsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/technical-sheets/new"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <TechnicalSheetFormPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/technical-sheets/:id"
        element={
          <ProtectedRoute allowedRoles={['admin', 'waiter', 'cashier', 'kitchen', 'bar']}>
            <TechnicalSheetViewPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/technical-sheets/:id/edit"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <TechnicalSheetFormPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/financeiro"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <FinanceiroPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/cmv"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <CMVReportPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/atendimento"
        element={
          <ProtectedRoute allowedRoles={['admin', 'cashier']}>
            <WhatsAppPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/bot"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <BotPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/production"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <ProductionPage />
          </ProtectedRoute>
        }
      />
      {/* Churrasqueira: perfil grill. kitchen continua com acesso até existir o usuário grill. */}
      <Route
        path="/grill"
        element={
          <ProtectedRoute allowedRoles={['admin', 'kitchen', 'grill']}>
            <GrillPage />
          </ProtectedRoute>
        }
      />

      {/* Reservas: agenda interna do salão */}
      <Route
        path="/reservations"
        element={
          <ProtectedRoute allowedRoles={['admin', 'cashier', 'waiter']}>
            <ReservationsPage />
          </ProtectedRoute>
        }
      />

      {/* Gestão de tarefas por setor */}
      <Route
        path="/tasks"
        element={
          <ProtectedRoute allowedRoles={['admin', 'cashier', 'waiter', 'kitchen', 'bar']}>
            <TasksPage />
          </ProtectedRoute>
        }
      />

      {/* Carta aos de EMAÚS: resgate do drink e bônus do post */}
      <Route
        path="/cartas"
        element={
          <ProtectedRoute allowedRoles={['admin', 'cashier', 'waiter', 'bar']}>
            <Layout title="Cartas EMAÚS">
              <CartasPage api={api} usuario={user} />
            </Layout>
          </ProtectedRoute>
        }
      />

      {/* Histórico completo de notas fiscais */}
      <Route
        path="/invoices/history"
        element={
          <ProtectedRoute allowedRoles={['admin', 'cashier']}>
            <InvoiceHistoryPage />
          </ProtectedRoute>
        }
      />

      {/* Rotas padrão no final */}
      <Route path="/" element={<Navigate to={getDefaultRoute()} replace />} />
      <Route path="*" element={<Navigate to={getDefaultRoute()} replace />} />
    </Routes>
  );
}

function App() {
  return (
    <ErrorBoundary>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
          <CriarPinDialog />
          <Toaster position="top-right" richColors />
        </BrowserRouter>
      </AuthProvider>
    </ErrorBoundary>
  );
}

export default App;
