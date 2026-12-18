import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { toast } from 'sonner';
import useWhatsappFila, { INTERVALO_MS, esquecerFila } from './useWhatsappFila';
import api from '../lib/api';
import { playNotificationSound } from '../lib/socket';

jest.mock('../lib/api', () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock('../lib/socket', () => ({ __esModule: true, default: {}, playNotificationSound: jest.fn() }));
jest.mock('sonner', () => ({ toast: { warning: jest.fn() } }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const abrir = jest.fn();
const Tela = ({ ativo = true }) => <b>{useWhatsappFila(ativo, abrir)}</b>;
let container;
let root;
let aguardando;
const montar = async props => {
  root = createRoot(container);
  await act(async () => { root.render(<Tela {...props} />); });
};
const passarTempo = () => act(async () => { jest.advanceTimersByTime(INTERVALO_MS); });

beforeEach(() => {
  jest.useFakeTimers();
  esquecerFila();
  aguardando = 0;
  api.get.mockImplementation(() => Promise.resolve({ data: { aguardando } }));
  container = document.createElement('div');
});
afterEach(() => {
  act(() => root.unmount());
  jest.useRealTimers();
  jest.clearAllMocks();
});

test('avisa com som e mensagem quando um cliente entra na fila, uma vez só', async () => {
  await montar();
  expect(toast.warning).not.toHaveBeenCalled();
  aguardando = 1;
  await passarTempo();
  expect(container.textContent).toBe('1');
  expect(playNotificationSound).toHaveBeenCalledTimes(1);
  expect(toast.warning.mock.calls[0][0]).toBe('Um cliente espera atendente no WhatsApp');
  toast.warning.mock.calls[0][1].action.onClick();
  expect(abrir).toHaveBeenCalled();
  await passarTempo();
  expect(toast.warning).toHaveBeenCalledTimes(1);
});

test('trocar de página não repete o aviso, e a fila que diminui não avisa', async () => {
  aguardando = 2;
  await montar();
  expect(toast.warning).toHaveBeenCalledTimes(1);
  act(() => root.unmount());
  await montar();
  aguardando = 1;
  await passarTempo();
  expect(toast.warning).toHaveBeenCalledTimes(1);
  expect(container.textContent).toBe('1');
});

test('quem não atende (garçom, cozinha) nem consulta a fila', async () => {
  await montar({ ativo: false });
  await passarTempo();
  expect(api.get).not.toHaveBeenCalled();
});
