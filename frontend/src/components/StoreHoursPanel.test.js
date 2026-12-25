import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import StoreHoursPanel from './StoreHoursPanel';
import { storeHoursAPI } from '../lib/api';

jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock('../lib/api', () => ({ storeHoursAPI: { get: jest.fn(), save: jest.fn() } }));
// O Jest do projeto não resolve o atalho @/ usado pelos componentes de ui.
jest.mock('./ui/button', () => ({ Button: ({ variant, size, ...props }) => <button {...props} /> }));
jest.mock('./ui/input', () => ({ Input: (props) => <input {...props} /> }));
jest.mock('./ui/label', () => ({ Label: (props) => <label {...props} /> }));
jest.mock('./ui/card', () => {
  const Div = ({ children, ...props }) => <div {...props}>{children}</div>;
  return { Card: Div, CardContent: Div, CardDescription: Div, CardHeader: Div, CardTitle: Div };
});

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const SCHEDULE = { 1: null, 2: { open: '19:00', close: '00:00' }, 3: null, 4: null, 5: null, 6: null, 7: null };
let container;
let root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  storeHoursAPI.get.mockResolvedValue({ data: {
    schedule: SCHEDULE, closed_dates: ['2026-12-24'],
    status: { configured: true, is_open: false, label: 'Fechado agora · abre amanhã às 19:00' },
  } });
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  jest.clearAllMocks();
});

const flush = () => act(async () => { await Promise.resolve(); });
const q = (id) => container.querySelector(`[data-testid="${id}"]`);

test('mostra a situação escrita e o horário salvo', async () => {
  act(() => root.render(<StoreHoursPanel />));
  await flush();
  expect(q('store-hours-status').textContent).toBe('Situação agora: Fechado agora · abre amanhã às 19:00');
  expect(q('store-day-2').checked).toBe(true);
  expect(q('store-day-1').checked).toBe(false);
  expect(container.querySelector('#store-closed-dates').value).toBe('2026-12-24');
});

test('salva o horário com o dia marcado e as datas fechadas', async () => {
  storeHoursAPI.save.mockResolvedValue({ data: {
    schedule: { ...SCHEDULE, 1: { open: '19:00', close: '00:00' } }, closed_dates: ['2026-12-24'],
    status: { configured: true, is_open: true, label: 'Aberto agora · fecha amanhã às 00:00' },
  } });
  act(() => root.render(<StoreHoursPanel />));
  await flush();
  act(() => q('store-day-1').click());
  await act(async () => { q('store-hours-save').click(); });
  const body = storeHoursAPI.save.mock.calls[0][0];
  expect(body.schedule['1']).toEqual({ open: '19:00', close: '00:00' });
  expect(body.closed_dates).toEqual(['2026-12-24']);
  expect(q('store-hours-status').textContent).toBe('Situação agora: Aberto agora · fecha amanhã às 00:00');
});

test('sem nenhum dia marcado avisa o que acontece', async () => {
  storeHoursAPI.get.mockResolvedValue({ data: {
    schedule: { 1: null, 2: null, 3: null, 4: null, 5: null, 6: null, 7: null }, closed_dates: [],
    status: { configured: false, is_open: true, label: '' },
  } });
  act(() => root.render(<StoreHoursPanel />));
  await flush();
  expect(q('store-hours-status').textContent).toMatch(/site recebe pedidos a qualquer hora/);
});

test('só delivery: carrega, salva o dia marcado e solta a marca do dia fechado', async () => {
  const aberto = { open: '19:00', close: '00:00' };
  storeHoursAPI.get.mockResolvedValue({ data: {
    schedule: { ...SCHEDULE, 1: aberto }, closed_dates: [], delivery_only_days: [1], status: null } });
  storeHoursAPI.save.mockImplementation((body) => Promise.resolve({ data: { ...body, status: null } }));
  act(() => root.render(<StoreHoursPanel />));
  await flush();
  expect(q('store-delivery-only-1').checked).toBe(true);
  expect(q('store-delivery-only-2').checked).toBe(false);
  expect(q('store-delivery-only-3')).toBeNull(); // dia fechado não tem a caixa
  act(() => q('store-delivery-only-2').click());
  await act(async () => { q('store-hours-save').click(); });
  expect(storeHoursAPI.save.mock.calls[0][0].delivery_only_days).toEqual([1, 2]);
  act(() => q('store-day-1').click());
  await act(async () => { q('store-hours-save').click(); });
  expect(storeHoursAPI.save.mock.calls[1][0].delivery_only_days).toEqual([2]);
});
