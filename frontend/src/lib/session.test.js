import axios from 'axios';
import api from './api';
import { clearSession, refreshSession, saveSession, startAutoRefresh, tokenExpiresAt } from './session';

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

  test('qualquer perfil renova e repete a requisição', async () => {
    saveSession({ access_token: 'velho', refresh_token: 'r1', user: { id: 'u', role: 'cashier' } });
    jest.spyOn(axios, 'post').mockResolvedValue({ data: { access_token: 'novo', refresh_token: 'r2' } });
    api.defaults.adapter = adapterQueAceita('novo');
    const res = await api.get('/orders/open');
    expect(res.data).toEqual({ ok: true });
    expect(localStorage.getItem('token')).toBe('novo');
  });

  test('sessão de antes desta versão (sem refresh_token) não tenta renovar', async () => {
    saveSession({ access_token: 'velho', user: { id: 'u', role: 'cashier' } });
    const post = jest.spyOn(axios, 'post');
    jest.spyOn(console, 'error').mockImplementation(() => {}); // jsdom não navega para /login
    api.defaults.adapter = adapterQueAceita('outro');
    await expect(api.get('/orders/open')).rejects.toBeTruthy();
    expect(post).not.toHaveBeenCalled();
    expect(localStorage.getItem('token')).toBeNull(); // limpou e foi para o login
  });

  test('outra aba já renovou: repete com o token novo sem renovar de novo', async () => {
    saveSession({ access_token: 'velho', refresh_token: 'r1', user: { id: 'u' } });
    const post = jest.spyOn(axios, 'post');
    api.defaults.adapter = (config) => {
      localStorage.setItem('token', 'da-outra-aba'); // a outra aba gravou no meio da requisição
      api.defaults.adapter = adapterQueAceita('da-outra-aba');
      return adapterQueAceita('da-outra-aba')(config);
    };
    const res = await api.get('/orders/open');
    expect(res.data).toEqual({ ok: true });
    expect(post).not.toHaveBeenCalled();
  });
});

const longe = () => jwt({ exp: Math.floor(Date.now() / 1000) + 10 * 3600 });

test('renovação recusada porque outra aba já trocou o token: vale o par novo, não o login', async () => {
  saveSession({ access_token: 'velho', refresh_token: 'r1', user: { id: 'u' } });
  jest.spyOn(axios, 'post').mockImplementation(() => {
    localStorage.setItem('refresh_token', 'r2'); // a outra aba trocou primeiro
    localStorage.setItem('token', 'novo');
    return Promise.reject({ response: { status: 401 } });
  });
  const data = await refreshSession();
  expect(data.refresh_token).toBe('r2');
  expect(localStorage.getItem('token')).toBe('novo');
});

test('esperando a trava de outra aba: usa o par que ela gravou', async () => {
  saveSession({ access_token: 'velho', refresh_token: 'r1', user: { id: 'u' } });
  localStorage.setItem('refresh_lock', `${Date.now()}|outra-aba`);
  const post = jest.spyOn(axios, 'post');
  setTimeout(() => {
    localStorage.setItem('refresh_token', 'r2');
    localStorage.setItem('token', longe());
    localStorage.removeItem('refresh_lock');
  }, 100);
  const data = await refreshSession();
  expect(post).not.toHaveBeenCalled();
  expect(data.refresh_token).toBe('r2');
  expect(localStorage.getItem('refresh_lock')).toBeNull();
});

test('trava esquecida por uma aba fechada vence e não impede renovar', async () => {
  saveSession({ access_token: 'velho', refresh_token: 'r1', user: { id: 'u' } });
  localStorage.setItem('refresh_lock', `${Date.now() - 60 * 1000}|aba-fechada`);
  jest.spyOn(axios, 'post').mockResolvedValue({ data: { access_token: 'novo', refresh_token: 'r2' } });
  await refreshSession();
  expect(localStorage.getItem('refresh_token')).toBe('r2');
  expect(localStorage.getItem('refresh_lock')).toBeNull();
});

test('com navigator.locks, a renovação roda dentro da trava do navegador', async () => {
  const nomes = [];
  Object.defineProperty(navigator, 'locks', {
    configurable: true, value: { request: (nome, fn) => { nomes.push(nome); return Promise.resolve().then(fn); } },
  });
  try {
    saveSession({ access_token: 'velho', refresh_token: 'r1', user: { id: 'u' } });
    jest.spyOn(axios, 'post').mockResolvedValue({ data: { access_token: 'novo', refresh_token: 'r2' } });
    await refreshSession();
    expect(nomes).toEqual(['gestor-renovar-sessao']);
  } finally {
    delete navigator.locks;
  }
});

test('Sair em outra aba derruba esta também', () => {
  saveSession({ access_token: longe(), refresh_token: 'r1', user: { id: 'u' } });
  const onExpired = jest.fn();
  const parar = startAutoRefresh({ onExpired });
  localStorage.removeItem('token');
  window.dispatchEvent(new StorageEvent('storage', { key: 'token', newValue: null }));
  expect(onExpired).toHaveBeenCalledTimes(1);
  parar();
});
