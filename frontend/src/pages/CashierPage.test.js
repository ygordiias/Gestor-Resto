// Pedido online novo no Caixa: aparece na hora, com som e aviso, e depois de uma queda da conexão.
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import CashierPage from './CashierPage';
import { REPEAT_MS } from '../lib/onlineOrderAlerts';

let mockPedidos;
let mockCaixa;
let mockBuscas;
const mockSons = [];
const mockEventos = {};
const mockConectar = new Set();
jest.mock('../lib/socket', () => ({
  __esModule: true,
  default: {
    connect: () => {}, ensureConnected: () => {},
    on: (e, fn) => { mockEventos[e] = fn; }, off: (e) => { delete mockEventos[e]; },
    status: () => ({ connected: true, offlineSince: null }),
    onStatusChange: () => () => {},
    onConnect: (fn) => { mockConectar.add(fn); return () => mockConectar.delete(fn); },
  },
}));
jest.mock('../lib/kdsSound', () => ({
  useKdsSound: () => ({ blocked: false, play: (k) => { mockSons.push(k); return Promise.resolve(true); }, enable: () => {} }),
}));
jest.mock('../lib/api', () => ({
  __esModule: true, default: {},
  ordersAPI: { getOpen: () => { mockBuscas += 1; return mockPedidos(); } },
  tablesAPI: { getAll: () => Promise.resolve({ data: [] }) },
  cashRegisterAPI: { getCurrent: () => Promise.resolve({ data: mockCaixa }) },
  invoicesAPI: {}, productsAPI: {}, nostfoodAPI: {},
}));
jest.mock('../lib/utils', () => ({ cn: (...a) => a.filter(Boolean).join(' '), formatCurrency: (v) => `R$ ${Number(v || 0).toFixed(2)}`, formatDate: (d) => d }));
jest.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ user: { role: 'cashier', codigos: ['caixa', 'pedidos_online'] } }) }));
jest.mock('sonner', () => ({ toast: { success: () => {}, error: () => {} } }));
const mockPassa = ({ children }) => <div>{children}</div>;
jest.mock('../components/Layout', () => (p) => mockPassa(p));
jest.mock('../components/FinancialModulesPanel', () => () => null);
jest.mock('../components/CashierItemsDialog', () => () => null);
jest.mock('../components/SplitBill', () => () => null);
jest.mock('../components/Calculator', () => () => null);
jest.mock('../components/MoveDialogs', () => ({ MergeOrderDialog: () => null, TableMoveDialog: () => null }));
jest.mock('../components/PlatformTotals', () => ({ __esModule: true, default: () => null, hasPlatformBreakdown: () => false }));
jest.mock('../components/AddObservationDialog', () => () => null);
jest.mock('../components/CustomerPhone', () => () => null);
jest.mock('../components/CopySiteOrderLink', () => () => null);
jest.mock('../components/ItemOptions', () => () => null);
jest.mock('../components/TaxaServico', () => ({ TaxaServicoControle: () => null, DezRetirados: () => null }));
jest.mock('../components/ContagemGaveta', () => ({
  ContagemGaveta: () => null, HistoricoCaixa: () => null, conferirContagem: () => ({ pronto: false }),
}));
jest.mock('../components/CashierBilling', () => ({
  BillingSummary: () => null, CourtesyDialog: () => null, DiscountDialog: () => null, ItemBillingActions: () => null,
  ItemBillingInfo: () => null, PartialPaymentDialog: () => null, PartialPaymentsList: () => null,
  isSalonBilling: () => false, preBillLineExtras: () => '',
}));
jest.mock('../components/OnlineOrderBadge', () => ({
  OnlineOrderBadge: () => null, orderDisplayLabel: (o) => o.order_code || o.id, itemDisplayName: (i) => i.product_name,
  isOnlineOrder: (o) => o.source === 'online', isCollectOnDelivery: () => false, isPlatformSettled: () => false, isSiteOrder: () => false, owesCash: () => false,
}));
jest.mock('../components/OrderHeader', () => ({ OrderHeader: ({ order }) => <b>{order.order_code || order.id}</b> }));
// Os componentes de ui usam o alias "@/", que o Jest do projeto não resolve.
jest.mock('../components/ui/card', () => ({ Card: ({ children, ...p }) => <div {...p}>{children}</div>, CardContent: (p) => mockPassa(p), CardHeader: (p) => mockPassa(p), CardTitle: (p) => mockPassa(p) }));
jest.mock('../components/ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('../components/ui/badge', () => ({ Badge: (p) => mockPassa(p) }));
jest.mock('../components/ui/input', () => ({ Input: (p) => <input {...p} /> }));
jest.mock('../components/ui/label', () => ({ Label: (p) => mockPassa(p) }));
jest.mock('../components/ui/scroll-area', () => ({ ScrollArea: (p) => mockPassa(p) }));
jest.mock('../components/ui/select', () => ({ Select: () => null, SelectContent: () => null, SelectItem: () => null, SelectTrigger: () => null, SelectValue: () => null }));
jest.mock('../components/ui/dialog', () => ({ Dialog: () => null, DialogContent: () => null, DialogHeader: () => null, DialogTitle: () => null, DialogDescription: () => null, DialogFooter: () => null }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const pedido = (id, extra) => ({
  id, order_code: id.toUpperCase(), source: 'online', origin: 'web', status: 'pending', is_closed: false, delivery_type: 'delivery',
  total: 50, created_at: '2026-12-19T20:00:00Z', items: [{ id: `${id}-i`, product_name: 'Sansão', quantity: 2, unit_price: 25, status: 'pending' }], ...extra,
});
const abertos = (...lista) => { mockPedidos = () => Promise.resolve({ data: lista }); };

let container;
let root;
const abrir = async () => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(<CashierPage />); });
};
const fechar = () => { act(() => root.unmount()); container.remove(); };
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const botao = (texto) => [...container.querySelectorAll('button')].find((b) => b.textContent.trim() === texto);

beforeEach(async () => {
  sessionStorage.clear();
  mockSons.length = 0;
  mockBuscas = 0;
  mockCaixa = { id: 'cx', status: 'open' };
  abertos(pedido('antigo'));
  await abrir();
});
afterEach(() => { fechar(); jest.useRealTimers(); });

test('o que já estava aberto não avisa', () => {
  expect(q('order-card-antigo')).toBeTruthy();
  expect(q('online-order-alert')).toBeNull();
  expect(mockSons).toEqual([]);
});

test('new_online_order: pedido na lista, aviso e som, sem recarregar', async () => {
  abertos(pedido('antigo'), pedido('novo'));
  await act(async () => { mockEventos.new_online_order({ order_code: 'NOVO' }); });
  expect(q('order-card-novo')).toBeTruthy();
  expect(q('online-order-alert').textContent).toContain('Chegou pedido online');
  expect(q('online-order-alert-novo').textContent).toContain('Entrega · 2 itens · R$ 50.00');
  expect(mockSons).toEqual(['newOrder']);
});

test('socket caiu: ao reconectar busca de novo e avisa o que chegou no meio', async () => {
  abertos(pedido('antigo'), pedido('perdido', { origin: null, external_source: 'nostfood' }));
  const antes = mockBuscas;
  await act(async () => { mockConectar.forEach((fn) => fn()); });
  expect(mockBuscas).toBe(antes + 1);
  expect(q('online-order-alert-perdido')).toBeTruthy();
  expect(mockSons).toEqual(['newOrder']);
});

test('o som repete até dar Ciente, e o aviso não volta', async () => {
  jest.useFakeTimers();
  abertos(pedido('antigo'), pedido('novo'));
  await act(async () => { mockEventos.new_online_order({}); });
  await act(async () => { jest.advanceTimersByTime(REPEAT_MS); });
  expect(mockSons.length).toBe(2);
  await act(async () => { botao('Ciente').click(); });
  expect(q('online-order-alert')).toBeNull();
  await act(async () => { jest.advanceTimersByTime(REPEAT_MS * 3); });
  expect(mockSons.length).toBe(2);
});

test('"Ver pedido" abre o pedido e conta como ciente', async () => {
  abertos(pedido('antigo'), pedido('novo'));
  await act(async () => { mockEventos.new_online_order({}); });
  await act(async () => { botao('Ver pedido').click(); });
  expect(q('order-card-novo').className).toContain('ring-primary');
  expect(q('online-order-alert')).toBeNull();
});

test('pedido que chegou com o Caixa em outra tela avisa na volta', async () => {
  fechar();
  abertos(pedido('antigo'), pedido('novo'));
  await abrir();
  expect(q('online-order-alert-novo')).toBeTruthy();
  expect(q('online-order-alert-antigo')).toBeNull();
});

test('mesa, pedido digitado no caixa e pedido de teste não avisam', async () => {
  abertos(pedido('antigo'), pedido('mesa', { source: undefined, origin: undefined }),
    pedido('manual', { origin: undefined, platform: 'ifood' }), pedido('teste', { is_test: true }));
  await act(async () => { mockEventos.new_online_order({}); });
  expect(q('online-order-alert')).toBeNull();
  expect(mockSons).toEqual([]);
});

test('resposta atrasada não apaga o pedido novo', async () => {
  let soltar;
  mockPedidos = () => new Promise((r) => { soltar = () => r({ data: [pedido('antigo')] }); });
  await act(async () => { mockEventos.tables_updated(); });
  abertos(pedido('antigo'), pedido('novo'));
  await act(async () => { mockEventos.new_online_order({}); });
  await act(async () => { soltar(); });
  expect(q('order-card-novo')).toBeTruthy();
});

test('caixa ainda fechado também avisa', async () => {
  fechar();
  mockCaixa = null;
  abertos(pedido('antigo'), pedido('novo'));
  await abrir();
  expect(q('online-order-alert-novo')).toBeTruthy();
  expect(botao('Ver pedido')).toBeUndefined();
});
