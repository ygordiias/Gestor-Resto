import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import DeliveryZonesPanel, { parseFee } from './DeliveryZonesPanel';
import { deliveryZonesAPI } from '../lib/api';

jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock('../lib/api', () => ({
  deliveryZonesAPI: { list: jest.fn(), create: jest.fn(), update: jest.fn(), remove: jest.fn(), getSettings: jest.fn(), saveSettings: jest.fn() },
}));
// O Jest do projeto não resolve o atalho @/ usado pelos componentes de ui.
jest.mock('./ui/button', () => ({ Button: ({ variant, size, ...props }) => <button {...props} /> }));
jest.mock('./ui/input', () => ({ Input: (props) => <input {...props} /> }));
jest.mock('./ui/label', () => ({ Label: (props) => <label {...props} /> }));
jest.mock('./ui/card', () => {
  const Div = ({ children, ...props }) => <div {...props}>{children}</div>;
  return { Card: Div, CardContent: Div, CardDescription: Div, CardHeader: Div, CardTitle: Div };
});

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  deliveryZonesAPI.getSettings.mockResolvedValue({ data: { enabled: true, min_order: 0, max_change: 0 } });
  deliveryZonesAPI.saveSettings.mockResolvedValue({ data: {} });
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  jest.clearAllMocks();
});

const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });
const q = (sel) => container.querySelector(sel);
const type = (el, value) => {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
  setter.call(el, value);
  el.dispatchEvent(new Event('input', { bubbles: true }));
};

test('taxa aceita vírgula ou ponto', () => {
  expect(parseFee('5,50')).toBe(5.5);
  expect(parseFee('7.25')).toBe(7.25);
  expect(parseFee('')).toBeNaN();
});

test('sem bairro: avisa que a entrega está desligada', async () => {
  deliveryZonesAPI.list.mockResolvedValue({ data: [] });
  act(() => root.render(<DeliveryZonesPanel />));
  await flush();
  expect(q('[data-testid="delivery-zones-summary"]').textContent).toBe('Entrega desligada: nenhum bairro ativo (só retirada).');
});

test('lista com situação escrita e cadastra bairro novo', async () => {
  deliveryZonesAPI.list.mockResolvedValue({ data: [
    { id: 'z1', name: 'Centro', fee: 5, is_active: true },
    { id: 'z2', name: 'Distrito', fee: 12, is_active: false },
  ] });
  deliveryZonesAPI.create.mockResolvedValue({ data: {} });
  act(() => root.render(<DeliveryZonesPanel />));
  await flush();
  expect(q('[data-testid="delivery-zones-summary"]').textContent).toBe('1 bairro ativo para entrega.');
  expect(q('[data-testid="zone-z2"]').textContent).toContain('Desativado');
  expect(q('[aria-label="Taxa de Centro"]').value).toBe('5,00');

  act(() => { type(q('#zone-new-name'), 'Vila Nova'); type(q('#zone-new-fee'), '6,50'); });
  await act(async () => { q('[data-testid="zone-add"]').click(); });
  await flush();
  expect(deliveryZonesAPI.create).toHaveBeenCalledWith({ name: 'Vila Nova', fee: 6.5, eta_minutes: null });
});

test('salva pedido mínimo e maior troco; desliga a entrega', async () => {
  deliveryZonesAPI.list.mockResolvedValue({ data: [] });
  act(() => root.render(<DeliveryZonesPanel />));
  await flush();
  act(() => { type(q('#delivery-min'), '30,00'); });
  act(() => { type(q('#delivery-change'), '50'); });
  await act(async () => { q('[data-testid="delivery-rules-save"]').click(); });
  expect(deliveryZonesAPI.saveSettings).toHaveBeenCalledWith({ min_order: 30, max_change: 50 });
  await flush();
  await act(async () => { q('[data-testid="delivery-enabled"]').click(); });
  expect(deliveryZonesAPI.saveSettings).toHaveBeenLastCalledWith({ enabled: false });
});
