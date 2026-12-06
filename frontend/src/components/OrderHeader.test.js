import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { OrderHeader } from './OrderHeader';
import { gestorNumber, orderIdentity, orderTitle } from '../lib/orderIdentity';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const mesa = { id: 'a1b2c3d4-0000', order_number: 152, table_number: 5, tab_number: 210, customer_name: 'Ana' };
const balcao = { id: 'b', order_number: 153, source: 'online', platform: 'other', delivery_type: 'pickup',
  external_order_number: 'B1', customer_name: 'João' };
const site = { id: 'c', order_number: 154, source: 'online', origin: 'web', order_code: 'EM-0001',
  delivery_type: 'delivery', customer_name: 'Bia' };
const nostfood99 = { id: 'd', order_number: 155, source: 'online', platform: 'nostfood', external_source: 'nostfood',
  external_origin_platform: '99food', external_display_code: '252001',
  external_order_number: '99-5764700000000000001', customer_name: 'Caio' };
const ifoodSemCodigo = { id: 'e', order_number: 156, source: 'online', platform: 'nostfood', external_source: 'nostfood',
  external_origin_platform: 'ifood', external_order_number: '8899', customer_name: 'Duda' };
const antigoSemNumero = { id: 'f00dcafe-1234-5678', table_number: 3 };

const TIPOS = [
  ['mesa/comanda', mesa, 'Nº 152'],
  ['balcão', balcao, 'Nº 153'],
  ['site', site, 'Nº 154'],
  ['NostFood 99', nostfood99, '99 #252001'],
  ['iFood sem código curto', ifoodSemCodigo, 'iFood #8899'],
  ['pedido aberto antes do Nº', antigoSemNumero, '#F00DCA'],
];

let container;
let root;
beforeEach(() => {
  container = document.createElement('div');
  root = createRoot(container);
});
afterEach(() => act(() => root.unmount()));

const render = (order) => act(() => root.render(<OrderHeader order={order} />));
const text = (id) => container.querySelector(`[data-testid="${id}"]`)?.textContent ?? null;

test.each(TIPOS)('%s: o número aparece no topo do card', (_tipo, order, numero) => {
  render(order);
  const header = container.querySelector('[data-testid="order-header"]');
  const primeiro = header.firstElementChild;
  expect(primeiro.dataset.testid).toBe('order-header-number');
  expect(primeiro.textContent).toBe(numero);
  expect(primeiro.textContent.trim()).not.toBe('');
});

test.each([...TIPOS, ['pedido vazio', {}, 'Nº ?'], ['sem pedido', undefined, 'Nº ?']])(
  '%s: o cabeçalho nunca fica sem número', (_tipo, order) => {
    render(order);
    expect(text('order-header-number')).toMatch(/\S/);
  });

test('mesa: Nº grande, "Mesa 5 · COMANDA 210" embaixo e o cliente depois', () => {
  render(mesa);
  expect(text('order-header-place')).toBe('Mesa 5 · COMANDA 210');
  expect(text('order-header-customer')).toBe('Ana');
  const ordem = [...container.querySelectorAll('[data-testid^="order-header-"]')].map((e) => e.dataset.testid);
  expect(ordem).toEqual(['order-header-number', 'order-header-place', 'order-header-customer']);
});

test('site: mostra também o EM-0001 menor', () => {
  render(site);
  expect(text('order-header-place')).toBe('Delivery · EM-0001');
});

test('NostFood 99: código curto grande, número completo menor, Nº do Gestor e cliente', () => {
  render(nostfood99);
  expect(text('order-header-number')).toBe('99 #252001');
  expect(text('order-header-full-number')).toBe('99-5764700000000000001');
  expect(text('order-header-gestor')).toBe('Nº 155');
  expect(text('order-header-customer')).toBe('Caio');
  const ordem = [...container.querySelectorAll('[data-testid^="order-header-"]')].map((e) => e.dataset.testid);
  expect(ordem).toEqual(['order-header-number', 'order-header-full-number', 'order-header-gestor',
    'order-header-customer']);
});

test('iFood sem código curto: número completo grande, sem repetir embaixo', () => {
  render(ifoodSemCodigo);
  expect(text('order-header-number')).toBe('iFood #8899');
  expect(text('order-header-full-number')).toBeNull();
  expect(text('order-header-gestor')).toBe('Nº 156');
});

test('o nome do cliente nunca substitui o número', () => {
  render({ id: 'x', customer_name: 'Cliente Sem Número' });
  expect(text('order-header-number')).toBe('#X');
  expect(text('order-header-customer')).toBe('Cliente Sem Número');
});

test('título de uma linha para avisos e impressão', () => {
  expect(orderTitle(mesa)).toBe('Nº 152 · Mesa 5 · COMANDA 210');
  expect(orderTitle(nostfood99)).toBe('99 #252001 · Nº 155');
  expect(orderTitle(site)).toBe('Nº 154 · Delivery · EM-0001');
  expect(gestorNumber({ order_number: 0, id: 'z' })).toBe('Nº 0');
  expect(orderIdentity(balcao).reference).toBe('B1');
});
