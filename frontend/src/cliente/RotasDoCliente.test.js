// As mesmas telas no domínio do cliente (raiz) e no da equipe (/pedir).
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useLocation } from 'react-router-dom';
import RotasDoCliente from './RotasDoCliente';
import { caminhoNovo, loja, naLoja } from './rotas';
import { abaDoCaminho } from './components/Abas';
import { naPaginaDoCliente } from '../lib/session';

let mockRaiz = true;
jest.mock('../lib/enderecoDaLoja', () => ({ ...jest.requireActual('../lib/enderecoDaLoja'), lojaNaRaiz: () => mockRaiz }));
// Rotas de verdade. O Jest 27 não resolve "react-router/dom", que o react-router-dom importa.
jest.mock('react-router-dom', () => {
  const util = require('util');
  global.TextEncoder = global.TextEncoder || util.TextEncoder;
  global.TextDecoder = global.TextDecoder || util.TextDecoder;
  return jest.requireActual('react-router');
}, { virtual: true });
jest.mock('./pages/InicioPage', () => () => 'INICIO');
jest.mock('./pages/AcompanharPage', () => () => 'ACOMPANHAR');
jest.mock('./pages/SacolaPage', () => () => 'SACOLA');
jest.mock('../reservar/ReservarPage', () => () => 'RESERVAR');
jest.mock('../pages/CartaPublicaPage', () => () => 'CARTA');

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
beforeEach(() => { mockRaiz = true; window.scrollTo = () => {}; global.fetch = () => Promise.resolve({ ok: true, json: async () => ({}) }); });

let onde;
function Onde() { const l = useLocation(); onde = l.pathname + l.search; return null; }
async function abrir(url) {
  const div = document.createElement('div');
  const root = createRoot(div);
  await act(async () => { root.render(<MemoryRouter initialEntries={[url]}><Onde /><RotasDoCliente /></MemoryRouter>); });
  const r = [onde, (div.textContent.match(/INICIO|ACOMPANHAR|SACOLA|RESERVAR|CARTA/) || [])[0]];
  await act(async () => root.unmount());
  return r;
}

test('domínio do cliente: a loja abre na raiz, sem /pedir', async () => {
  expect(await abrir('/')).toEqual(['/', 'INICIO']);
  expect(await abrir('/acompanhar/tok')).toEqual(['/acompanhar/tok', 'ACOMPANHAR']);
  expect(await abrir('/carrinho')).toEqual(['/carrinho', 'SACOLA']);
  expect(await abrir('/reservar')).toEqual(['/reservar', 'RESERVAR']);
  expect(await abrir('/carta/ABC')).toEqual(['/carta/ABC', 'CARTA']);
});

test('domínio do cliente: nenhuma rota do Gestor abre', async () => {
  for (const rota of ['/login', '/dashboard', '/cashier', '/kds/kitchen', '/ativar', '/qualquer/coisa']) expect(await abrir(rota)).toEqual(['/', 'INICIO']);
});

test('domínio do cliente: links com /pedir e /cliente perdem o prefixo e abrem a mesma tela', async () => {
  expect(await abrir('/pedir')).toEqual(['/', 'INICIO']);
  expect(await abrir('/pedir/acompanhar/tok?x=1')).toEqual(['/acompanhar/tok?x=1', 'ACOMPANHAR']);
  expect(await abrir('/cliente/confirmacao/tok')).toEqual(['/acompanhar/tok', 'ACOMPANHAR']);
});

test('caminhos, abas e sessão nos dois domínios', () => {
  const ler = () => [loja(), loja('/carrinho'), caminhoNovo('/cliente/acompanhar/t', '?x=1'), abaDoCaminho(loja()), abaDoCaminho(loja('/carrinho')), naLoja('/'), naPaginaDoCliente()];
  expect(ler()).toEqual(['/', '/carrinho', '/acompanhar/t?x=1', 'inicio', 'sacola', true, true]);
  mockRaiz = false;
  expect(ler()).toEqual(['/pedir', '/pedir/carrinho', '/pedir/acompanhar/t?x=1', 'inicio', 'sacola', false, false]);
  expect([abaDoCaminho('/pedir/'), abaDoCaminho('/')]).toEqual(['inicio', null]);
});
