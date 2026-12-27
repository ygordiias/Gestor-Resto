import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import AcompanharPage from './AcompanharPage';

const mockSocket = { on: jest.fn(), disconnect: jest.fn() };
const mockIo = jest.fn(() => mockSocket);
const mockPlay = jest.fn(() => Promise.resolve(true));
jest.mock('socket.io-client', () => ({ io: (...a) => mockIo(...a) }));
jest.mock('react-router-dom', () => ({
  useParams: () => ({ codigo: 'tok-1' }), useNavigate: () => jest.fn(), useLocation: () => ({ state: { novo: true } }),
}), { virtual: true });
jest.mock('../LojaConfig', () => ({ useLojaConfig: () => ({ whatsapp: '' }) }));
jest.mock('../components/ContaPontos', () => ({ CriarContaPontos: () => null }));
jest.mock('../../lib/kdsSound', () => ({ useKdsSound: () => ({ blocked: false, play: mockPlay, enable: jest.fn() }) }));

global.IS_REACT_ACT_ENVIRONMENT = true;
let pedido; let caixa; let root;
const ver = (id) => caixa.querySelector(`[data-testid="${id}"]`);
const passar = (ms) => act(async () => { jest.advanceTimersByTime(ms); });

beforeEach(async () => {
  jest.useFakeTimers();
  jest.clearAllMocks();
  mockIo.mockImplementation(() => mockSocket);
  mockPlay.mockImplementation(() => Promise.resolve(true));
  navigator.vibrate = jest.fn();
  pedido = { order_code: 'EM-0007', status: 'pending', delivery_type: 'retirada', total: 40,
    items: [{ name: 'Sansão', quantity: 1, status: 'pending' }] };
  global.fetch = jest.fn(async () => ({ ok: true, status: 200, json: async () => ({ ...pedido }) }));
  caixa = document.body.appendChild(document.createElement('div'));
  root = createRoot(caixa);
  await act(async () => { root.render(<AcompanharPage />); });
});
afterEach(async () => { await act(async () => root.unmount()); caixa.remove(); jest.useRealTimers(); });

test('mostra a etapa atual e conecta só no pedido do link', () => {
  expect(ver('andamento-titulo').textContent).toBe('Recebido');
  expect(caixa.textContent).toMatch(/Paz! Pedido recebido/);
  expect(mockIo.mock.calls[0][0]).toMatch(/\/acompanhar$/);
  expect(mockIo.mock.calls[0][1].auth).toEqual({ codigo: 'tok-1' });
  expect(mockPlay).not.toHaveBeenCalled();
});

test('aviso do servidor: busca, mostra pronto, toca e vibra até o cliente dizer que viu', async () => {
  const mudou = mockSocket.on.mock.calls.find(([e]) => e === 'mudou')[1];
  pedido.status = 'ready';
  await act(async () => { await mudou(); });
  expect(ver('andamento-agora').textContent).toMatch(/Pronto.*buscar no balcão/);
  expect(document.title).toMatch(/Pronto · Pedido EM-0007/);
  expect(mockPlay).toHaveBeenCalledWith('orderReady');
  expect(navigator.vibrate).toHaveBeenCalledTimes(1);
  await passar(5000);
  expect(mockPlay).toHaveBeenCalledTimes(2);
  await act(async () => { ver('ciente').click(); });
  await passar(20000);
  expect(mockPlay).toHaveBeenCalledTimes(2);
});

test('sem o tempo real, a consulta a cada 15 s atualiza sozinha', async () => {
  pedido.status = 'ready';
  await passar(15000);
  expect(ver('andamento-titulo').textContent).toBe('Pronto');
});

test('sem rede mantém o último andamento e avisa em texto', async () => {
  global.fetch.mockRejectedValue(new Error('rede'));
  await passar(15000);
  expect(ver('andamento-titulo').textContent).toBe('Recebido');
  expect(ver('sem-rede')).toBeTruthy();
});

test('pedido cancelado: texto claro e a consulta para', async () => {
  pedido.status = 'cancelled';
  await passar(15000);
  expect(ver('andamento-agora').textContent).toMatch(/Cancelado/);
  expect(ver('etapas')).toBeNull();
  const antes = global.fetch.mock.calls.length;
  await passar(60000);
  expect(global.fetch.mock.calls.length).toBe(antes);
});
