import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import ProdutoSheet from './ProdutoSheet';

const mockCardapio = { combo: null };
jest.mock('../Cardapio', () => ({ useCardapio: () => mockCardapio }));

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

  expect(q('sheet-add').disabled).toBe(true);
  expect(q('sheet-falta').textContent).toBe('Falta escolher: Como você quer?');
  await act(async () => { q('sheet-add').click(); });
  expect(onAdd).not.toHaveBeenCalled();

  await act(async () => { q('opt-o-combo').click(); });
  expect(q('group-g-refri')).not.toBeNull();
  expect(q('sheet-falta').textContent).toBe('Falta escolher: Refrigerante');

  await act(async () => { q('opt-o-coca').click(); q('sheet-plus').click(); });
  expect(q('sheet-add').textContent).toBe('Adicionar • R$ 88,00');
  await act(async () => { q('sheet-add').click(); });
  expect(onAdd).toHaveBeenCalledWith(AMOS, { selected: { 'g-como': ['o-combo'], 'g-refri': ['o-coca'] }, notes: '', quantity: 2 });
  expect(onClose).toHaveBeenCalled();
});

test('lanche do site com batata inclusa mostra "Acompanha batata 100 g"', async () => {
  const product = { id: 'p-davi', name: 'Davi', price: 38, option_groups: [], accompaniment: 'batata 100 g' };
  await act(async () => { root.render(<ProdutoSheet product={product} onAdd={() => {}} onClose={() => {}} />); });
  expect(q('sheet-accompaniment').textContent).toBe('Acompanha batata 100 g');
  expect(q('sheet-add').textContent).toBe('Adicionar • R$ 38,00');
});

const TURBINE = { id: 'p1', name: 'Davi', price: 30, option_groups: [
  { id: 'g', name: 'Turbine seu lanche', required: false, min: 0, max: 3, show_if: null, options: [
    { id: 'o-bacon', name: 'Bacon', price: 7.5 }, { id: 'o-ovo', name: 'Ovo', price: 3 }] }] };

test('adicionais com + e −: repete, soma no preço e para no máximo do grupo', async () => {
  const onAdd = jest.fn();
  await act(async () => { root.render(<ProdutoSheet product={TURBINE} onAdd={onAdd} onClose={() => {}} />); });
  expect(q('group-g').textContent).toContain('OPCIONAL');
  expect(q('group-g').textContent).toContain('Até 3');
  expect(q('opt-o-bacon').textContent).toContain('+ R$ 7,50');
  expect(q('opt-o-bacon-menos')).toBeNull();
  for (const id of ['opt-o-bacon-mais', 'opt-o-bacon-mais', 'opt-o-ovo-mais']) {
    await act(async () => { q(id).click(); });
  }
  expect(q('opt-o-bacon-qtd').textContent).toBe('2');
  expect(q('sheet-add').textContent).toBe('Adicionar • R$ 48,00');
  expect(q('opt-o-bacon-mais').disabled).toBe(true);
  await act(async () => { q('opt-o-ovo-menos').click(); });
  expect(q('opt-o-bacon-mais').disabled).toBe(false);
  await act(async () => { q('sheet-add').click(); });
  expect(onAdd.mock.calls[0][1].selected).toEqual({ g: ['o-bacon', 'o-bacon'] });
});

test('mínimo maior que 1 segura o botão; Esc fecha', async () => {
  const onClose = jest.fn();
  const product = { ...TURBINE, option_groups: [{ ...TURBINE.option_groups[0], required: true, min: 2 }] };
  await act(async () => { root.render(<ProdutoSheet product={product} onAdd={() => {}} onClose={onClose} />); });
  expect(q('group-g').textContent).toContain('Escolha de 2 a 3');
  await act(async () => { q('opt-o-ovo-mais').click(); });
  expect(q('sheet-add').disabled).toBe(true);
  await act(async () => { q('opt-o-ovo-mais').click(); });
  expect(q('sheet-add').disabled).toBe(false);
  await act(async () => { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })); });
  expect(onClose).toHaveBeenCalled();
});

test('Voltar do celular fecha a folha; fechar pelo X desfaz o passo do histórico', async () => {
  const onClose = jest.fn();
  await act(async () => { root.render(<ProdutoSheet product={TURBINE} onAdd={() => {}} onClose={onClose} />); });
  expect(window.history.state.folha).toBe(true);
  await act(async () => { window.dispatchEvent(new PopStateEvent('popstate')); });
  expect(onClose).toHaveBeenCalledTimes(1);
  act(() => root.unmount());
  const voltar = jest.spyOn(window.history, 'back').mockImplementation(() => {});
  root = createRoot(container);
  await act(async () => { root.render(<ProdutoSheet product={TURBINE} onAdd={() => {}} onClose={() => {}} />); });
  act(() => root.unmount());
  expect(voltar).toHaveBeenCalledTimes(1);
  voltar.mockRestore();
  root = createRoot(container);
});

describe('transformar em combo', () => {
  const LANCHE = { id: 'p-davi', name: 'Davi', price: 40, option_groups: [], combo: true };
  const COCA = { id: 'coca', name: 'Coca-Cola lata', menu_price: 8.5, price: 7.5, on_promo: false };
  const SUCO = { id: 'suco', name: 'Suco', menu_price: 9.9, price: 9.9, on_promo: false };
  beforeEach(() => { mockCardapio.combo = { discount: 1, drinks: [COCA, SUCO] }; });
  afterEach(() => { mockCardapio.combo = null; });
  const abrir = (props) => act(() => root.render(<ProdutoSheet product={LANCHE} onClose={() => {}} onAdd={() => {}} {...props} />));
  const tocar = (id) => act(() => q(id).click());

  test('escolhe a bebida, mostra preço e desconto e manda para a sacola', () => {
    const onAdd = jest.fn();
    abrir({ onAdd });
    expect(q('combo-coca')).toBeNull();
    tocar('combo-abrir');
    tocar('combo-coca');
    expect(q('combo-escolhido').textContent).toContain('Combo: + Coca-Cola lata R$ 7,50');
    expect(q('combo-escolhido').textContent).toContain('desconto do combo R$ 1,00');
    expect(q('combo-suco')).toBeNull();
    expect(q('sheet-add').textContent).toContain('R$ 47,50');
    tocar('sheet-add');
    expect(onAdd.mock.calls[0][1].combo).toEqual(COCA);
  });

  test('sem desconto não fala em desconto; Tirar volta ao lanche sozinho', () => {
    abrir({ inicial: { selected: {}, quantity: 2, combo: SUCO } });
    expect(q('combo-escolhido').textContent).not.toContain('desconto');
    expect(q('sheet-add').textContent).toContain('R$ 99,80');
    tocar('combo-tirar');
    expect(q('sheet-add').textContent).toContain('R$ 80,00');
  });

  test('produto que não vira combo não mostra a opção', () => {
    abrir({ product: { ...LANCHE, combo: false } });
    expect(q('combo')).toBeNull();
  });
});
