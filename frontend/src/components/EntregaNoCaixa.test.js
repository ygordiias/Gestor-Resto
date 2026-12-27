import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import EntregaNoCaixa from './EntregaNoCaixa';
import { deliveryZonesAPI } from '../lib/api';

jest.mock('../lib/api', () => ({ deliveryZonesAPI: { getSettings: jest.fn(), history: jest.fn(), setEnabled: jest.fn() } }));
jest.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ user: global.__user }) }));
jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock('./ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container; let root; let ligada;
const q = (id) => container.querySelector(`[data-testid="${id}"]`);

beforeEach(() => {
  ligada = true;
  deliveryZonesAPI.getSettings.mockImplementation(() => Promise.resolve({ data: { enabled: ligada } }));
  deliveryZonesAPI.history.mockResolvedValue({ data: [{ acao: 'ligar', por_name: 'Carla', em: '2026-12-22T15:00:00Z' }] });
  deliveryZonesAPI.setEnabled.mockImplementation((v) => { ligada = v; return Promise.resolve({ data: { enabled: v } }); });
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container);
});
afterEach(() => { act(() => root.unmount()); container.remove(); jest.clearAllMocks(); });

test('caixa vê o estado e desliga com confirmação', async () => {
  global.__user = { role: 'cashier', codigos: ['caixa', 'entrega_ligar'] };
  await act(async () => root.render(<EntregaNoCaixa />));
  expect(q('entrega-estado').textContent).toBe('ligada');
  expect(q('entrega-ultimo').textContent).toContain('Carla');
  await act(async () => q('entrega-trocar').click());
  expect(deliveryZonesAPI.setEnabled).not.toHaveBeenCalled(); // pede confirmação antes
  await act(async () => q('entrega-confirmar').click());
  expect(deliveryZonesAPI.setEnabled).toHaveBeenCalledWith(false);
  expect(q('entrega-estado').textContent).toBe('desligada');
});

test('sem o código entrega_ligar não aparece nem consulta', async () => {
  global.__user = { role: 'cashier', codigos: ['caixa'] };
  await act(async () => root.render(<EntregaNoCaixa />));
  expect(q('entrega-no-caixa')).toBeNull();
  expect(deliveryZonesAPI.getSettings).not.toHaveBeenCalled();
});
