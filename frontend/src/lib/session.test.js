import axios from 'axios';
import api from './api';
import { clearSession, refreshSession, saveSession, tokenExpiresAt } from './session';

const jwt = (payload) => `x.${btoa(JSON.stringify(payload))}.y`;

beforeEach(() => {
  localStorage.clear();
  jest.restoreAllMocks();
});

test('lê o vencimento do JWT', () => {
  expect(tokenExpiresAt(jwt({ exp: 1700000000 }))).toBe(1700000000 * 1000);
  expect(tokenExpiresAt('lixo')).toBeNull();
});

test('renovações simultâneas viram um pedido só e salvam o par novo', async () => {
  saveSession({ access_token: 'velho', refresh_token: 'r1', user: { id: 'u', role: 'kitchen' } });
  const post = jest.spyOn(axios, 'post').mockResolvedValue({
    data: { access_token: 'novo', refresh_token: 'r2', user: { id: 'u', role: 'kitchen' } },
  });
  await Promise.all([refreshSession(), refreshSession(), refreshSession()]);
  expect(post).toHaveBeenCalledTimes(1);
  expect(post.mock.calls[0][1]).toEqual({ refresh_token: 'r1' });
  expect(localStorage.getItem('token')).toBe('novo');
  expect(localStorage.getItem('refresh_token')).toBe('r2');
});

test('renovação recusada (401) limpa a sessão', async () => {
  saveSession({ access_token: 'velho', refresh_token: 'r1', user: { id: 'u' } });
  jest.spyOn(axios, 'post').mockRejectedValue({ response: { status: 401 } });
  await expect(refreshSession()).rejects.toBeTruthy();
  expect(localStorage.getItem('token')).toBeNull();
  expect(localStorage.getItem('refresh_token')).toBeNull();
});

test('sem rede a renovação falha mas a sessão fica', async () => {
  saveSession({ access_token: 'velho', refresh_token: 'r1', user: { id: 'u' } });
  jest.spyOn(axios, 'post').mockRejectedValue(new Error('Network Error'));
  await expect(refreshSession()).rejects.toBeTruthy();
  expect(localStorage.getItem('refresh_token')).toBe('r1');
});

describe('401 na API', () => {
  let original;
  beforeEach(() => { original = api.defaults.adapter; });
  afterEach(() => { api.defaults.adapter = original; clearSession(); });

  const adapterQueAceita = (tokenBom) => (config) => {
    const ok = config.headers.Authorization === `Bearer ${tokenBom}`;
    const response = { data: ok ? { ok: true } : { detail: 'x' }, status: ok ? 200 : 401,
      statusText: '', headers: {}, config };
    return ok ? Promise.resolve(response)
      : Promise.reject(Object.assign(new Error('401'), { response, config }));
  };

  test('tela fixa renova e repete a requisição', async () => {
    saveSession({ access_token: 'velho', refresh_token: 'r1', user: { id: 'u', role: 'bar' } });
    jest.spyOn(axios, 'post').mockResolvedValue({ data: { access_token: 'novo', refresh_token: 'r2' } });
    api.defaults.adapter = adapterQueAceita('novo');
    const res = await api.get('/orders/open');
    expect(res.data).toEqual({ ok: true });
    expect(localStorage.getItem('token')).toBe('novo');
  });

  test('sem refresh_token (caixa, garçom, admin) não tenta renovar', async () => {
    saveSession({ access_token: 'velho', user: { id: 'u', role: 'cashier' } });
    const post = jest.spyOn(axios, 'post');
    jest.spyOn(console, 'error').mockImplementation(() => {}); // jsdom não navega para /login
    api.defaults.adapter = adapterQueAceita('outro');
    await expect(api.get('/orders/open')).rejects.toBeTruthy();
    expect(post).not.toHaveBeenCalled();
    expect(localStorage.getItem('token')).toBeNull(); // limpou e foi para o login
  });
});
