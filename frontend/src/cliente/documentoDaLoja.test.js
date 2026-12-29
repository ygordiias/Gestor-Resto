import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { CLASSE, COR_DA_BARRA, useDocumentoDaLoja } from './documentoDaLoja';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

function Loja() { useDocumentoDaLoja(); return null; }

test('na loja o documento fica claro; ao sair, volta o do Gestor', () => {
  document.head.innerHTML = '<meta name="theme-color" content="#111827"><meta name="viewport" content="width=device-width">';
  const root = createRoot(document.createElement('div'));
  act(() => root.render(<Loja />));
  expect(document.documentElement.classList.contains(CLASSE)).toBe(true);
  expect(document.querySelector('meta[name="theme-color"]').content).toBe(COR_DA_BARRA);
  expect(document.querySelector('meta[name="viewport"]').content).toBe('width=device-width, viewport-fit=cover');
  act(() => root.unmount());
  expect(document.documentElement.classList.contains(CLASSE)).toBe(false);
  expect(document.querySelector('meta[name="theme-color"]').content).toBe('#111827');
  expect(document.querySelector('meta[name="viewport"]').content).toBe('width=device-width');
});

test('pela loja instala o EMAÚS; fora dela, o Gestor', () => {
  document.head.innerHTML = '<link rel="manifest" href="/manifest.json"><meta name="apple-mobile-web-app-title" content="Gestor Restô">'
    + '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">';
  const ler = () => [document.querySelector('link[rel="manifest"]').getAttribute('href'),
    document.querySelector('meta[name="apple-mobile-web-app-title"]').content,
    document.querySelector('meta[name="apple-mobile-web-app-status-bar-style"]').content,
    document.querySelector('link[rel="apple-touch-icon"]')?.getAttribute('href'),
    [...document.querySelectorAll('link[rel="icon"]')].map(l => `${l.getAttribute('sizes')} ${l.getAttribute('href')}`)];
  const root = createRoot(document.createElement('div'));
  act(() => root.render(<Loja />));
  expect(ler()).toEqual(['/pedir-manifest.json', 'EMAÚS', 'default', '/pedir-icones/apple-touch-icon.png',
    [16, 32, 48].map(n => `${n}x${n} /pedir-icones/favicon-${n}.png`)]);
  expect(document.querySelectorAll('link[rel="manifest"]')).toHaveLength(1);
  act(() => root.unmount());
  expect(ler()).toEqual(['/manifest.json', 'Gestor Restô', 'black-translucent', undefined, []]);
});

// O iPhone lê o HTML que veio do servidor: aqui nada de React na primeira parte.
test('o HTML inicial do /pedir já é o do EMAÚS, igual ao que o React deixaria; ao sair, volta o do Gestor', () => {
  const fs = require('fs'); const path = require('path');
  const { htmlDaLoja } = require('../../plugins/html-da-loja');
  const doGestor = fs.readFileSync(path.join(__dirname, '../../public/index.html'), 'utf8').replace(/%PUBLIC_URL%/g, '');
  const cabeca = (html) => new DOMParser().parseFromString(html, 'text/html').head.innerHTML;
  const tags = (raiz) => [...raiz.querySelectorAll('link, meta[name]:not([name="viewport"])')]
    .map(e => [e.getAttribute('rel') || e.name, e.getAttribute('sizes') || '', e.getAttribute('href') || e.content].join(' ')).sort();

  document.head.innerHTML = cabeca(htmlDaLoja(doGestor));
  const inicial = tags(document.head);
  expect(inicial).toEqual(expect.arrayContaining(['manifest  /pedir-manifest.json', 'apple-mobile-web-app-title  EMAÚS',
    'apple-touch-icon  /pedir-icones/apple-touch-icon.png', 'theme-color  #FFFAF5']));
  expect(document.head.innerHTML).not.toMatch(/"\/manifest\.json"|content="Gestor Restô|<title>Gestor/);

  const root = createRoot(document.createElement('div'));
  act(() => root.render(<Loja />));
  expect(tags(document.head)).toEqual(inicial);
  act(() => root.unmount());
  const semDescricao = (l) => l.filter(t => !/^(description|twitter:)/.test(t)); // só importam no HTML inicial
  const depois = semDescricao(tags(document.head));
  document.head.innerHTML = cabeca(doGestor);
  expect(depois).toEqual(semDescricao(tags(document.head)));
});

test('prévia do link: título, imagem 1200x630 e endereço completos no HTML inicial', () => {
  const fs = require('fs'); const path = require('path');
  const { htmlDaLoja } = require('../../plugins/html-da-loja');
  const { URL_DA_LOJA } = require('../lib/enderecoDaLoja');
  const publico = path.join(__dirname, '../../public');
  const doGestor = fs.readFileSync(path.join(publico, 'index.html'), 'utf8');
  const doc = new DOMParser().parseFromString(htmlDaLoja(doGestor), 'text/html');
  const ler = (p) => doc.querySelector(`meta[property="${p}"], meta[name="${p}"]`)?.content;
  expect(ler('og:title')).toBe('EMAÚS Hamburgueria – Peça online');
  expect(ler('og:description')).toBeTruthy();
  expect(ler('og:type')).toBe('website');
  expect(ler('og:url')).toBe('https://emausburguer.com.br/');
  expect(ler('twitter:card')).toBe('summary_large_image');
  expect(URL_DA_LOJA).toBe('https://emausburguer.com.br');
  expect(ler('og:image').startsWith(`${URL_DA_LOJA}/`)).toBe(true);
  const png = fs.readFileSync(path.join(publico, ler('og:image').slice(URL_DA_LOJA.length)));
  expect([png.readUInt32BE(16), png.readUInt32BE(20)]).toEqual([1200, 630]);
  expect(png.length).toBeLessThan(300 * 1024); // o WhatsApp ignora imagem pesada
  expect(doGestor).not.toMatch(/og:|twitter:/);
});

test('se o index.html perder uma tag, o build para em vez de publicar o /pedir como Gestor', () => {
  const { htmlDaLoja } = require('../../plugins/html-da-loja');
  expect(() => htmlDaLoja('<head><title>x</title></head>')).toThrow(/html-da-loja/);
});

test('manifesto do EMAÚS abre no /pedir e os ícones existem no tamanho declarado', () => {
  const fs = require('fs'); const path = require('path');
  const publico = path.join(__dirname, '../../public');
  const m = JSON.parse(fs.readFileSync(path.join(publico, 'pedir-manifest.json'), 'utf8'));
  expect(m).toMatchObject({ id: '/pedir', name: 'EMAÚS – Pedidos', short_name: 'EMAÚS', start_url: '/pedir', scope: '/pedir',
    display: 'standalone', theme_color: '#C2410C', background_color: '#C2410C' });
  expect(m.icons.map(i => `${i.purpose} ${i.sizes}`)).toEqual(['any 192x192', 'any 512x512', 'maskable 512x512']);
  for (const i of [...m.icons, { src: '/pedir-icones/apple-touch-icon.png', sizes: '180x180' },
    ...[16, 32, 48].map(n => ({ src: `/pedir-icones/favicon-${n}.png`, sizes: `${n}x${n}` }))]) {
    const png = fs.readFileSync(path.join(publico, i.src));
    expect(`${png.readUInt32BE(16)}x${png.readUInt32BE(20)}`).toBe(i.sizes);
  }
  // No domínio do cliente, o mesmo app abre na raiz.
  const daRaiz = JSON.parse(fs.readFileSync(path.join(publico, 'emaus-manifest.json'), 'utf8'));
  expect(daRaiz).toEqual({ ...m, id: '/', start_url: '/', scope: '/' });
  const gestor = JSON.parse(fs.readFileSync(path.join(publico, 'manifest.json'), 'utf8'));
  expect(gestor).toMatchObject({ name: 'Gestor Restô', start_url: '/' });
});

test('sem as fontes e o fundo do tema antigo no CSS da loja; fontes só do @fontsource', () => {
  const fs = require('fs'); const path = require('path');
  const css = ['loja-tokens.css', 'emaus-theme.css'].map(f => fs.readFileSync(path.join(__dirname, f), 'utf8')).join('\n');
  expect(css).not.toMatch(/DM Sans|Plus Jakarta|#0f1729|googleapis|gstatic/i);
  expect(css).toMatch(/@fontsource-variable\/bricolage-grotesque/);
  expect(css).toMatch(/@fontsource-variable\/inter/);
  expect(css).toMatch(/html\.loja-documento body/);
});
