// Pedido do site no Caixa: fecha pelo pagamento normal, com a forma certa; plataforma continua no repasse.
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import CashierPage from './CashierPage';

let mockPedidos;
let mockCaixa;
const mockFechar = jest.fn(() => Promise.resolve({ data: {} }));
const mockFetch = jest.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve({}) }));
jest.mock('../lib/socket', () => ({ __esModule: true, default: {
  connect: () => {}, ensureConnected: () => {}, on: () => {}, off: () => {},
  status: () => ({ connected: true, offlineSince: null }), onStatusChange: () => () => {}, onConnect: () => () => {},
} }));
jest.mock('../lib/kdsSound', () => ({ useKdsSound: () => ({ blocked: false, play: () => Promise.resolve(true), enable: () => {} }) }));
jest.mock('../lib/api', () => ({
  __esModule: true, default: {}, fetchComSessao: (...a) => mockFetch(...a),
  ordersAPI: { getOpen: () => Promise.resolve({ data: mockPedidos }), close: (...a) => mockFechar(...a) },
  tablesAPI: { getAll: () => Promise.resolve({ data: [] }) },
  cashRegisterAPI: { getCurrent: () => Promise.resolve({ data: mockCaixa }) },
  invoicesAPI: {}, productsAPI: {}, nostfoodAPI: {},
}));
jest.mock('../lib/utils', () => ({ cn: (...a) => a.filter(Boolean).join(' '), formatCurrency: (v) => `R$ ${Number(v || 0).toFixed(2)}`, formatDate: (d) => d }));
jest.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ user: { role: 'cashier', codigos: ['caixa', 'pedidos_online'] } }) }));
jest.mock('sonner', () => ({ toast: { success: () => {}, error: () => {}, info: () => {} } }));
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
jest.mock('../components/OnlineOrderAlert', () => () => null);
jest.mock('../components/TaxaServico', () => ({ TaxaServicoControle: () => null, DezRetirados: () => null }));
jest.mock('../components/ContagemGaveta', () => ({ ContagemGaveta: () => null, HistoricoCaixa: () => null, conferirContagem: () => ({ pronto: false }) }));
jest.mock('../components/CashierBilling', () => ({
  BillingSummary: () => null, CourtesyDialog: () => null, DiscountDialog: () => null, ItemBillingActions: () => null,
  ItemBillingInfo: () => null, PartialPaymentDialog: () => null, PartialPaymentsList: () => null,
  isSalonBilling: () => false, preBillLineExtras: () => '',
}));
jest.mock('../components/OrderHeader', () => ({ OrderHeader: ({ order }) => <b>{order.id}</b> }));
jest.mock('../components/ui/card', () => ({ Card: ({ children, ...p }) => <div {...p}>{children}</div>, CardContent: (p) => mockPassa(p), CardHeader: (p) => mockPassa(p), CardTitle: (p) => mockPassa(p) }));
jest.mock('../components/ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('../components/ui/badge', () => ({ Badge: (p) => mockPassa(p) }));
jest.mock('../components/ui/input', () => ({ Input: (p) => <input {...p} /> }));
jest.mock('../components/ui/label', () => ({ Label: (p) => mockPassa(p) }));
jest.mock('../components/ui/scroll-area', () => ({ ScrollArea: (p) => mockPassa(p) }));
// Um botão por opção: dá para ler a forma escolhida e trocar.
jest.mock('../components/ui/select', () => ({
  Select: ({ value, onValueChange }) => (
    <span data-testid="forma" data-valor={value}><button data-testid="debito" onClick={() => onValueChange('debit')} /></span>),
  SelectContent: () => null, SelectItem: () => null, SelectTrigger: () => null, SelectValue: () => null }));
jest.mock('../components/ui/dialog', () => ({ Dialog: () => null, DialogContent: () => null, DialogHeader: () => null, DialogTitle: () => null, DialogDescription: () => null, DialogFooter: () => null }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const SITE = { id: 'p1', source: 'online', origin: 'web', platform: 'other', status: 'ready', is_closed: false, delivery_type: 'delivery',
  payment_method: 'pix', total: 73, created_at: '2026-12-25T20:00:00Z', items: [] };
let container;
let root;
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const abrir = async (pedido, caixa = { id: 'cx', is_open: true }) => {
  mockPedidos = [pedido];
  mockCaixa = caixa;
  await act(async () => { root.render(<CashierPage />); });
  await act(async () => { q(`order-card-${pedido.id}`).click(); });
};
beforeEach(() => {
  jest.clearAllMocks();
  window.confirm = () => false;
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});
afterEach(() => { act(() => root.unmount()); container.remove(); });

test('site no Pix: fecha pelo pagamento normal, já com Pix, e nunca pelo repasse', async () => {
  await abrir(SITE);
  expect(q('forma').dataset.valor).toBe('pix');
  expect(container.textContent).not.toContain('Aguardando repasse');
  await act(async () => { q('close-order-btn').click(); });
  expect(mockFechar).toHaveBeenCalledWith('p1', [{ method: 'pix', amount: 73 }]);
  expect(mockFetch).not.toHaveBeenCalled();
});

test('site no cartão: só fecha depois de escolher crédito ou débito', async () => {
  await abrir({ ...SITE, payment_method: 'card' });
  expect(q('choose-card-type')).toBeTruthy();
  expect(q('close-order-btn').disabled).toBe(true);
  await act(async () => { q('debito').click(); });
  expect(q('choose-card-type')).toBeNull();
  await act(async () => { q('close-order-btn').click(); });
  expect(mockFechar).toHaveBeenCalledWith('p1', [{ method: 'debit', amount: 73 }]);
});

test('site retirada em dinheiro fecha normal; entrega em dinheiro fica só no quadro do motoboy', async () => {
  await abrir({ ...SITE, payment_method: 'cash', delivery_type: 'retirada' });
  expect(q('forma').dataset.valor).toBe('cash');
  expect(q('close-order-btn').disabled).toBe(false);
  act(() => root.unmount());
  root = createRoot(container);
  await abrir({ ...SITE, payment_method: 'cash' });
  expect(q('troco-saiu')).toBeTruthy();
  expect(q('close-order-btn')).toBeNull();
});

test('site sem caixa aberto não fecha', async () => {
  mockPedidos = [SITE];
  mockCaixa = null;
  await act(async () => { root.render(<CashierPage />); });
  expect(q('close-order-btn')).toBeNull();
});

test.each([
  ['iFood digitado', { origin: undefined, platform: 'ifood' }],
  ['99 digitado', { origin: undefined, platform: '99food' }],
  ['NostFood pago', { origin: 'nostfood', external_source: 'nostfood', payment_status: 'paid_online' }],
  ['site de teste', { is_test: true }],
])('%s continua em aguardando repasse', async (_, extra) => {
  await abrir({ ...SITE, ...extra });
  expect(q('close-order-btn').textContent).toContain('Aguardando Repasse');
  await act(async () => { q('close-order-btn').click(); });
  expect(mockFetch.mock.calls[0][0]).toContain('/api/orders/p1/complete-online');
  expect(mockFechar).not.toHaveBeenCalled();
});

test('NostFood a cobrar na entrega continua no fechamento em dinheiro', async () => {
  await abrir({ ...SITE, origin: 'nostfood', external_source: 'nostfood', payment_status: 'to_collect' });
  expect(q('forma').dataset.valor).toBe('cash');
  expect(q('close-order-btn').textContent).toContain('Receber na Entrega e Fechar');
});
