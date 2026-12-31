import axios from 'axios';
import { abrirCriarPin } from './autorizacao';
import { clearSession, hasRefreshToken, naPaginaDoCliente, paginaDeEntrada, refreshSession } from './session';

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
export const API_URL = `${BACKEND_URL}/api`;

// Storage keys for offline data
const STORAGE_KEYS = {
  PENDING_ORDERS: 'pendingOrders',
  CACHED_PRODUCTS: 'cachedProducts',
  CACHED_CATEGORIES: 'cachedCategories',
  CACHED_TABLES: 'cachedTables',
  LAST_SYNC: 'lastSync',
};

// Create axios instance
const api = axios.create({
  baseURL: API_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 10000,
});

// Add auth token to requests
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Handle errors and offline fallback
api.interceptors.response.use(
  (response) => response,
  (error) => {
    // Rede indisponível / timeout / servidor offline: apenas propaga o erro
    // para o chamador tratar (com fallback local quando aplicável). NÃO faz
    // window.location.href para evitar loops de redirecionamento e telas
    // brancas quando o backend está temporariamente inacessível.
    const isNetworkError =
      !error.response || error.code === 'ECONNABORTED' || error.message === 'Network Error';

    if (isNetworkError) {
      console.warn('[api] network error:', error.message);
      return Promise.reject(error);
    }

    // 428: ação protegida de um admin que ainda não criou o PIN. Abre a criação.
    if (error.response?.status === 428) abrirCriarPin();

    // 401 apenas em rotas autenticadas: limpa sessão e volta ao login.
    // Evita redirecionar durante a própria tela de login (loop).
    if (error.response?.status === 401) {
      const path = window.location.pathname || '';
      const url = error.config?.url || '';
      const isAuthEndpoint = url.includes('/auth/login') || url.includes('/auth/refresh');
      const goLogin = () => {
        if (!isAuthEndpoint && path !== '/login' && path !== '/ativar' && !naPaginaDoCliente()) {
          const destino = paginaDeEntrada();
          clearSession();
          window.location.href = destino;
        }
      };
      // Outra aba já renovou: repete com o token novo, sem renovar de novo.
      const usado = String(error.config?.headers?.Authorization || '').replace(/^Bearer /, '');
      const atual = localStorage.getItem('token');
      if (!isAuthEndpoint && error.config && !error.config._retriedAfterRefresh && atual && usado && atual !== usado) {
        const config = { ...error.config, _retriedAfterRefresh: true };
        config.headers = { ...(config.headers || {}), Authorization: `Bearer ${atual}` };
        return api(config);
      }
      // Todos os perfis: tenta renovar a sessão e repetir a requisição uma vez
      // antes de mandar para o login.
      if (!isAuthEndpoint && hasRefreshToken() && error.config && !error.config._retriedAfterRefresh) {
        return refreshSession({ force: true })
          .then(() => {
            const config = { ...error.config, _retriedAfterRefresh: true };
            config.headers = { ...(config.headers || {}), Authorization: `Bearer ${localStorage.getItem('token')}` };
            return api(config);
          })
          .catch((refreshError) => {
            // Só desloga se o servidor recusou a renovação. Sem rede ou com o
            // backend fora (502/503), quem chamou recebe esse erro, e não o 401:
            // senão a tela que acabou de abrir entenderia "sessão inválida".
            if (refreshError?.response?.status === 401) {
              goLogin();
              return Promise.reject(error);
            }
            return Promise.reject(refreshError);
          });
      }
      goLogin();
    }
    return Promise.reject(error);
  }
);

// fetch com a sessão do sistema, para envio de arquivo (multipart) e telas que
// leem a resposta com fetch. Põe o token atual e, num 401, faz o mesmo que o
// axios acima: usa o token que outra aba já renovou ou renova e repete uma vez;
// se a sessão acabou de vez, limpa e volta ao login. Não muda o corpo nem os
// cabeçalhos pedidos (o navegador monta o multipart sozinho).
export async function fetchComSessao(url, init = {}) {
  const comToken = (token) => fetch(url, {
    ...init,
    headers: { ...(init.headers || {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });
  const usado = localStorage.getItem('token');
  let res = await comToken(usado);
  if (res.status !== 401) return res;
  const atual = localStorage.getItem('token');
  if (atual && atual !== usado) {
    res = await comToken(atual);
  } else if (hasRefreshToken()) {
    try {
      await refreshSession({ force: true });
      res = await comToken(localStorage.getItem('token'));
    } catch (err) {
      if (err?.response?.status !== 401) return res; // sem rede: mantém a tela
    }
  }
  if (res.status === 401 && !['/login', '/ativar'].includes(window.location.pathname || '')) {
    const destino = paginaDeEntrada();
    clearSession();
    window.location.href = destino;
  }
  return res;
}

// Helper: Check if online
const isOnline = () => navigator.onLine;

// Helper: Save to localStorage
const saveToLocal = (key, data) => {
  try {
    localStorage.setItem(key, JSON.stringify(data));
  } catch (e) {
    console.warn('LocalStorage full, clearing old data');
    localStorage.removeItem(STORAGE_KEYS.CACHED_PRODUCTS);
  }
};

// Helper: Get from localStorage
const getFromLocal = (key) => {
  try {
    const data = localStorage.getItem(key);
    return data ? JSON.parse(data) : null;
  } catch (e) {
    return null;
  }
};

// Helper: Add pending order for sync
const addPendingOrder = (order) => {
  const pending = getFromLocal(STORAGE_KEYS.PENDING_ORDERS) || [];
  pending.push({ ...order, _localId: Date.now(), _pending: true });
  saveToLocal(STORAGE_KEYS.PENDING_ORDERS, pending);
};

// Helper: Remove synced order
const removePendingOrder = (localId) => {
  const pending = getFromLocal(STORAGE_KEYS.PENDING_ORDERS) || [];
  saveToLocal(STORAGE_KEYS.PENDING_ORDERS, pending.filter(o => o._localId !== localId));
};

// Helper: Get pending orders
export const getPendingOrders = () => getFromLocal(STORAGE_KEYS.PENDING_ORDERS) || [];

// Sync pending orders when online
export const syncPendingOrders = async () => {
  if (!isOnline()) return { synced: 0, failed: 0 };
  
  const pending = getPendingOrders();
  let synced = 0;
  let failed = 0;
  
  for (const order of pending) {
    try {
      const { _localId, _pending, ...orderData } = order;
      await api.post('/orders', orderData);
      removePendingOrder(_localId);
      synced++;
    } catch (e) {
      failed++;
    }
  }
  
  return { synced, failed };
};

// Auth
export const authAPI = {
  login: (data) => api.post('/auth/login', data),
  getMe: () => api.get('/auth/me'),
  logout: (refresh_token) => api.post('/auth/logout', { refresh_token }),
};

// PIN de autorização (backend/autorizacao.py)
export const authorizationAPI = {
  mode: () => api.get('/authorization/mode'),
  savePin: (pin, password) => api.put('/auth/pin', { pin, password }),
  resetPin: (userId) => api.delete(`/users/${userId}/pin`),
  alerts: () => api.get('/security-alerts'),
  alertsSeen: () => api.post('/security-alerts/seen'),
};

// Users
export const usersAPI = {
  getAll: () => api.get('/users'),
  create: (data) => api.post('/users', data),
  update: (id, data) => api.put(`/users/${id}`, data),
  delete: (id) => api.delete(`/users/${id}`),
  // "Desconectar telas": derruba todas as sessões do usuário.
  revokeSessions: (id) => api.post(`/users/${id}/revoke-sessions`),
  // PR 3: mudanças de permissão da conta (quem, quando, antes e depois).
  history: (id) => api.get(`/users/${id}/historico`),
  // Áreas, códigos e modelos; `posso_liberar` = o que quem está logado pode marcar.
  catalog: () => api.get('/permissoes/catalogo'),
};

// Aparelho fixo da Cozinha, do Bar e da Churrasqueira (backend: aparelhos.py).
// Cadastro só do superadmin; `activate` é público (o tablet troca o código pela sessão).
export const devicesAPI = {
  getAll: () => api.get('/devices'),
  create: (data) => api.post('/devices', data),
  newCode: (id) => api.post(`/devices/${id}/code`),
  revoke: (id) => api.delete(`/devices/${id}`),
  activate: (code) => api.post('/devices/activate', { code }),
  leave: (pin, device_id) => api.post('/devices/sair', { pin, device_id }),
};

// Categories - with offline cache
export const categoriesAPI = {
  getAll: async () => {
    try {
      const response = await api.get('/categories');
      saveToLocal(STORAGE_KEYS.CACHED_CATEGORIES, response.data);
      return response;
    } catch (e) {
      if (!isOnline()) {
        const cached = getFromLocal(STORAGE_KEYS.CACHED_CATEGORIES);
        if (cached) return { data: cached };
      }
      throw e;
    }
  },
  create: (data) => api.post('/categories', data),
  update: (id, data) => api.put(`/categories/${id}`, data),
  delete: (id) => api.delete(`/categories/${id}`),
  // Ordem das seções da loja online: ids do primeiro ao último.
  reorder: (ids) => api.put('/categories/order', { ids }),
};

// Products - with offline cache
export const productsAPI = {
  getAll: async () => {
    try {
      const response = await api.get('/products');
      saveToLocal(STORAGE_KEYS.CACHED_PRODUCTS, response.data);
      return response;
    } catch (e) {
      if (!isOnline()) {
        const cached = getFromLocal(STORAGE_KEYS.CACHED_PRODUCTS);
        if (cached) return { data: cached };
      }
      throw e;
    }
  },
  get: (id) => api.get(`/products/${id}`),
  create: (data) => api.post('/products', data),
  update: (id, data) => api.put(`/products/${id}`, data),
  // Exclusão lógica: exige motivo; o produto continua no banco e pode ser restaurado.
  delete: (id, reason) => api.delete(`/products/${id}`, { data: { reason } }),
  getDeleted: () => api.get('/products/deleted'),
  // { id: { visible, reason, used_in } }: o que aparece na loja online agora.
  getSiteVisibility: () => api.get('/products/site-visibility'),
  restore: (id, reason) => api.post(`/products/${id}/restore`, { reason: reason || null }),
  // Foto já reduzida (data:image/webp;base64,...) -> { id }; internet de celular pode demorar.
  uploadImage: (dados) => api.post('/products/imagem', { dados }, { timeout: 60000 }),
};

// Endereço público da foto enviada, do jeito que fica gravado em image_url.
export const productImageUrl = (id) => `${API_URL}/public/imagens/${id}`;

// Tables - with offline cache
export const tablesAPI = {
  getAll: async () => {
    try {
      const response = await api.get('/tables');
      saveToLocal(STORAGE_KEYS.CACHED_TABLES, response.data);
      return response;
    } catch (e) {
      if (!isOnline()) {
        const cached = getFromLocal(STORAGE_KEYS.CACHED_TABLES);
        if (cached) return { data: cached };
      }
      throw e;
    }
  },
  create: (data) => api.post('/tables', data),
  update: (id, data) => api.put(`/tables/${id}`, data),
  delete: (id) => api.delete(`/tables/${id}`),
};

// Orders - with offline support
export const ordersAPI = {
  getAll: (params) => api.get('/orders', { params }),
  createOnline: (data) => api.post('/orders/online', data),
  getOpen: async () => {
    try {
      const response = await api.get('/orders/open');
      return response;
    } catch (e) {
      // Return pending orders if offline
      if (!isOnline()) {
        const pending = getPendingOrders();
        return { data: pending };
      }
      throw e;
    }
  },
  get: (id) => api.get(`/orders/${id}`),
  // Histórico: pedidos fechados, só leitura.
  history: (params) => api.get('/order-history', { params }),
  historyDetail: (id) => api.get(`/order-history/${id}`),
  // Observação nova para o KDS (qualquer pedido): pedido inteiro ou um item.
  addObservation: (orderId, text, itemId = null) =>
    api.post(`/orders/${orderId}/observacao`, itemId ? { text, item_id: itemId } : { text }),
  ackObservation: (orderId, obsId, station) =>
    api.post(`/orders/${orderId}/observacao/${obsId}/ciente`, { station }),
  getByTable: (tableId) => api.get(`/orders/table/${tableId}`),
  create: async (data) => {
    try {
      const response = await api.post('/orders', data);
      return response;
    } catch (e) {
      // Save offline if network error
      if (!isOnline() || e.code === 'ECONNABORTED') {
        addPendingOrder(data);
        return { 
          data: { 
            ...data, 
            id: `offline-${Date.now()}`,
            _offline: true,
            items: data.items.map((item, idx) => ({
              ...item,
              id: `offline-item-${Date.now()}-${idx}`,
              status: 'pending'
            })),
            subtotal: data.items.reduce((sum, i) => sum + i.unit_price * i.quantity, 0),
            service_fee: 0,
            total: data.items.reduce((sum, i) => sum + i.unit_price * i.quantity, 0),
            is_closed: false,
            created_at: new Date().toISOString()
          },
          _offline: true 
        };
      }
      throw e;
    }
  },
  updateItemStatus: (orderId, itemId, status) => 
    api.put(`/orders/${orderId}/item/${itemId}/status`, { status }),
  // Ações protegidas: o payload leva também { pin, device_id } (components/Autorizacao.js).
  cancel: (orderId, payload) => api.patch(`/orders/${orderId}/cancel`, payload),
  // payload: { is_comp, comp_reason }
  comp: (orderId, payload) => api.patch(`/orders/${orderId}/comp`, payload),
  cancelItem: (orderId, itemId, payload) =>
    api.patch(`/orders/${orderId}/item/${itemId}/cancel`, payload),
  close: (orderId, payments) => api.post(`/orders/${orderId}/close`, { payments }),
  // Cobrança no caixa: cortesia por quantidade, desconto por item, pagamento parcial e estorno.
  // payload da cortesia: { is_courtesy, quantity?, reason }
  courtesy: (orderId, itemId, payload) =>
    api.patch(`/orders/${orderId}/item/${itemId}/courtesy`, payload),
  // payload: { quantity?, type: 'value'|'percent', value, reason, pin?, device_id? }
  discount: (orderId, itemId, payload) =>
    api.patch(`/orders/${orderId}/item/${itemId}/discount`, payload),
  removeDiscount: (orderId, itemId) => api.delete(`/orders/${orderId}/item/${itemId}/discount`),
  // Tirar/devolver os 10% (só presencial). payload: { reason_code, reason_text? }
  removeServiceFee: (orderId, payload) => api.post(`/orders/${orderId}/service-fee/remove`, payload),
  restoreServiceFee: (orderId) => api.post(`/orders/${orderId}/service-fee/restore`),
  // Delivery do site em dinheiro: saída do troco e volta do motoboy (troco_delivery.py).
  deliveryDispatch: (orderId) => api.post(`/orders/${orderId}/delivery/dispatch`),
  // method: só se o motoboy recebeu de outra forma. O valor é sempre o do servidor.
  deliveryReturn: (orderId, method) => api.post(`/orders/${orderId}/delivery/return`, ...(method ? [{ method }] : [])),
  // Entregas do site e acerto do motoboy por forma de pagamento.
  deliverySettlement: () => api.get('/deliveries/settlement'),
  // payload: { payments: [{method, amount}], amount } ou { payments, items: [{item_id, quantity}] }
  partialPayment: (orderId, payload) => api.post(`/orders/${orderId}/partial-payments`, payload),
  // payload: { reason, pin?, device_id? }
  reversePartial: (orderId, partialId, payload) =>
    api.post(`/orders/${orderId}/partial-payments/${partialId}/reverse`, payload),
};

// Promoções gerenciais (só admin cria/edita/desliga; "active" serve à tela de lançamento)
// Reservas (backend/reservations.py)
export const reservationsAPI = {
  list: (date, status) => api.get('/reservations', { params: { date, status } }),
  pending: () => api.get('/reservations', { params: { status: 'pending' } }),
  occupancy: (date) => api.get('/reservations/occupancy', { params: { date } }),
  upcoming: (hours = 2) => api.get('/reservations/upcoming', { params: { hours } }),
  create: (data) => api.post('/reservations', data),
  update: (id, data) => api.put(`/reservations/${id}`, data),
  setStatus: (id, status, note, extra = {}) => api.patch(`/reservations/${id}/status`, { status, note, ...extra }),
  getSettings: () => api.get('/reservations/settings'),
  saveSettings: (data) => api.put('/reservations/settings', data),
};

// Horário único da loja (backend/store_hours.py): delivery, retirada e reservas
export const storeHoursAPI = {
  get: () => api.get('/settings/store-hours'),
  save: (data) => api.put('/settings/store-hours', data),
};

// Bairros e taxas de entrega do pedido direto (backend/delivery_zones.py)
export const deliveryZonesAPI = {
  list: () => api.get('/delivery-zones'),
  create: (data) => api.post('/delivery-zones', data),
  update: (id, data) => api.put(`/delivery-zones/${id}`, data),
  remove: (id) => api.delete(`/delivery-zones/${id}`),
  // Entrega ligada, pedido mínimo e maior troco.
  getSettings: () => api.get('/delivery-settings'),
  saveSettings: (data) => api.put('/delivery-settings', data),
  // PR 3: botão do Caixa (código entrega_ligar): só liga ou desliga, com registro.
  setEnabled: (enabled) => api.put('/delivery-settings/ativa', { enabled }),
  history: () => api.get('/delivery-settings/historico'),
};

export const promotionsAPI = {
  list: () => api.get('/promotions'),
  getCombo: () => api.get('/promotions/combo'),
  saveCombo: (data) => api.put('/promotions/combo', data),
  active: (channel = 'salao') => api.get('/promotions/active', { params: { channel } }),
  create: (data) => api.post('/promotions', data),
  update: (id, data) => api.put(`/promotions/${id}`, data),
  setActive: (id, isActive) => api.patch(`/promotions/${id}/active`, { is_active: isActive }),
};

// Cupons e pontos do site (backend/fidelidade.py). Só admin.
export const loyaltyAPI = {
  getConfig: () => api.get('/fidelidade/config'),
  saveConfig: (data) => api.put('/fidelidade/config', data),
  listCoupons: () => api.get('/fidelidade/cupons'),
  createCoupon: (data) => api.post('/fidelidade/cupons', data),
  updateCoupon: (id, data) => api.put(`/fidelidade/cupons/${id}`, data),
  listRewards: () => api.get('/fidelidade/recompensas'),
  createReward: (data) => api.post('/fidelidade/recompensas', data),
  updateReward: (id, data) => api.put(`/fidelidade/recompensas/${id}`, data),
  createExamples: () => api.post('/fidelidade/exemplos'),
  findAccounts: (telefone) => api.get('/fidelidade/contas', { params: { telefone } }),
  resetPin: (telefone) => api.post(`/fidelidade/contas/${encodeURIComponent(telefone)}/zerar-pin`),
};

// Stock
export const stockAPI = {
  getAll: () => api.get('/stock'),
  create: (data) => api.post('/stock', data),
  update: (id, data) => api.put(`/stock/${id}`, data),
  getAlerts: () => api.get('/stock/alerts'),
  getUsage: (id) => api.get(`/stock/${id}/usage`),
  // Exclusão lógica: insumo usado em receita exige confirm=true.
  delete: (id, reason, confirm = false) => api.delete(`/stock/${id}`, { data: { reason, confirm } }),
  getDeleted: () => api.get('/stock/deleted'),
  restore: (id, reason) => api.post(`/stock/${id}/restore`, { reason: reason || null }),
  getDeductionFailures: () => api.get('/stock/deduction-failures'),
  resolveDeductionFailure: (id) => api.post(`/stock/deduction-failures/${id}/resolve`),
  // Baixa automática das vendas e entrada por nota, voz ou texto (estoque_auto.py).
  consumo: () => api.get('/estoque/consumo', { timeout: 60000 }),
  salvarConsumo: (data) => api.put('/estoque/consumo', data),
  salvarRefriPadrao: (id) => api.put('/estoque/refri-padrao', { stock_item_id: id }),
  interpretar: (data) => api.post('/estoque/entradas/interpretar', data),
  darEntrada: (data) => api.post('/estoque/entradas', data),
  entradas: (params) => api.get('/estoque/entradas', { params }),
  desfazerEntrada: (id) => api.post(`/estoque/entradas/${id}/desfazer`),
};

// Cash Register
export const cashRegisterAPI = {
  getCurrent: () => api.get('/cash-register/current'),
  open: (data) => api.post('/cash-register/open', data),
  close: (data) => api.post('/cash-register/close', data),
  withdrawal: (data) => api.post('/cash-register/withdrawal', data),
  deposit: (data) => api.post('/cash-register/deposit', data),
};

// Invoices
export const invoicesAPI = {
  getAll: () => api.get('/invoices'),
  create: (data) => api.post('/invoices', data),
};

// Reports
export const reportsAPI = {
  getSales: (period) => api.get('/reports/sales', { params: { period } }),
  getProfit: (period) => api.get('/reports/profit', { params: { period } }),
  getSalesByTable: (period) => api.get('/reports/sales-by-table', { params: { period } }),
  // start/end: 'AAAA-MM-DD' (datas do restaurante, inclusive)
  getPromotions: (start, end) => api.get('/reports/promotions', { params: { start, end } }),
};

// Recipes (CMV)
export const recipesAPI = {
  getAll: () => api.get('/recipes'),
  getByProduct: (productId) => api.get(`/recipes/by-product/${productId}`),
  get: (id) => api.get(`/recipes/${id}`),
  create: (data) => api.post('/recipes', data),
  update: (id, data) => api.put(`/recipes/${id}`, data),
  delete: (id) => api.delete(`/recipes/${id}`),
  unitCheck: () => api.get('/recipes/unit-check'),
};

// CMV
export const cmvAPI = {
  getProductCmv: (productId) => api.get(`/products/${productId}/cmv`),
  getReport: () => api.get('/cmv/report'),
};

// Financeiro (só admin): despesas, folha, recebíveis, saldo e relatórios
export const financeAPI = {
  listExpenses: (params) => api.get('/finance/expenses', { params }),
  createExpense: (data) => api.post('/finance/expenses', data),
  payExpense: (id, data) => api.post(`/finance/expenses/${id}/pay`, data),
  updateExpense: (id, data) => api.patch(`/finance/expenses/${id}`, data),
  cancelExpense: (id, motivo) => api.post(`/finance/expenses/${id}/cancel`, { motivo }),
  reopenExpense: (id, motivo) => api.post(`/finance/expenses/${id}/reopen`, { motivo }),
  // Upload com fetch (como as fotos de tarefas): o Content-Type JSON global do axios quebraria o multipart.
  uploadReceipt: async (id, file) => {
    const form = new FormData();
    form.append('arquivo', file);
    const base = String(api.defaults.baseURL || '').replace(/\/$/, '');
    const res = await fetchComSessao(`${base}/finance/expenses/${encodeURIComponent(id)}/receipts`, {
      method: 'POST',
      body: form,
      cache: 'no-store',
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error('upload');
      err.response = { status: res.status, data };
      throw err;
    }
    return { data };
  },
  // Notas de compra: ler o QR (a consulta à SEFAZ pode levar alguns segundos), gravar e listar.
  scanPurchase: (codigo) => api.post('/finance/purchases/scan', { codigo }, { timeout: 20000 }),
  createPurchase: (data) => api.post('/finance/purchases', data),
  listPurchases: (params) => api.get('/finance/purchases', { params }),
  receiptUrl: (expenseId, receiptId) => `/finance/expenses/${expenseId}/receipts/${receiptId}`,
  getPayroll: (mes) => api.get('/finance/payroll', { params: { mes } }),
  listProfiles: () => api.get('/finance/payroll/profiles', { params: { limit: 200 } }),
  createProfile: (data) => api.post('/finance/payroll/profiles', data),
  updateProfile: (id, data) => api.put(`/finance/payroll/profiles/${id}`, data),
  profileOpenEntries: (id) => api.get(`/finance/payroll/profiles/${id}/open-entries`),
  deactivateProfile: (id, data) => api.post(`/finance/payroll/profiles/${id}/deactivate`, data),
  activateProfile: (id) => api.post(`/finance/payroll/profiles/${id}/activate`),
  updateReceivable: (id, data) => api.patch(`/finance/receivables/${id}`, data),
  audit: (entidade, entidadeId) => api.get('/finance/audit', { params: { entidade, entidade_id: entidadeId, limit: 50 } }),
  generateMonth: (mes) => api.post('/finance/generate-month', null, { params: { mes } }),
  listReceivables: (params) => api.get('/finance/receivables', { params }),
  syncReceivables: () => api.post('/finance/receivables/sync'),
  receive: (id, data) => api.post(`/finance/receivables/${id}/receive`, data),
  addSnapshot: (data) => api.post('/finance/cash-balance', data),
  listSnapshots: () => api.get('/finance/cash-balance', { params: { limit: 5 } }),
  getSettings: () => api.get('/finance/settings'),
  saveSettings: (data) => api.put('/finance/settings', data),
  report: (name, params) => api.get(`/finance/reports/${name}`, { params, timeout: 60000 }),
};

// Productions
export const productionsAPI = {
  getAll: () => api.get('/productions'),
  create: (data) => api.post('/productions', data),
  getDashboard: () => api.get('/productions/dashboard'),
};

// Production Recipes (fórmulas de produção)
export const productionRecipesAPI = {
  getAll: () => api.get('/production-recipes'),
  getByStock: (stockId) => api.get(`/production-recipes/by-stock/${stockId}`),
  get: (id) => api.get(`/production-recipes/${id}`),
  create: (data) => api.post('/production-recipes', data),
  update: (id, data) => api.put(`/production-recipes/${id}`, data),
  delete: (id) => api.delete(`/production-recipes/${id}`),
};

// Integração NostFood (iFood / 99) e avisos do KDS
const NOSTFOOD = '/integrations/nostfood';
export const nostfoodAPI = {
  status: () => api.get(`${NOSTFOOD}/status`),
  simulate: (data) => api.post(`${NOSTFOOD}/simular`, data || {}),
  unlinked: () => api.get(`${NOSTFOOD}/produtos-sem-ligacao`),
  links: () => api.get(`${NOSTFOOD}/ligacoes`),
  link: (data) => api.post(`${NOSTFOOD}/ligar-produto`, data),
  losses: (params) => api.get(`${NOSTFOOD}/perdas`, { params }),
  deleteTests: () => api.delete(`${NOSTFOOD}/testes`),
  notReceived: (orderId, payload) => api.post(`${NOSTFOOD}/pedidos/${orderId}/nao-recebido`, payload),
};

export const kdsAPI = {
  getCancelled: () => api.get(`${NOSTFOOD}/kds/cancelados`),
  ackCancel: (orderId, station) =>
    api.post(`${NOSTFOOD}/pedidos/${orderId}/cancelamento/ciente`, { station }),
  ackObservation: (orderId, obsId, station) =>
    api.post(`/orders/${orderId}/observacao/${obsId}/ciente`, { station }),
};

// Listen for online event to sync
if (typeof window !== 'undefined') {
  window.addEventListener('online', async () => {
    console.log('Back online, syncing pending orders...');
    const result = await syncPendingOrders();
    if (result.synced > 0) {
      console.log(`Synced ${result.synced} orders`);
    }
  });
}

export default api;
