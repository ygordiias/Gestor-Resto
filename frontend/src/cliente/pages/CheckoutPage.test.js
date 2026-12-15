import React, { act, useState } from 'react';
import { createRoot } from 'react-dom/client';
import CheckoutPage from './CheckoutPage';

// O Jest do projeto não resolve o react-router-dom v7: a navegação é simulada.
const mockNavigate = jest.fn();
jest.mock('react-router-dom', () => ({ useNavigate: () => mockNavigate }), { virtual: true });

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ITEM = { product_id: 'p1', name: 'Hambúrguer da casa', price: 32, quantity: 1 };

// Guarda a sacola como o ClienteApp: clearCart() esvazia o estado.
function Sacola({ inicial }) {
  const [cart, setCart] = useState(inicial);
  const total = cart.reduce((s, i) => s + i.price * i.quantity, 0);
  return <CheckoutPage cart={cart} cartTotal={total} clearCart={() => setCart([])} />;
}

function type(el, value) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  setter.call(el, value);
  el.dispatchEvent(new Event('input', { bubbles: true }));
}

let container;
let root;

beforeEach(() => {
  mockNavigate.mockClear();
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  global.fetch = jest.fn((url) => Promise.resolve(url.endsWith('/api/public/config')
    ? { ok: true, json: () => Promise.resolve({ whatsapp: '' }) }
    : { ok: true, json: () => Promise.resolve({ tracking_token: 'tok-123' }) }));
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  delete global.fetch;
});

test('depois de confirmar, vai para a confirmação e não volta ao cardápio', async () => {
  await act(async () => { root.render(<Sacola inicial={[ITEM]} />); });
  const q = (id) => container.querySelector(`[data-testid="${id}"]`);

  await act(async () => {
    type(q('input-name'), 'Maria');
    type(q('input-phone'), '16999990000');
  });
  await act(async () => { q('submit-order').click(); });

  expect(mockNavigate).toHaveBeenCalledWith('/cliente/confirmacao/tok-123');
  expect(mockNavigate).not.toHaveBeenCalledWith('/cliente');
});

test('sacola vazia sem pedido enviado continua voltando ao cardápio', async () => {
  await act(async () => { root.render(<Sacola inicial={[]} />); });
  expect(mockNavigate).toHaveBeenCalledWith('/cliente');
});
