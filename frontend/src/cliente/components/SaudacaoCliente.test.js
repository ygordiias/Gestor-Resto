import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import SaudacaoCliente from './SaudacaoCliente';
import { LojaConfigProvider } from '../LojaConfig';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
beforeEach(() => {
  window.localStorage.clear();
  container = document.createElement('div'); root = createRoot(container);
  global.fetch = jest.fn(() => Promise.resolve({ json: () => Promise.resolve({ delivery_zones: [{ id: 'z1', name: 'Centro' }] }) }));
});
afterEach(() => { act(() => root.unmount()); delete global.fetch; });

const render = () => act(async () => { root.render(<LojaConfigProvider><SaudacaoCliente /></LojaConfigProvider>); });
const q = (id) => container.querySelector(`[data-testid="${id}"]`);

test('sem dados salvos, nada aparece no topo', async () => {
  await render();
  expect(container.innerHTML).toBe('');
});

test('"Olá, Ana" com endereço e bairro; "Esquecer meus dados" tira do topo', async () => {
  window.localStorage.setItem('emaus.cliente.v1', JSON.stringify({
    customer_name: 'Ana Souza', customer_phone: '16999990000', address: 'Rua A, 10', delivery_zone_id: 'z1',
  }));
  await render();
  expect(q('saudacao').textContent).toMatch(/^Olá, Ana/);
  expect(q('saudacao-endereco').textContent).toBe('Rua A, 10 · Centro');
  await act(async () => { q('esquecer-topo').click(); });
  expect(container.innerHTML).toBe('');
  expect(window.localStorage.getItem('emaus.cliente.v1')).toBeNull();
});
