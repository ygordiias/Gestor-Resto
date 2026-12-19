import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { TaxaServicoControle, DezRetirados } from './TaxaServico';
import { ordersAPI } from '../lib/api';
import { toast } from 'sonner';

jest.mock('../lib/api', () => ({ __esModule: true, ordersAPI: {
  removeServiceFee: jest.fn(() => Promise.resolve({ data: {} })), restoreServiceFee: jest.fn(() => Promise.resolve({ data: {} })) } }));
jest.mock('./ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('./ui/input', () => ({ Input: p => <input {...p} /> }));
jest.mock('./ui/dialog', () => ({
  Dialog: ({ open, children }) => (open ? <div>{children}</div> : null),
  DialogContent: ({ children, ...p }) => <div {...p}>{children}</div>,
  DialogHeader: ({ children }) => <div>{children}</div>,
  DialogFooter: ({ children }) => <div>{children}</div>,
  DialogTitle: ({ children }) => <h2>{children}</h2>,
  DialogDescription: ({ children }) => <p>{children}</p>,
}));
jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn(), info: jest.fn() } }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let container; let root;
beforeEach(() => { jest.clearAllMocks(); container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container); });
afterEach(() => { act(() => root.unmount()); container.remove(); });
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const digitar = (el, v) => {
  Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(el, v);
  el.dispatchEvent(new Event('input', { bubbles: true }));
};
const ORDER = { id: 'o1', service_fee: 10, is_closed: false };

test('tirar os 10% exige motivo; "Outro" exige texto', async () => {
  const onDone = jest.fn();
  act(() => root.render(<TaxaServicoControle order={ORDER} onDone={onDone} />));
  expect(q('dez-tirar').textContent).toMatch(/Tirar os 10%.*10,00/);
  act(() => q('dez-tirar').click());
  await act(async () => q('dez-confirmar').click());
  expect(toast.error).toHaveBeenCalledWith('Escolha o motivo');
  act(() => q('dez-motivo-outro').click());
  await act(async () => q('dez-confirmar').click());
  expect(toast.error).toHaveBeenCalledWith('Escreva o motivo');
  act(() => digitar(q('dez-texto'), ' cliente VIP '));
  await act(async () => q('dez-confirmar').click());
  expect(ordersAPI.removeServiceFee).toHaveBeenCalledWith('o1', { reason_code: 'outro', reason_text: 'cliente VIP' });
  expect(onDone).toHaveBeenCalled();
});

test('retirado: mostra quem, motivo e "Devolver os 10%"; comanda fechada não mostra nada', async () => {
  const order = { ...ORDER, service_fee: 0, service_fee_removal: { amount: 10, removed_by_name: 'Caixa Ana',
    removed_at: '2026-12-18T22:00:00Z', reason_code: 'demora', reason_label: 'Demora no atendimento' } };
  act(() => root.render(<TaxaServicoControle order={order} onDone={jest.fn()} />));
  expect(q('dez-retirado').textContent).toMatch(/10% retirados.*10,00.*Caixa Ana.*Demora no atendimento/);
  await act(async () => q('dez-devolver').click());
  expect(ordersAPI.restoreServiceFee).toHaveBeenCalledWith('o1');
  act(() => root.render(<TaxaServicoControle order={{ ...order, is_closed: true }} />));
  expect(container.innerHTML).toBe('');
});

test('lista "10% retirados" do fechamento com total, comanda, quem e motivo', () => {
  act(() => root.render(<DezRetirados resumo={{ count: 2, total: 20, items: [
    { order_id: 'a', at: '1', order_label: 'Mesa 7', amount: 10, by: 'Caixa Ana', reason: 'Demora no atendimento' },
    { order_id: 'b', at: '2', order_label: 'Mesa 9', amount: 10, by: 'Caixa Ana', reason: 'cliente VIP' }] }} />));
  expect(q('dez-retirados').textContent).toMatch(/10% retirados: 2 · total R\$\s?20,00/);
  expect(q('dez-retirados').textContent).toMatch(/Mesa 9 · R\$\s?10,00 · Caixa Ana · cliente VIP/);
  act(() => root.render(<DezRetirados resumo={{ count: 0, total: 0, items: [] }} />));
  expect(container.innerHTML).toBe('');
});
