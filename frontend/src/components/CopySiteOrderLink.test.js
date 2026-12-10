import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import CopySiteOrderLink from './CopySiteOrderLink';

jest.mock('sonner', () => ({ toast: { success: jest.fn() } }));
// O Jest do projeto não resolve o atalho @/ usado pelos componentes de ui.
jest.mock('./ui/button', () => ({ Button: ({ variant, size, ...props }) => <button {...props} /> }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const TOKEN = 'Abc_def-123456789012345';
let container;
let root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  jest.restoreAllMocks();
});

const render = (order) => act(() => root.render(<CopySiteOrderLink order={order} />));
const botao = () => container.querySelector('[data-testid="copy-site-order-link"]');

test('pedido do site: copia o link com o código secreto', async () => {
  const writeText = jest.fn().mockResolvedValue();
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
  render({ origin: 'web', order_code: 'EM-0007', tracking_token: TOKEN });
  expect(botao().textContent).toContain('Copiar link do pedido');
  await act(async () => { botao().click(); });
  expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/cliente/acompanhar/${TOKEN}`);
});

test('sem área de transferência: mostra o link para copiar à mão', async () => {
  Object.defineProperty(navigator, 'clipboard', {
    value: { writeText: jest.fn().mockRejectedValue(new Error('negado')) }, configurable: true });
  const prompt = jest.spyOn(window, 'prompt').mockImplementation(() => null);
  render({ origin: 'web', order_code: 'EM-0007', tracking_token: TOKEN });
  await act(async () => { botao().click(); });
  expect(prompt).toHaveBeenCalledWith('Copie o link do pedido:', expect.stringContaining(TOKEN));
});

test('não aparece em mesa, NostFood ou pedido do site antigo sem código secreto', () => {
  for (const order of [
    { id: 'm', table_number: 5 },
    { origin: 'nostfood', external_source: 'nostfood', source: 'online' },
    { origin: 'web', order_code: 'EM-0001' },
  ]) {
    render(order);
    expect(botao()).toBeNull();
  }
});
