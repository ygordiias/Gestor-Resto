import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { ComboDiscountCard } from './PromotionsPanel';
import { promotionsAPI } from '../lib/api';

jest.mock('../lib/api', () => ({ promotionsAPI: { getCombo: jest.fn(), saveCombo: jest.fn() }, categoriesAPI: {}, productsAPI: {} }));
// O Jest do projeto não resolve o atalho "@/": os componentes de tela viram os elementos simples.
jest.mock('./ui/card', () => { const C = ({ children, ...p }) => <div {...p}>{children}</div>;
  return { Card: C, CardContent: C, CardDescription: C, CardHeader: C, CardTitle: C }; });
jest.mock('./ui/button', () => ({ Button: (p) => <button {...p} /> }));
jest.mock('./ui/input', () => ({ Input: (p) => <input {...p} /> }));
jest.mock('./ui/label', () => ({ Label: (p) => <label {...p} /> })); // eslint-disable-line jsx-a11y/label-has-associated-control
jest.mock('./ui/badge', () => ({}));
jest.mock('./ui/switch', () => ({}));
jest.mock('./ui/select', () => ({}));
jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const SNACKS = [{ id: 'amos', name: 'Amós' }, { id: 'pis', name: 'Piscina de cheddar' }];
let container;
let root;
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const digitar = (v) => act(() => {
  Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(q('combo-discount-input'), v);
  q('combo-discount-input').dispatchEvent(new Event('input', { bubbles: true }));
});

beforeEach(async () => {
  promotionsAPI.getCombo.mockResolvedValue({ data: { discount: 0, excluded_product_ids: ['pis'], snacks: SNACKS } });
  promotionsAPI.saveCombo.mockImplementation((d) => Promise.resolve({ data: { discount: 0, excluded_product_ids: ['pis'], snacks: SNACKS, ...d } }));
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root.render(<ComboDiscountCard />));
});
afterEach(() => { act(() => root.unmount()); container.remove(); promotionsAPI.saveCombo.mockClear(); });

test('começa em 0,00 e salva o valor com vírgula', async () => {
  expect(q('combo-discount-input').value).toBe('0,00');
  digitar('1,5');
  await act(async () => q('combo-discount-save').click());
  expect(promotionsAPI.saveCombo).toHaveBeenCalledWith({ discount: 1.5 });
  expect(q('combo-discount-input').value).toBe('1,50');
});

test('valor inválido não é salvo', async () => {
  digitar('abc');
  await act(async () => q('combo-discount-save').click());
  expect(promotionsAPI.saveCombo).not.toHaveBeenCalled();
});

test('não oferecer combo em: mostra a lista, adiciona e tira', async () => {
  expect(q('combo-excluded-pis').textContent).toContain('Piscina de cheddar');
  const campo = q('combo-excluded-add');
  expect([...campo.options].map((o) => o.value)).toEqual(['', 'amos']);
  await act(async () => {
    Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set.call(campo, 'amos');
    campo.dispatchEvent(new Event('change', { bubbles: true }));
  });
  expect(promotionsAPI.saveCombo).toHaveBeenLastCalledWith({ excluded_product_ids: ['pis', 'amos'] });
  await act(async () => q('combo-excluded-remove-pis').click());
  expect(promotionsAPI.saveCombo).toHaveBeenLastCalledWith({ excluded_product_ids: ['amos'] });
  expect(q('combo-excluded-pis')).toBeNull();
});
