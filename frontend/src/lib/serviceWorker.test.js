// public/sw.js: só intercepta o próprio site e nunca deixa promessa rejeitada (erro no Console).
const fs = require('fs');
const path = require('path');
const CODIGO = fs.readFileSync(path.join(__dirname, '../../public/sw.js'), 'utf8');

function carregar({ fetchFalha = false } = {}) {
  const ouvintes = {};
  const cache = { put: jest.fn(() => Promise.resolve()), addAll: jest.fn(() => Promise.resolve()) };
  const ambiente = {
    self: { location: { origin: 'https://loja.exemplo' }, addEventListener: (n, fn) => { ouvintes[n] = fn; },
      skipWaiting: () => {}, clients: { claim: () => {}, matchAll: async () => [] } },
    caches: { open: jest.fn(() => Promise.resolve(cache)), match: jest.fn(() => Promise.resolve(undefined)), keys: async () => [] },
    fetch: jest.fn(() => (fetchFalha ? Promise.reject(new TypeError('Failed to fetch'))
      : Promise.resolve({ ok: true, clone() { return this; } }))),
    Response: { error: () => ({ type: 'error' }) },
    URL,
  };
  // eslint-disable-next-line no-new-func
  new Function(...Object.keys(ambiente), CODIGO)(...Object.values(ambiente));
  const disparar = (url, extra = {}) => {
    let resposta = null;
    ouvintes.fetch({ request: { url, method: 'GET', mode: 'no-cors', ...extra }, respondWith: (p) => { resposta = p; } });
    return resposta;
  };
  return { disparar, ambiente };
}

test('outros endereços e extensões do navegador ficam com o navegador', () => {
  const { disparar, ambiente } = carregar();
  expect(disparar('chrome-extension://abc/script.js')).toBeNull();
  expect(disparar('https://api.exemplo/api/public/config')).toBeNull();
  expect(disparar('http://127.0.0.1:9/foto.jpg')).toBeNull();
  expect(ambiente.fetch).not.toHaveBeenCalled();
});

test('sem rede, nada vira promessa rejeitada (o que aparecia como erro no Console)', async () => {
  const { disparar } = carregar({ fetchFalha: true });
  const urls = ['https://loja.exemplo/logo.png', 'https://loja.exemplo/api/x', 'https://loja.exemplo/static/js/main.js'];
  for (const u of urls) await expect(disparar(u)).resolves.toEqual({ type: 'error' });
  await expect(disparar('https://loja.exemplo/pedir', { mode: 'navigate' })).resolves.toEqual({ type: 'error' });
});

test('POST e socket.io não passam pelo service worker', () => {
  const { disparar } = carregar();
  expect(disparar('https://loja.exemplo/api/public/pedido', { method: 'POST' })).toBeNull();
  expect(disparar('https://loja.exemplo/socket.io/?EIO=4')).toBeNull();
});

test('manifestos e ícones do app do cliente vêm da rede antes do cache (logo nova chega)', async () => {
  const { disparar, ambiente } = carregar();
  for (const u of ['/pedir-manifest.json', '/manifest.json', '/pedir-icones/icon-192.png']) await disparar(`https://loja.exemplo${u}`);
  expect(ambiente.fetch).toHaveBeenCalledTimes(3);
  expect(ambiente.caches.match).not.toHaveBeenCalled();
});

test('depois de um deploy, o HTML vem do servidor, não do cache do navegador nem do service worker', async () => {
  const { disparar, ambiente } = carregar();
  for (const u of ['/pedir', '/', '/login']) await disparar(`https://loja.exemplo${u}`, { mode: 'navigate' });
  expect(ambiente.fetch.mock.calls.map(([r, o]) => [new URL(r.url).pathname, o])).toEqual(
    ['/pedir', '/', '/login'].map(u => [u, { cache: 'no-cache' }]));
  expect(ambiente.caches.match).not.toHaveBeenCalled();
});

test('sem rede, o ícone do app abre o /pedir guardado, nunca a página do Gestor', async () => {
  const { disparar, ambiente } = carregar({ fetchFalha: true });
  await disparar('https://loja.exemplo/pedir', { mode: 'navigate' });
  expect(ambiente.caches.match.mock.calls.map(([r]) => r.url)).toEqual(['https://loja.exemplo/pedir']);
});

// Cache de verdade (em memória), para provar o que volta em cada endereço sem rede.
test('o /pedir nunca recebe o HTML do Gestor guardado, nem o da versão anterior do cache', async () => {
  const caixas = new Map([['dynamic-v5', new Map([['https://loja.exemplo/pedir', 'GESTOR']])]]);
  const abrirCaixa = (n) => { if (!caixas.has(n)) caixas.set(n, new Map()); return caixas.get(n); };
  const chave = (r) => new URL(r.url || r, 'https://loja.exemplo').href;
  const ouvintes = {}; let online = true;
  const servidor = (r) => { const v = new URL(chave(r)).pathname.startsWith('/pedir') ? 'EMAUS' : 'GESTOR'; return { ok: true, v, clone: () => ({ v }) }; };
  const ambiente = {
    self: { location: { origin: 'https://loja.exemplo' }, addEventListener: (n, fn) => { ouvintes[n] = fn; }, skipWaiting() {}, clients: { claim() {} } },
    caches: {
      open: async (n) => ({ put: async (r, x) => { abrirCaixa(n).set(chave(r), x.v); }, addAll: async (l) => l.forEach(u => abrirCaixa(n).set(chave(u), 'GESTOR')) }),
      keys: async () => [...caixas.keys()], delete: async (n) => caixas.delete(n),
      match: async (r) => { for (const c of caixas.values()) if (c.has(chave(r))) return { v: c.get(chave(r)) }; return undefined; },
    },
    fetch: async (r) => { if (!online) throw new TypeError('Failed to fetch'); return servidor(r); },
    Response: { error: () => ({ v: 'ERRO DE REDE' }) }, URL,
  };
  // eslint-disable-next-line no-new-func
  new Function(...Object.keys(ambiente), CODIGO)(...Object.values(ambiente));
  const evento = async (n) => { let p; ouvintes[n]({ waitUntil: (x) => { p = x; } }); await p; };
  const navegar = async (u) => { let p; ouvintes.fetch({ request: { url: `https://loja.exemplo${u}`, method: 'GET', mode: 'navigate' }, respondWith: (x) => { p = x; } }); const r = await p; await new Promise(ok => setTimeout(ok)); return r.v; };

  await evento('install'); await evento('activate');
  online = false; // "/" e "/index.html" do Gestor estão guardados
  expect([await navegar('/'), await navegar('/pedir'), await navegar('/pedir/acompanhar/abc')]).toEqual(['GESTOR', 'ERRO DE REDE', 'ERRO DE REDE']);
  online = true;
  expect([await navegar('/pedir'), await navegar('/pedir/acompanhar/abc')]).toEqual(['EMAUS', 'EMAUS']);
  online = false;
  expect([await navegar('/pedir'), await navegar('/pedir/acompanhar/abc'), await navegar('/')]).toEqual(['EMAUS', 'EMAUS', 'GESTOR']);
});
