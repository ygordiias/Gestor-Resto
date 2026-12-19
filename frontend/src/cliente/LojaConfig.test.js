import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { LojaConfigProvider } from './LojaConfig';
import LojaCabecalho from './components/LojaCabecalho';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

test('página aberta na hora de fechar: o selo vira "Fechado" e a configuração é lida de novo', async () => {
  jest.useFakeTimers();
  const agora = Date.now();
  const aberta = { restaurant_name: 'EMAÚS', store_status: { configured: true, is_open: true, label: 'Aberto',
    closes_at: new Date(agora + 60000).toISOString(), next_open: null } };
  const fechada = { restaurant_name: 'EMAÚS', store_status: { configured: true, is_open: false, label: 'Fechado agora',
    closes_at: null, next_open: null } };
  const respostas = [aberta, fechada];
  global.fetch = jest.fn(() => Promise.resolve({ json: () => Promise.resolve(respostas.shift() || fechada) }));
  const div = document.createElement('div');
  const root = createRoot(div);
  await act(async () => { root.render(<LojaConfigProvider><LojaCabecalho /></LojaConfigProvider>); });
  const selo = () => div.querySelector('[data-testid="loja-selo"]').textContent;
  expect(selo()).toBe('Aberto agora');
  await act(async () => { jest.advanceTimersByTime(62000); });
  expect(global.fetch).toHaveBeenCalledTimes(2);
  expect(selo()).toBe('Fechado');
  act(() => root.unmount());
  jest.useRealTimers();
  delete global.fetch;
});
