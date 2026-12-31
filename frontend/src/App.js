import React from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { ehAparelho, rotaDoSetor } from './lib/aparelhos';
import { podeAbrir, telaInicial } from './lib/permissoes';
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
import RotasDoCliente from './cliente/RotasDoCliente';
import { lojaNaRaiz } from './lib/enderecoDaLoja';
import ReservarPage from './reservar/ReservarPage';
import PrivacidadePage from './reservar/PrivacidadePage';
import GrillPage from './pages/GrillPage';
import AparelhosPage from './pages/AparelhosPage';
import AtivarAparelhoPage from './pages/AtivarAparelhoPage';
import TasksPage from './pages/TasksPage';
import ReservationsPage from './pages/ReservationsPage';
import InvoiceHistoryPage from './pages/InvoiceHistoryPage';
import OrderHistoryPage from './pages/OrderHistoryPage';
import CartasPage from './pages/CartasPage';
import CartaPublicaPage from './pages/CartaPublicaPage';

// Rota protegida: abre só se a pessoa tem o código da tela (lib/permissoes.js).
// O servidor confere o mesmo código em toda rota da API; aqui é só para não mostrar
// uma tela que daria 403.
function ProtectedRoute({ children }) {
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

  if (!podeAbrir(user, location.pathname)) {
    const destino = telaInicial(user);
    return <Navigate to={destino === location.pathname ? '/sem-acesso' : destino} replace />;
  }

  return children;
}

function SemAcesso() {
  const { user, logout } = useAuth();
  if (!user) return <Navigate to={paginaDeEntrada()} replace />;
  return (
    <div className="min-h-screen flex flex-col items-center justify-center gap-4 p-6 text-center parchment-bg">
      <p className="font-heading text-2xl">Sua conta ainda não tem nenhuma tela liberada.</p>
      <p className="text-muted-foreground">Peça ao gerente para liberar as telas do seu trabalho em Usuários.</p>
      <button type="button" className="underline" onClick={logout}>Sair</button>
    </div>
  );
}

function AppRoutes() {
  const { user } = useAuth();

  const getDefaultRoute = () => (user ? telaInicial(user) : paginaDeEntrada());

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
      <Route path="/sem-acesso" element={<SemAcesso />} />

      {/* Endereços fixos das telas de pedidos (aparelho fixo): sem sessão, vão para /ativar. */}
      <Route
        path="/kds/kitchen"
        element={
          <ProtectedRoute>
            <KitchenPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/kds/grill"
        element={
          <ProtectedRoute>
            <GrillPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/kds/bar"
        element={
          <ProtectedRoute>
            <BarPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/dashboard"
        element={
          <ProtectedRoute>
            <DashboardPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/tables"
        element={
          <ProtectedRoute>
            <TablesPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/order/:tableId"
        element={
          <ProtectedRoute>
            <OrderPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/kitchen"
        element={
          <ProtectedRoute>
            <KitchenPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/bar"
        element={
          <ProtectedRoute>
            <BarPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/cashier"
        element={
          <ProtectedRoute>
            <CashierPage />
          </ProtectedRoute>
        }
      />

      {/* Pedidos fechados: consulta e reimpressão */}
      <Route
        path="/order-history"
        element={
          <ProtectedRoute>
            <OrderHistoryPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/menu"
        element={
          <ProtectedRoute>
            <MenuPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/stock"
        element={
          <ProtectedRoute>
            <StockPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/reports"
        element={
          <ProtectedRoute>
            <ReportsPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/aparelhos"
        element={
          <ProtectedRoute>
            <AparelhosPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/users"
        element={
          <ProtectedRoute>
            <UsersPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/invoices"
        element={
          <ProtectedRoute>
            <InvoicesPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/settings"
        element={
          <ProtectedRoute>
            <SettingsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/technical-sheets"
        element={
          <ProtectedRoute>
            <TechnicalSheetsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/technical-sheets/new"
        element={
          <ProtectedRoute>
            <TechnicalSheetFormPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/technical-sheets/:id"
        element={
          <ProtectedRoute>
            <TechnicalSheetViewPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/technical-sheets/:id/edit"
        element={
          <ProtectedRoute>
            <TechnicalSheetFormPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/financeiro"
        element={
          <ProtectedRoute>
            <FinanceiroPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/cmv"
        element={
          <ProtectedRoute>
            <CMVReportPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/atendimento"
        element={
          <ProtectedRoute>
            <WhatsAppPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/bot"
        element={
          <ProtectedRoute>
            <BotPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/production"
        element={
          <ProtectedRoute>
            <ProductionPage />
          </ProtectedRoute>
        }
      />
      {/* Churrasqueira: perfil grill. kitchen continua com acesso até existir o usuário grill. */}
      <Route
        path="/grill"
        element={
          <ProtectedRoute>
            <GrillPage />
          </ProtectedRoute>
        }
      />

      {/* Reservas: agenda interna do salão */}
      <Route
        path="/reservations"
        element={
          <ProtectedRoute>
            <ReservationsPage />
          </ProtectedRoute>
        }
      />

      {/* Gestão de tarefas por setor */}
      <Route
        path="/tasks"
        element={
          <ProtectedRoute>
            <TasksPage />
          </ProtectedRoute>
        }
      />

      {/* Carta aos de EMAÚS: resgate do drink e bônus do post */}
      <Route
        path="/cartas"
        element={
          <ProtectedRoute>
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
          <ProtectedRoute>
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
          {lojaNaRaiz() ? <RotasDoCliente /> : <AppRoutes />}
          <CriarPinDialog />
          <Toaster position="top-right" richColors />
        </BrowserRouter>
      </AuthProvider>
    </ErrorBoundary>
  );
}

export default App;
