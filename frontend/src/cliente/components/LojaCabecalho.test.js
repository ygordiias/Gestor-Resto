import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import LojaCabecalho from './LojaCabecalho';
import { LojaConfigProvider } from '../LojaConfig';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
beforeEach(() => { container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container); });
afterEach(() => { act(() => root.unmount()); container.remove(); delete global.fetch; });

async function renderCom(config) {
  global.fetch = jest.fn(() => Promise.resolve({ json: () => Promise.resolve(config) }));
  await act(async () => { root.render(<LojaConfigProvider><LojaCabecalho /></LojaConfigProvider>); });
  return container.querySelector('[data-testid="loja-nome"]').textContent;
}

test('mostra o nome da loja das Configurações', async () => {
  expect(await renderCom({ restaurant_name: 'EMAÚS' })).toBe('EMAÚS');
  expect(document.title).toBe('EMAÚS · Cardápio');
});

test('sem nome cadastrado mostra só "Cardápio"', async () => {
  expect(await renderCom({ restaurant_name: '  ' })).toBe('Cardápio');
  expect(container.textContent).not.toMatch(/Gestor Resto|Cardapio Digital/);
});
