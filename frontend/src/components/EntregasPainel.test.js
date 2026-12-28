import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { AvisoBebidas, AvisoCobranca, EntregaAcoes, EntregasPainel } from './EntregasPainel';
import { ordersAPI } from '../lib/api';

jest.mock('../lib/api', () => ({ __esModule: true, ordersAPI: {
  deliveryDispatch: jest.fn(), deliveryReturn: jest.fn(), deliverySettlement: jest.fn() } }));
jest.mock('./ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('./ui/dialog', () => {
  const P = ({ children }) => <div>{children}</div>;
  return { Dialog: ({ open, children }) => (open ? <div>{children}</div> : null), DialogContent: P, DialogHeader: P, DialogTitle: P, DialogDescription: P };
});
jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const PEDIDO = { id: 'w1', order_code: 'EM-0007', order_number: 15, customer_name: 'Ana', source: 'online', origin: 'web', delivery_type: 'delivery',
  payment_method: 'credit', total: 73, status: 'ready', step: 'ready', is_closed: false,
  charge: { text: 'COBRAR R$ 73,00 — crédito na maquininha', amount: 73, collect: true } };
const NA_RUA = { ...PEDIDO, delivery_out_at: '2026-12-26T22:00:00Z', delivery_out_by_name: 'Carla' };
let caixa; let root;
const q = (id) => caixa.querySelector(`[data-testid="${id}"]`);
const render = (el) => act(async () => { root.render(el); });
beforeEach(() => {
  jest.clearAllMocks();
  ordersAPI.deliveryDispatch.mockResolvedValue({}); ordersAPI.deliveryReturn.mockResolvedValue({});
  caixa = document.createElement('div'); root = createRoot(caixa);
});
afterEach(() => act(() => root.unmount()));

test('o aviso é o texto do servidor, inteiro', async () => {
  await render(<AvisoCobranca order={PEDIDO} />);
  expect(q('aviso-cobranca').textContent).toBe('COBRAR R$ 73,00 — crédito na maquininha');
});

test('bebidas que o caixa pega: texto inteiro no cartão da entrega; sem bebida, nada', async () => {
  await render(<AvisoBebidas order={PEDIDO} />);
  expect(q('aviso-bebidas')).toBeNull();
  const pick_drinks = 'PEGAR BEBIDAS: 1x Coca-Cola 350ml';
  ordersAPI.deliverySettlement.mockResolvedValue({ data: { register_open: true, waiting: [{ ...PEDIDO, pick_drinks }], out: [], to_receive: [], received: [] } });
  await render(<EntregasPainel pedidos={[PEDIDO]} register={{}} onMudou={() => {}} />);
  await act(async () => q('entregas-btn').click());
  expect(q('aviso-bebidas').textContent).toBe(pick_drinks);
});

test('cartão: saiu, voltou e pagou de outra forma, sem digitar valor', async () => {
  await render(<EntregaAcoes order={PEDIDO} register={{ id: 'r1' }} />);
  await act(async () => q('entrega-saiu').click());
  expect(ordersAPI.deliveryDispatch).toHaveBeenCalledWith('w1');
  await render(<EntregaAcoes order={NA_RUA} register={{ id: 'r1' }} />);
  await act(async () => q('entrega-voltou').click());
  expect(ordersAPI.deliveryReturn).toHaveBeenLastCalledWith('w1', undefined);
  await act(async () => q('outra-forma').click());
  await act(async () => q('voltou-debit').click());
  expect(ordersAPI.deliveryReturn).toHaveBeenLastCalledWith('w1', 'debit');
  expect(caixa.querySelector('input')).toBeNull();
});

test('já pago: nada a cobrar nem outra forma; "cartão" antigo pergunta o tipo', async () => {
  await render(<EntregaAcoes order={{ ...NA_RUA, payment_method: 'pix_online', charge: { text: 'PAGO VIA PIX — NÃO COBRAR NADA DO CLIENTE', collect: false } }} register={{}} />);
  expect(q('entrega-voltou').textContent).toBe('Motoboy voltou · entregue');
  expect(q('outra-forma')).toBeNull();
  await render(<EntregaAcoes order={{ ...NA_RUA, payment_method: 'card' }} register={{}} />);
  expect(q('entrega-voltou')).toBeNull();
  expect(q('voltou-credit')).toBeTruthy();
});

test('painel: para sair, na rua e acerto com uma linha por forma', async () => {
  ordersAPI.deliverySettlement.mockResolvedValue({ data: { register_open: true, waiting: [PEDIDO], out: [{ ...NA_RUA, id: 'w2' }],
    to_receive: [{ label: 'Crédito', orders: 1, amount: 73 }],
    received: [{ label: 'Dinheiro', orders: 2, amount: 90 }, { label: 'Voucher Alelo', orders: 1, amount: 40 }] } });
  await render(<EntregasPainel pedidos={[PEDIDO, NA_RUA]} register={{ id: 'r1' }} />);
  expect(q('entregas-btn').textContent).toMatch(/Entregas \(2\)/);
  await act(async () => q('entregas-btn').click());
  expect(q('entregas-para-sair').textContent).toMatch(/Nº 15 · EM-0007 · Ana.*COBRAR R\$ 73,00 — crédito/);
  expect(q('acerto-falta').textContent).toMatch(/Crédito \(1\)/);
  expect(q('acerto-recebido').textContent).toMatch(/Dinheiro \(2\).*Voucher Alelo \(1\)/);
});
