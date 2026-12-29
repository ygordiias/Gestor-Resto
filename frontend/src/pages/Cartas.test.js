import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import api from '../lib/api';
import { clearSession, naPaginaDoCliente, saveSession } from '../lib/session';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
jest.mock('react-router-dom', () => ({ useParams: () => ({ codigo: 'ABCD-EFGH-JKMN' }) }), { virtual: true });

const CartaPublicaPage = require('./CartaPublicaPage').default;
const CartasPage = require('./CartasPage').default;

let raiz; let div;
const montar = async (el) => {
  div = document.createElement('div');
  document.body.appendChild(div);
  raiz = createRoot(div);
  await act(async () => { raiz.render(el); });
};
afterEach(async () => {
  if (raiz) await act(async () => raiz.unmount());
  if (div) div.remove();
  raiz = null; div = null;
  clearSession();
  window.history.pushState({}, '', '/');
  jest.restoreAllMocks();
});

test('página pública consulta a carta e mostra o estado em palavra', async () => {
  const get = jest.fn().mockResolvedValue({ data: { numero: 7, status: 'aguardando' } });
  await montar(<CartaPublicaPage api={{ get }} />);
  expect(get.mock.calls[0][0]).toBe('/public/cartas/ABCDEFGHJKMN');
  expect(div.textContent).toContain('007');
  expect(div.textContent).toContain('Aguardando');
  expect(div.textContent).toContain('vale desde 25 de dezembro');
  expect(div.querySelector('a[href="/pedir"]').textContent).toContain('Peça pelo site');
});

// Quem gere vem do código cartas_gerir, não do perfil.
test.each([['admin', ['cartas', 'cartas_gerir'], true], ['superadmin', [], true], ['cashier', ['cartas'], false],
  ['waiter', ['cartas'], false], ['waiter', ['cartas', 'cartas_gerir'], true], ['admin', ['cartas'], false]])(
  'tela da equipe: %s com %j vê a aba Gerente = %s', async (role, codigos, gerente) => {
    const get = jest.fn().mockResolvedValue({ data: { total: 300, usadas: 0, anuladas: 0, disponiveis: 300, ultimos: [] } });
    await montar(<CartasPage api={{ get }} usuario={{ role, codigos }} />);
    const abas = [...div.querySelectorAll('nav button')].map((b) => b.textContent);
    expect(abas).toContain('Bônus');
    expect(abas.includes('Gerente')).toBe(gerente);
  });

test('sem o código cartas a tela não consulta nada', async () => {
  const get = jest.fn();
  await montar(<CartasPage api={{ get }} usuario={{ role: 'waiter', codigos: ['mesas'] }} />);
  expect(get).not.toHaveBeenCalled();
  expect(div.textContent).toContain('não registra cartas');
});

describe('sessão vencida', () => {
  let original;
  beforeEach(() => {
    original = api.defaults.adapter;
    api.defaults.adapter = (config) => Promise.reject(Object.assign(new Error('401'), {
      config, response: { status: 401, data: {}, headers: {}, config },
    }));
    jest.spyOn(axios, 'post').mockRejectedValue({ response: { status: 401 } });
  });
  afterEach(() => { api.defaults.adapter = original; });

  // Ir para o login limpa a sessão antes: sessão intacta = o interceptor não agiu.
  test('na página pública o interceptor não manda para o login', async () => {
    window.history.pushState({}, '', '/carta/ABCDEFGHJKMN');
    saveSession({ access_token: 'velho', user: { id: 'u' } });
    await expect(api.get('/auth/me')).rejects.toBeTruthy();
    expect(localStorage.getItem('token')).toBe('velho');
  });

  test('na tela da equipe continua mandando para o login', async () => {
    window.history.pushState({}, '', '/cartas');
    jest.spyOn(console, 'error').mockImplementation(() => {}); // jsdom não navega
    saveSession({ access_token: 'velho', user: { id: 'u' } });
    await expect(api.get('/cartas/resumo')).rejects.toBeTruthy();
    expect(localStorage.getItem('token')).toBeNull();
  });

  test.each([['/carta/ABC', true], ['/pedir', true], ['/pedir/acompanhar/x', true], ['/cliente', true], ['/pedirx', false], ['/cartas', false], ['/cardapio', false], ['/', false]])('%s é pública = %s', (path, sim) => {
    window.history.pushState({}, '', path);
    expect(naPaginaDoCliente()).toBe(sim);
  });
});
