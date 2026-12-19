import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import ProductOptionsDialog from './ProductOptionsDialog';
import { productsAPI } from '../lib/api';

jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock('../lib/api', () => ({ productsAPI: { update: jest.fn() } }));
// O Jest do projeto não resolve o atalho @/ usado pelos componentes de ui.
jest.mock('./ui/button', () => ({ Button: ({ variant, size, ...props }) => <button {...props} /> }));
jest.mock('./ui/input', () => ({ Input: (props) => <input {...props} /> }));
jest.mock('./ui/label', () => ({ Label: (props) => <label {...props} /> }));
jest.mock('./ui/dialog', () => {
  const Div = ({ children }) => <div>{children}</div>;
  return { Dialog: ({ open, children }) => (open ? <div>{children}</div> : null),
    DialogContent: Div, DialogHeader: Div, DialogTitle: Div, DialogFooter: Div };
});

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const AMOS = { id: 'p-amos', name: 'Amós', type: 'food', option_groups: [] };
const PRODUCTS = [AMOS,
  { id: 'p-bat', name: 'Batata individual', type: 'food' },
  { id: 'p-coca', name: 'Coca-Cola lata', type: 'drink' }];

let container;
let root;
const q = (sel) => container.querySelector(sel);

function setValue(el, value) {
  const proto = el.tagName === 'SELECT' ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
  el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
}

beforeEach(() => {
  productsAPI.update.mockReset();
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

test('modelo + preços + refri do cadastro: salva o combo completo', async () => {
  productsAPI.update.mockResolvedValue({ data: {} });
  const onSaved = jest.fn();
  await act(async () => {
    root.render(<ProductOptionsDialog open product={AMOS} products={PRODUCTS} onOpenChange={() => {}} onSaved={onSaved} />);
  });
  expect(q('[data-testid="options-empty"]')).not.toBeNull();
  await act(async () => { q('[data-testid="options-template"]').click(); });
  await act(async () => {
    setValue(q('#opt-price-0-1'), '8,00');
    setValue(q('#opt-price-0-2'), '14');
    setValue(q('[data-testid="options-add-drink-1"]'), 'p-coca');
  });
  await act(async () => { q('[data-testid="options-save"]').click(); });

  const [pid, body] = productsAPI.update.mock.calls[0];
  expect(pid).toBe('p-amos');
  const [como, refri] = body.option_groups;
  expect(como.options.map((o) => o.price)).toEqual(['0', '8,00', '14']);
  expect(refri.show_if).toBe(como.options[2].id);
  expect(refri.options).toEqual([expect.objectContaining({ name: 'Coca-Cola lata', price: '0', product_id: 'p-coca' })]);
  expect(onSaved).toHaveBeenCalled();
});

test('mostra a mensagem do servidor quando algo falta', async () => {
  productsAPI.update.mockRejectedValue({ response: { data: { detail: 'O grupo “Refrigerante” precisa de pelo menos uma opção' } } });
  await act(async () => {
    root.render(<ProductOptionsDialog open product={AMOS} products={PRODUCTS} onOpenChange={() => {}} />);
  });
  await act(async () => { q('[data-testid="options-template"]').click(); });
  await act(async () => { q('[data-testid="options-save"]').click(); });
  expect(q('[data-testid="options-error"]').textContent).toContain('Refrigerante');
});
