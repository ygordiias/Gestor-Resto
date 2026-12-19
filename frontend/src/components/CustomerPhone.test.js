import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import CustomerPhone from './CustomerPhone';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let container;
let root;
beforeEach(() => { container = document.createElement('div'); root = createRoot(container); });
afterEach(() => act(() => root.unmount()));
const render = (order) => act(() => root.render(<CustomerPhone order={order} />));
const q = (id) => container.querySelector(`[data-testid="${id}"]`);

test('mostra o telefone formatado e abre o WhatsApp do cliente', () => {
  render({ customer_phone: '16999998888', customer_name: 'Ana', order_code: 'EM-0001' });
  expect(q('customer-phone').textContent).toContain('(16) 99999-8888');
  expect(q('customer-whatsapp').href).toMatch(/^https:\/\/wa\.me\/5516999998888/);
});

test('pedido antigo sem telefone não mostra nada; 0800 aparece sem botão', () => {
  render({ order_code: 'EM-0001' });
  expect(container.textContent).toBe('');
  render({ customer_phone: '0800 123 4567' });
  expect(q('customer-phone').textContent).toContain('0800 123 4567');
  expect(q('customer-whatsapp')).toBeNull();
});
