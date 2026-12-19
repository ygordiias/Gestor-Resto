import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import ProdutoCard from './ProdutoCard';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
beforeEach(() => { container = document.createElement('div'); root = createRoot(container); });
afterEach(() => act(() => root.unmount()));

const render = (product) => act(() => root.render(<ProdutoCard product={product} onOpen={() => {}} />));

test('produto sem foto mostra o logo do EMAÚS no fundo laranja-claro, sem emoji', () => {
  render({ id: 'p1', name: 'Sansão', price: 32 });
  const semFoto = container.querySelector('[data-testid="sem-foto-p1"]');
  expect(semFoto.className).toContain('loja-sem-foto');
  expect(semFoto.querySelector('[data-testid="logo-emaus"]')).not.toBeNull();
  expect(container.textContent).not.toMatch(/🍽/u);
});

test('produto com foto mostra a foto, sem o logo', () => {
  render({ id: 'p2', name: 'Davi', price: 30, image_url: 'https://exemplo.test/davi.jpg' });
  expect(container.querySelector('img').getAttribute('src')).toContain('davi.jpg');
  expect(container.querySelector('img').getAttribute('loading')).toBe('lazy');
  expect(container.querySelector('[data-testid="logo-emaus"]')).toBeNull();
});

test('PROMO e preço riscado só quando há preço cheio maior', () => {
  render({ id: 'p3', name: 'Elias', price: 27, original_price: 30 });
  expect(container.querySelector('[data-testid="promo-p3"]').textContent).toBe('PROMO');
  expect(container.querySelector('s').textContent).toBe('R$ 30,00');
  render({ id: 'p3', name: 'Elias', price: 30, original_price: null });
  expect(container.querySelector('s')).toBeNull();
});
