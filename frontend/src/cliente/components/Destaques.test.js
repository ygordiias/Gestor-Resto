import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import Destaques, { destaquesDe, INTERVALO_MS } from './Destaques';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
beforeEach(() => { jest.useFakeTimers(); container = document.createElement('div'); root = createRoot(container); });
afterEach(() => { act(() => root.unmount()); jest.useRealTimers(); });

const amos = { id: 'a', name: 'Amós', price: 30, featured: true, featured_label: 'PROMOÇÃO' };
const davi = { id: 'd', name: 'Davi', price: 28, featured: true, featured_label: 'NOVO', accompaniment: 'batata 100 g' };
const comum = { id: 'c', name: 'Coca', price: 7, featured: false };
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const render = (produtos, onPedir = () => {}) => act(() => root.render(<Destaques produtos={produtos} onPedir={onPedir} />));

test('sem produto marcado como destaque, o carrossel não aparece', () => {
  render([comum]);
  expect(container.innerHTML).toBe('');
  expect(destaquesDe(undefined)).toEqual([]);
});

test('mostra só os destaques, com o texto do selo, preço com vírgula e acompanhamento', () => {
  render([comum, amos, davi]);
  expect(q('destaque-a')).not.toBeNull();
  expect(q('destaque-selo').textContent).toBe('PROMOÇÃO');
  expect(container.textContent).toMatch(/R\$\s30,00/);
  expect(container.textContent).not.toMatch(/Coca/);
  expect(container.querySelectorAll('[data-testid^="destaque-ponto-"]').length).toBe(2);
});

test('passa sozinho para o próximo e os pontos levam a cada destaque', () => {
  render([amos, davi]);
  act(() => { jest.advanceTimersByTime(INTERVALO_MS); });
  expect(q('destaque-d')).not.toBeNull();
  expect(container.textContent).toMatch(/acompanha batata 100 g/);
  act(() => { q('destaque-ponto-0').click(); });
  expect(q('destaque-a')).not.toBeNull();
  expect(q('destaque-ponto-0').getAttribute('aria-current')).toBe('true');
  act(() => { jest.advanceTimersByTime(INTERVALO_MS * 3); }); // tocou: para de passar sozinho
  expect(q('destaque-a')).not.toBeNull();
});

test('um destaque só: sem pontos nem setas; "Pedir" abre o produto', () => {
  const onPedir = jest.fn();
  render([amos], onPedir);
  expect(container.querySelector('[data-testid^="destaque-ponto-"]')).toBeNull();
  expect(container.querySelector('[aria-label="Próximo destaque"]')).toBeNull();
  act(() => { q('destaque-pedir').click(); });
  expect(onPedir).toHaveBeenCalledWith(amos);
});
