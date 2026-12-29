import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import InstalarApp from './components/InstalarApp';
import { ehIphone, lerConvite } from './instalarApp';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1';
let root; let caixa;
const montar = () => { caixa = document.createElement('div'); root = createRoot(caixa); act(() => root.render(<InstalarApp />)); };
const botao = () => caixa.querySelector('[data-testid="instalar-app"]');
const convidar = () => {
  const e = new Event('beforeinstallprompt', { cancelable: true });
  e.prompt = jest.fn(() => Promise.resolve());
  act(() => { window.dispatchEvent(e); });
  return e;
};
const navegador = (ua) => jest.spyOn(window.navigator, 'userAgent', 'get').mockReturnValue(ua);

beforeEach(() => window.history.pushState({}, '', '/pedir'));
afterEach(() => {
  act(() => { window.dispatchEvent(new Event('appinstalled')); });
  act(() => root?.unmount());
  jest.restoreAllMocks();
  delete window.matchMedia;
});

test('Android: o botão só aparece com o convite do Chrome e abre a instalação', async () => {
  montar();
  expect(botao()).toBeNull();
  const e = convidar();
  expect(e.defaultPrevented).toBe(true);
  await act(async () => botao().click());
  expect(e.prompt).toHaveBeenCalledTimes(1);
  expect(botao()).toBeNull(); // o convite só vale uma vez
});

test('fora da loja o convite fica com o navegador (Gestor)', () => {
  window.history.pushState({}, '', '/login');
  montar();
  expect(convidar().defaultPrevented).toBe(false);
  expect(lerConvite()).toBeNull();
});

test('iPhone: o botão mostra o caminho pelo Compartilhar', () => {
  navegador(IPHONE);
  montar();
  expect(caixa.textContent).not.toMatch(/Compartilhar/);
  act(() => botao().click());
  expect(caixa.textContent).toMatch(/Compartilhar › Adicionar à Tela de Início/);
});

test('com o app já aberto pelo ícone, o botão não aparece', () => {
  navegador(IPHONE);
  window.matchMedia = () => ({ matches: true });
  montar();
  convidar();
  expect(botao()).toBeNull();
});

test('iPad conta como iPhone; Instagram, Mac e Android não', () => {
  expect(ehIphone({ userAgent: 'Macintosh', platform: 'MacIntel', maxTouchPoints: 5 })).toBe(true);
  expect(ehIphone({ userAgent: 'Macintosh', platform: 'MacIntel', maxTouchPoints: 0 })).toBe(false);
  expect(ehIphone({ userAgent: `${IPHONE} Instagram 300.0` })).toBe(false);
  expect(ehIphone({ userAgent: 'Mozilla/5.0 (Linux; Android 15) Chrome/143' })).toBe(false);
});
