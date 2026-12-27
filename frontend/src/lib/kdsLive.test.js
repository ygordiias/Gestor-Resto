import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { ConnectionIndicator, OFFLINE_RED_MS } from '../components/ConnectionIndicator';
import { AvisoReconectando, ESPERA_AVISO_MS } from '../components/AvisoReconectando';
import { KDS_POLL_MS, KDS_RETRY_MS, useKdsLive } from './kdsLive';

// socketService falso: guarda os ouvintes para o teste disparar.
jest.mock('./socket', () => {
  const fake = {
    statusFns: new Set(),
    connectFns: new Set(),
    ensureConnected: jest.fn(),
    status: () => ({ connected: false, offlineSince: Date.now() }),
    onStatusChange(fn) { fake.statusFns.add(fn); return () => fake.statusFns.delete(fn); },
    onConnect(fn) { fake.connectFns.add(fn); return () => fake.connectFns.delete(fn); },
  };
  return { __esModule: true, default: fake };
});
// eslint-disable-next-line import/first
import socketService from './socket';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
beforeEach(() => {
  jest.useFakeTimers();
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  jest.useRealTimers();
});

function Painel({ refreshers, onStatus }) {
  const status = useKdsLive(refreshers);
  onStatus(status);
  return null;
}

const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });

test('busca de novo ao reconectar, ao voltar à aba, ao voltar a rede e a cada 15 s', async () => {
  const pedidos = jest.fn();
  const cancelados = jest.fn();
  act(() => root.render(<Painel refreshers={[pedidos, cancelados]} onStatus={() => {}} />));

  act(() => socketService.connectFns.forEach((fn) => fn()));
  await flush();
  expect(pedidos).toHaveBeenCalledTimes(1);
  expect(cancelados).toHaveBeenCalledTimes(1);

  Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
  act(() => document.dispatchEvent(new Event('visibilitychange')));
  await flush();
  expect(pedidos).toHaveBeenCalledTimes(2);
  expect(socketService.ensureConnected).toHaveBeenCalled();

  act(() => window.dispatchEvent(new Event('online')));
  await flush();
  expect(pedidos).toHaveBeenCalledTimes(3);

  act(() => jest.advanceTimersByTime(KDS_POLL_MS));
  await flush();
  expect(pedidos).toHaveBeenCalledTimes(4);
});

test('para tudo ao sair da tela', async () => {
  const pedidos = jest.fn();
  act(() => root.render(<Painel refreshers={[pedidos]} onStatus={() => {}} />));
  act(() => root.render(<div />));
  act(() => jest.advanceTimersByTime(KDS_POLL_MS * 3));
  act(() => socketService.connectFns.forEach((fn) => fn()));
  await flush();
  expect(pedidos).not.toHaveBeenCalled();
  expect(socketService.connectFns.size).toBe(0);
});

test('o status acompanha a conexão', () => {
  const visto = [];
  act(() => root.render(<Painel refreshers={[]} onStatus={(s) => visto.push(s.connected)} />));
  act(() => socketService.statusFns.forEach((fn) => fn({ connected: true, offlineSince: null })));
  expect(visto[visto.length - 1]).toBe(true);
});

describe('indicador', () => {
  const estado = () => container.querySelector('[data-testid="kds-connection"]');

  test('conectado: verde', () => {
    act(() => root.render(<ConnectionIndicator status={{ connected: true }} />));
    expect(estado().dataset.state).toBe('online');
    expect(estado().textContent).toContain('Conectado');
  });

  test('sem conexão: amarelo e vermelho depois de 30 s', () => {
    act(() => root.render(<ConnectionIndicator status={{ connected: false, offlineSince: Date.now() }} />));
    expect(estado().dataset.state).toBe('offline');
    expect(estado().textContent).toContain('Sem conexão — tentando reconectar');
    act(() => jest.advanceTimersByTime(OFFLINE_RED_MS + 5000));
    expect(estado().dataset.state).toBe('offline-long');
  });
});

test('busca que falha conta como sem conexão, mesmo com o socket ligado, e tenta a cada 5 s até voltar', async () => {
  let fora = true;
  const pedidos = jest.fn(async () => !fora);
  const visto = [];
  act(() => root.render(<Painel refreshers={[pedidos, () => {}]} onStatus={(s) => visto.push(s)} />));
  act(() => socketService.statusFns.forEach((fn) => fn({ connected: true, offlineSince: null })));
  act(() => socketService.connectFns.forEach((fn) => fn()));
  await flush(); await flush();
  expect(visto.at(-1).connected).toBe(false);
  expect(visto.at(-1).offlineSince).not.toBeNull();
  act(() => jest.advanceTimersByTime(KDS_RETRY_MS));
  await flush(); await flush();
  expect(pedidos).toHaveBeenCalledTimes(2);
  fora = false;
  act(() => jest.advanceTimersByTime(KDS_RETRY_MS));
  await flush(); await flush();
  expect(pedidos).toHaveBeenCalledTimes(3);
  expect(visto.at(-1).connected).toBe(true);
});

test('"Reconectando..." aparece em texto depois de 3 s e some ao voltar', () => {
  const aviso = () => container.querySelector('[data-testid="kds-reconectando"]');
  const desde = Date.now();
  act(() => root.render(<AvisoReconectando status={{ connected: false, offlineSince: desde }} />));
  expect(aviso()).toBeNull();
  act(() => jest.advanceTimersByTime(ESPERA_AVISO_MS));
  expect(aviso().textContent).toContain('Reconectando...');
  expect(aviso().getAttribute('role')).toBe('alert');
  act(() => root.render(<AvisoReconectando status={{ connected: true, offlineSince: null }} />));
  expect(aviso()).toBeNull();
});
