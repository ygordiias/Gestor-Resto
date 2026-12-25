import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import CardapioPage from './CardapioPage';
import InicioPage from './InicioPage';
import { LojaConfigProvider } from '../LojaConfig';
import { CardapioProvider } from '../Cardapio';
import { guardarPedido, lerPedidos } from '../pedidosDoAparelho';

const mockNavigate = jest.fn();
jest.mock('react-router-dom', () => ({ useNavigate: () => mockNavigate }), { virtual: true });
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const prod = (id, name, category_id) => ({ id, name, price: 10, category_id, option_groups: [] });
const CARDAPIO = {
  categories: [{ id: 'lan', name: 'Lanches' }, { id: 'beb', name: 'Bebidas' }],
  products: [prod('coca', 'Coca', 'beb'), prod('davi', 'Davi', 'lan'), prod('solto', 'Solto', 'apagada')],
};
let container; let root; let observar; let pedido;
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const todos = (p) => [...container.querySelectorAll(`[data-testid^="${p}"]`)].map(e => e.dataset.testid);
const json = (body, status = 200) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
const onAbrir = jest.fn();
const abrir = (Pagina = CardapioPage, props = {}) => act(async () => {
  root.render(<LojaConfigProvider><CardapioProvider><Pagina onAbrir={onAbrir} {...props} /></CardapioProvider></LojaConfigProvider>);
});

beforeEach(() => {
  window.localStorage.clear();
  mockNavigate.mockClear();
  pedido = () => json({ order_code: 'EM-0007', status: 'preparing', finished_at: null });
  global.fetch = jest.fn((url) => (url.includes('/public/cardapio') ? json(CARDAPIO) : url.includes('/public/pedido/') ? pedido() : json({})));
  global.IntersectionObserver = class { constructor(fn) { observar = fn; } observe() {} disconnect() {} };
  Element.prototype.scrollIntoView = jest.fn();
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});
afterEach(() => { act(() => root.unmount()); container.remove(); delete global.fetch; delete global.IntersectionObserver; });

test('seções na ordem das categorias; produto de categoria apagada vai para "Outros"', async () => {
  await abrir();
  expect(todos('secao-')).toEqual(['secao-lan', 'secao-beb', 'secao-outros']);
  expect(q('secao-lan').textContent).toContain('Davi');
  expect(todos('cat-')).toEqual(['cat-lan', 'cat-beb', 'cat-outros']);
});

test('a barra acompanha a rolagem e, ao tocar, desce até a seção sem pular', async () => {
  await abrir();
  const ver = (id, isIntersecting) => act(async () => observar([{ target: { id: `secao-${id}` }, isIntersecting }]));
  expect(q('cat-lan').getAttribute('aria-current')).toBe('true');
  await ver('beb', true);
  expect(q('cat-beb').getAttribute('aria-current')).toBe('true');
  await act(async () => { q('cat-outros').click(); });
  expect(Element.prototype.scrollIntoView).toHaveBeenCalledWith({ behavior: 'smooth', block: 'start' });
  await ver('lan', true); // passando por cima no caminho
  expect(q('cat-outros').getAttribute('aria-current')).toBe('true');
  act(() => { window.dispatchEvent(new Event('wheel')); });
  await ver('beb', false);
  expect(q('cat-lan').getAttribute('aria-current')).toBe('true');
});

test('pedido feito neste aparelho aparece no topo e abre pelo link secreto', async () => {
  guardarPedido({ token: 'segredo', codigo: 'EM-0007' });
  await abrir(InicioPage);
  expect(q('pedido-em-andamento').textContent).toMatch(/Seu pedido em andamento.*EM-0007.*Preparando/);
  await act(async () => { q('andamento-EM-0007').click(); });
  expect(mockNavigate).toHaveBeenCalledWith('/pedir/acompanhar/segredo');
  await act(async () => { q('esquecer-pedidos').click(); });
  expect(q('pedido-em-andamento')).toBeNull();
});

test('entregue há mais de 2 h some; link que não existe mais sai do aparelho', async () => {
  guardarPedido({ token: 'a', codigo: 'EM-0001' });
  pedido = () => json({ status: 'delivered', finished_at: new Date(Date.now() - 2.5 * 3600000).toISOString() });
  await abrir(InicioPage);
  expect(q('pedido-em-andamento')).toBeNull();
  act(() => root.unmount());
  root = createRoot(container);
  guardarPedido({ token: 'b', codigo: 'EM-0002' });
  pedido = () => json({}, 404);
  await abrir(InicioPage);
  expect(lerPedidos()).toEqual([]);
});

test('atalho do Início abre o Cardápio já na categoria, uma vez só', async () => {
  await abrir(InicioPage);
  await act(async () => { q('atalho-beb').click(); });
  expect(mockNavigate).toHaveBeenCalledWith('/pedir/cardapio', { state: { secao: 'beb' } });
  act(() => root.unmount());
  root = createRoot(container);
  await abrir(CardapioPage, { secaoInicial: 'beb' });
  expect(q('cat-beb').getAttribute('aria-current')).toBe('true');
  expect(Element.prototype.scrollIntoView).toHaveBeenCalledTimes(1);
});

test('Início mostra produtos com preço, abre a folha e avisa das imagens', async () => {
  await abrir(InicioPage);
  expect(q('fileira-lan').textContent).toMatch(/Davi.*R\$ 10,00/);
  await act(async () => { q('mini-davi').click(); });
  expect(onAbrir.mock.calls[0][0].id).toBe('davi');
  expect(q('aviso-imagens').textContent).toMatch(/meramente ilustrativas/);
  expect(q('inicio-pontos').textContent).toMatch(/Em breve/);
  expect(q('inicio-cupom')).toBeNull();
});

test('cardápio fora do ar: explica e deixa tentar de novo', async () => {
  global.fetch.mockImplementation(() => Promise.reject(new Error('sem rede')));
  await abrir();
  expect(q('sem-cardapio').textContent).toMatch(/Confira a sua internet/);
  global.fetch.mockImplementation((url) => (url.includes('/public/cardapio') ? json(CARDAPIO) : json({})));
  await act(async () => { q('tentar-de-novo').click(); });
  expect(q('sem-cardapio')).toBeNull();
  expect(todos('secao-').length).toBe(3);
});
