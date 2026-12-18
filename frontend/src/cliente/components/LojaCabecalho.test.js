import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import LojaCabecalho, { seloHorario } from './LojaCabecalho';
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

const selo = () => container.querySelector('[data-testid="loja-selo"]');

test('mostra o logo ao lado do nome', async () => {
  await renderCom({ restaurant_name: 'EMAÚS' });
  expect(container.querySelector('[data-testid="logo-emaus"]')).not.toBeNull();
});

test('selo "Aberto agora" pelo horário cadastrado', async () => {
  await renderCom({ restaurant_name: 'EMAÚS', store_status: { configured: true, is_open: true } });
  expect(selo().textContent).toBe('Aberto agora');
  expect(selo().className).toContain('loja-selo-aberto');
});

test('selo "Fechado" fora do horário', async () => {
  await renderCom({ restaurant_name: 'EMAÚS', store_status: { configured: true, is_open: false } });
  expect(selo().textContent).toBe('Fechado');
  expect(selo().className).toContain('loja-selo-fechado');
});

test('sem horário cadastrado: sem selo', async () => {
  await renderCom({ restaurant_name: 'EMAÚS', store_status: { configured: false, is_open: true } });
  expect(selo()).toBeNull();
  expect(seloHorario(null)).toBeNull();
});
