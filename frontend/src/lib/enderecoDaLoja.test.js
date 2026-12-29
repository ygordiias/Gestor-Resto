// Domínio do cliente (emausburguer.com.br) x domínio da equipe (gestorresto.com.br): HTML e links.
import { lojaNaRaiz } from './enderecoDaLoja';
import { siteTrackingLink } from './siteOrderLink';

const fs = require('fs');
const path = require('path');
const { paginas } = require('../../plugins/html-da-loja');

const modelo = fs.readFileSync(path.join(__dirname, '../../public/index.html'), 'utf8');
const daEquipe = paginas(modelo, false);
const doCliente = paginas(modelo, true);

// Roda o script que está de fato no HTML publicado, com um endereço falso no lugar da página.
function abrir(url, html) {
  const script = html.match(/<head><script>([\s\S]*?)<\/script>/)[1];
  const { hostname, pathname, search, hash } = new URL(url);
  const janela = { location: { hostname, pathname, search, hash, replace: jest.fn() } };
  // eslint-disable-next-line no-new-func
  new Function('window', script)(janela);
  const [ida] = janela.location.replace.mock.calls;
  expect(Boolean(janela.__trocandoDePagina)).toBe(Boolean(ida));
  return ida ? ida[0] : null;
}

test('a loja fica na raiz só no domínio do cliente', () => {
  expect(['emausburguer.com.br', 'www.emausburguer.com.br'].map(h => lojaNaRaiz(h))).toEqual([true, true]);
  expect(['gestorresto.com.br', 'localhost', 'emausburguer.com.br.golpe.com'].map(h => lojaNaRaiz(h))).toEqual([false, false, false]);
});

test('site do cliente: o HTML inicial da raiz já é o do EMAÚS, com o app abrindo em "/"', () => {
  expect(Object.keys(doCliente)).toEqual(['index.html']);
  const doc = new DOMParser().parseFromString(doCliente['index.html'], 'text/html');
  expect(doc.querySelector('link[rel="manifest"]').getAttribute('href')).toBe('/emaus-manifest.json');
  expect(doc.querySelector('meta[name="apple-mobile-web-app-title"]').content).toBe('EMAÚS');
  expect(doc.querySelector('meta[property="og:url"]').content).toBe('https://emausburguer.com.br/');
  expect(doc.querySelector('meta[property="og:image"]').content).toBe('https://emausburguer.com.br/pedir-icones/previa-link.png');
  expect(doc.head.innerHTML).not.toMatch(/"\/manifest\.json"|Gestor Restô/);
});

test('site da equipe: "/" é do Gestor e /pedir é do EMAÚS', () => {
  expect(daEquipe['index.html']).toMatch(/href="(%PUBLIC_URL%)?\/manifest\.json"/);
  expect(daEquipe['index.html']).toContain('Gestor Restô');
  expect(daEquipe['pedir/index.html']).toContain('href="/pedir-manifest.json"');
});

test('www vai para o domínio sem www, sem perder o caminho', () => {
  for (const html of [doCliente['index.html'], daEquipe['index.html'], daEquipe['pedir/index.html']]) {
    expect(abrir('https://www.emausburguer.com.br/acompanhar/abc?x=1#y', html)).toBe('https://emausburguer.com.br/acompanhar/abc?x=1#y');
    expect(abrir('https://emausburguer.com.br/', html)).toBeNull();
  }
});

test('gestorresto.com.br continua igual; só "/pedir" com o HTML do Gestor vai para "/pedir/", sem laço', () => {
  const site = 'https://gestorresto.com.br';
  for (const rota of ['/', '/login', '/dashboard', '/cliente/x', '/pedir/', '/pedir/acompanhar/abc']) expect(abrir(site + rota, daEquipe['index.html'])).toBeNull();
  expect(abrir(`${site}/pedir?a=1`, daEquipe['index.html'])).toBe('/pedir/?a=1');
  expect(abrir(`${site}/pedir`, daEquipe['pedir/index.html'])).toBeNull();
});

test('link do pedido copiado pela equipe sai no domínio do cliente, sem /pedir', () => {
  expect(siteTrackingLink({ origin: 'web', tracking_token: 'abc' })).toBe('https://emausburguer.com.br/acompanhar/abc');
});
