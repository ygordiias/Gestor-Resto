import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { TrocoDelivery, TrocosPendentes, contasDoTroco, pagaEmDinheiroNaEntrega } from './TrocoDelivery';
import { ordersAPI } from '../lib/api';

jest.mock('../lib/api', () => ({ __esModule: true, ordersAPI: {
  deliveryDispatch: jest.fn(() => Promise.resolve({ data: {} })), deliveryReturn: jest.fn(() => Promise.resolve({ data: {} })) } }));
jest.mock('./ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container; let root;
beforeEach(() => { jest.clearAllMocks(); container = document.createElement('div'); root = createRoot(container); });
afterEach(() => act(() => root.unmount()));
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const txt = (id) => q(id).textContent.replace(/\s+/g, ' ');
const PEDIDO = { id: 'w1', source: 'online', origin: 'web', delivery_type: 'delivery', payment_method: 'cash',
  total: 73, change_for: 100, is_closed: false, status: 'ready' };

test('contas e quem tem troco do motoboy', () => {
  expect(contasDoTroco(PEDIDO)).toEqual({ troco: 27, recebido: 100 });
  expect(contasDoTroco({ ...PEDIDO, change_for: null })).toEqual({ troco: 0, recebido: 73 });
  expect(pagaEmDinheiroNaEntrega(PEDIDO)).toBe(true);
  for (const extra of [{ payment_method: 'pix' }, { delivery_type: 'retirada' }, { origin: 'ifood' }, { external_source: 'nostfood' }]) {
    expect(pagaEmDinheiroNaEntrega({ ...PEDIDO, ...extra })).toBe(false);
  }
});

test('antes de sair: levar R$ 27 e "Saiu para entrega"', async () => {
  const onDone = jest.fn();
  act(() => root.render(<TrocoDelivery order={PEDIDO} register={{ id: 'r1' }} onDone={onDone} />));
  expect(txt('troco-levar')).toMatch(/27,00/);
  expect(txt('troco-saiu')).toMatch(/tirar R\$ ?27,00 da gaveta/);
  await act(async () => q('troco-saiu').click());
  expect(ordersAPI.deliveryDispatch).toHaveBeenCalledWith('w1');
  expect(onDone).toHaveBeenCalled();
});

test('na rua: pendente e "Motoboy voltou · receber R$ 100"; sem caixa aberto não deixa', async () => {
  const fora = { ...PEDIDO, delivery_cash: { status: 'out', change_amount: 27, out_at: '2026-12-18T22:00:00Z', out_by_name: 'Caixa Ana' } };
  act(() => root.render(<TrocoDelivery order={fora} register={{ id: 'r1' }} onDone={jest.fn()} />));
  expect(txt('troco-na-rua')).toMatch(/27,00 de troco \(Caixa Ana\)/);
  expect(txt('troco-voltou')).toMatch(/receber R\$ ?100,00/);
  await act(async () => q('troco-voltou').click());
  expect(ordersAPI.deliveryReturn).toHaveBeenCalledWith('w1');
  act(() => root.render(<TrocoDelivery order={fora} register={null} />));
  expect(q('troco-voltou').disabled).toBe(true);
});

test('fechamento lista os trocos pendentes', () => {
  act(() => root.render(<TrocosPendentes resumo={{ count: 1, total: 27, items: [
    { order_id: 'w1', label: 'Pedido 15', customer: 'Ana', change: 27, out_at: '2026-12-18T22:00:00Z' }] }} />));
  expect(txt('trocos-pendentes')).toMatch(/Troco de delivery pendente: 1 · R\$ ?27,00 fora da gaveta/);
  expect(txt('trocos-pendentes')).toMatch(/Pedido 15 · Ana · troco R\$ ?27,00/);
});
