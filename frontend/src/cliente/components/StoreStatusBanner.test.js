import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import StoreStatusBanner, { storeIsClosed } from './StoreStatusBanner';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
beforeEach(() => {
  container = document.createElement('div');
  root = createRoot(container);
});
afterEach(() => act(() => root.unmount()));

test('loja fechada: mostra o texto com a próxima abertura', () => {
  const config = { store_status: { configured: true, is_open: false, label: 'Fechado agora · abre sexta às 19:00' } };
  act(() => root.render(<StoreStatusBanner config={config} />));
  expect(container.textContent).toBe('Fechado agora · abre sexta às 19:00. Não estamos recebendo pedidos agora.');
  expect(storeIsClosed(config)).toBe(true);
});

test('loja aberta, sem horário ou config ainda carregando: nada aparece', () => {
  for (const config of [{ store_status: { is_open: true } }, {}, null]) {
    act(() => root.render(<StoreStatusBanner config={config} />));
    expect(container.textContent).toBe('');
    expect(storeIsClosed(config)).toBe(false);
  }
});
