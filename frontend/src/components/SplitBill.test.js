import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import SplitBill from './SplitBill';
import Calculator from './Calculator';

jest.mock('../lib/api', () => ({ __esModule: true, default: { post: jest.fn(() => Promise.resolve({ data: {} })), delete: jest.fn() } }));
// Os componentes de ui usam o alias "@/", que o Jest do projeto não resolve.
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
jest.mock('../lib/orderIdentity', () => ({ orderTitle: o => `Pedido ${o?.id}` }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  document.body.innerHTML = '';
});

const text = () => document.body.textContent.replace(/\s+/g, ' ');

test('sem divisão: mostra a prévia com o centavo na 1ª parte', () => {
  const order = { id: 'o-1', total: 100.01, paid_amount: 0 };
  act(() => root.render(<SplitBill order={order} register={{ id: 'r' }} onChanged={jest.fn()} onUseLastPart={jest.fn()} />));
  const input = container.querySelector('[data-testid="split-people"]');
  act(() => {
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
    setter.call(input, '3');
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  expect(text()).toMatch(/R\$\s33,35 \+ R\$\s33,33 \+ R\$\s33,33/);
  expect(text()).toContain('o centavo que sobra fica na 1ª parte');
});

test('divisão gravada: partes pagas e a última vai para o fechamento', () => {
  const onUseLastPart = jest.fn();
  const order = {
    id: 'o-1', total: 100.01, paid_amount: 66.68,
    split_plan: { people: 3, parts: [
      { index: 1, amount: 33.35, status: 'paid' },
      { index: 2, amount: 33.33, status: 'open' },
      { index: 3, amount: 33.33, status: 'paid' }] },
  };
  act(() => root.render(<SplitBill order={order} register={{ id: 'r' }} onChanged={jest.fn()} onUseLastPart={onUseLastPart} />));
  expect(text()).toContain('Parte 1 de 3');
  expect(container.querySelectorAll('[data-testid^="split-pay-"]').length).toBe(0);
  act(() => container.querySelector('[data-testid="split-last-2"]').click());
  expect(onUseLastPart).toHaveBeenCalledWith(33.33);
});

test('conta mudou depois da divisão: pede para dividir de novo', () => {
  const order = { id: 'o-1', total: 120, paid_amount: 0,
    split_plan: { people: 2, parts: [{ index: 1, amount: 50.01, status: 'open' }, { index: 2, amount: 50, status: 'open' }] } };
  act(() => root.render(<SplitBill order={order} register={{ id: 'r' }} onChanged={jest.fn()} onUseLastPart={jest.fn()} />));
  expect(text()).toContain('A conta mudou depois da divisão: divida de novo');
});

test('calculadora pelo teclado e "usar este valor"', () => {
  const onUse = jest.fn();
  act(() => root.render(<Calculator open onOpenChange={jest.fn()} onUse={onUse} />));
  const type = key => act(() => { window.dispatchEvent(new KeyboardEvent('keydown', { key })); });
  ['4', '3', ',', '2', '*', '2', 'Enter'].forEach(type);
  expect(document.querySelector('[data-testid="calc-result"]').textContent).toBe('86,4');
  act(() => document.querySelector('[data-testid="calc-use"]').click());
  expect(onUse).toHaveBeenCalledWith(86.4);
});

test('juntar: só comandas do salão abertas e diferentes da atual', () => {
  const { mergeCandidates } = require('./MoveDialogs');
  const atual = { id: 'a' };
  const lista = [atual, { id: 'b' }, { id: 'c', source: 'online' }, { id: 'd', external_source: 'nostfood' },
    { id: 'e', is_closed: true }, { id: 'f', delivery_type: 'delivery' }, { id: 'g', order_type: 'counter' }];
  expect(mergeCandidates(lista, atual).map(o => o.id)).toEqual(['b', 'g']);
});

test('mesas: livres para transferir; ocupadas só para quem pode juntar', () => {
  const { TableMoveDialog } = require('./MoveDialogs');
  const tables = [{ id: 't1', number: 1, status: 'occupied' }, { id: 't2', number: 2, status: 'available' },
    { id: 't3', number: 3, status: 'occupied' }, { id: 't4', number: 4, status: 'cleaning' }];
  act(() => root.render(<TableMoveDialog open table={tables[0]} tables={tables} canMerge={false} onOpenChange={jest.fn()} />));
  expect(document.querySelector('[data-testid="move-target-2"]')).not.toBeNull();
  expect(document.querySelector('[data-testid="move-target-3"]')).toBeNull();
  expect(document.querySelector('[data-testid="move-target-4"]')).toBeNull();
  act(() => root.render(<TableMoveDialog open table={tables[0]} tables={tables} canMerge onOpenChange={jest.fn()} />));
  act(() => document.querySelector('[data-testid="move-target-3"]').click());
  expect(document.querySelector('[data-testid="table-move-submit"]').textContent).toBe('Juntar na mesa 3');
});
