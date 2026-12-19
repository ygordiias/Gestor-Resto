import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import ProdutoSheet from './ProdutoSheet';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const AMOS = { id: 'p-amos', name: 'Amós', price: 30, option_groups: [
  { id: 'g-como', name: 'Como você quer?', required: true, max: 1, show_if: null, options: [
    { id: 'o-so', name: 'Só o lanche', price: 0 }, { id: 'o-combo', name: '+ batata + refri', price: 14 }] },
  { id: 'g-refri', name: 'Refrigerante', required: true, max: 1, show_if: 'o-combo', options: [
    { id: 'o-coca', name: 'Coca-Cola lata', price: 0 }] },
] };

let container;
let root;
const q = (id) => container.querySelector(`[data-testid="${id}"]`);

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});
afterEach(() => { act(() => root.unmount()); container.remove(); });

test('pede o refri quando escolhe o combo e só então adiciona, com o preço somado', async () => {
  const onAdd = jest.fn();
  const onClose = jest.fn();
  await act(async () => { root.render(<ProdutoSheet product={AMOS} onAdd={onAdd} onClose={onClose} />); });
  expect(q('group-g-refri')).toBeNull();

  await act(async () => { q('sheet-add').click(); });
  expect(q('sheet-warning').textContent).toBe('Escolha uma opção em “Como você quer?”.');

  await act(async () => { q('opt-o-combo').click(); });
  expect(q('group-g-refri')).not.toBeNull();
  await act(async () => { q('sheet-add').click(); });
  expect(q('sheet-warning').textContent).toBe('Escolha uma opção em “Refrigerante”.');

  await act(async () => { q('opt-o-coca').click(); q('sheet-plus').click(); });
  expect(q('sheet-add').textContent).toBe('Adicionar · R$ 88,00');
  await act(async () => { q('sheet-add').click(); });
  expect(onAdd).toHaveBeenCalledWith(AMOS, { selected: { 'g-como': ['o-combo'], 'g-refri': ['o-coca'] }, notes: '', quantity: 2 });
  expect(onClose).toHaveBeenCalled();
});

test('lanche do site com batata inclusa mostra "Acompanha batata 100 g"', async () => {
  const product = { id: 'p-davi', name: 'Davi', price: 38, option_groups: [], accompaniment: 'batata 100 g' };
  await act(async () => { root.render(<ProdutoSheet product={product} onAdd={() => {}} onClose={() => {}} />); });
  expect(q('sheet-accompaniment').textContent).toBe('Acompanha batata 100 g');
  expect(q('sheet-add').textContent).toBe('Adicionar · R$ 38,00');
});
