import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import KitchenPage from './KitchenPage';
import { ordersAPI } from '../lib/api';
import { useKdsAlerts, useKdsSound } from '../lib/kdsSound';

// O Jest do projeto não resolve o atalho @/ usado pelos componentes de ui.
jest.mock('../components/Layout', () => ({ children }) => <div>{children}</div>);
jest.mock('../components/ui/card', () => {
  const Div = ({ children, ...props }) => <div {...props}>{children}</div>;
  return { Card: Div, CardContent: Div };
});
jest.mock('../components/ui/button', () => ({ Button: ({ variant, size, ...props }) => <button {...props} /> }));
jest.mock('../components/ui/badge', () => ({ Badge: ({ children }) => <span>{children}</span> }));
jest.mock('../components/OrderHeader', () => ({ OrderHeader: ({ order }) => <b>Mesa {order.table_number}</b> }));
jest.mock('../components/OnlineOrderBadge', () => ({
  OnlineOrderBadge: () => null, isOnlineOrder: (order) => order?.source === 'online' }));
jest.mock('../components/ConnectionIndicator', () => ({ ConnectionIndicator: () => null }));
jest.mock('../components/ItemOptions', () => () => null);
jest.mock('../components/KdsNotices', () => ({
  CancelledOrdersPanel: () => null, ObservationBanners: () => null, SoundButton: () => null, TestOrderBand: () => null,
  UnlinkedItemBadge: () => null, pendingCancelKeys: () => [], pendingObservations: () => [],
  useCancelledOrders: () => ({ cancelled: [], refreshCancelled: () => {} }),
}));
jest.mock('../lib/socket', () => ({ __esModule: true,
  default: { connect() {}, joinRoom() {}, leaveRoom() {}, on() {}, off() {}, emit() {} } }));
jest.mock('../lib/kdsSound', () => ({ useKdsSound: jest.fn(), useKdsAlerts: jest.fn() }));
jest.mock('../lib/kdsLive', () => ({ useKdsLive: () => 'online' }));
jest.mock('../lib/api', () => ({ ordersAPI: { getOpen: jest.fn(), updateItemStatus: jest.fn() } }));
jest.mock('sonner', () => ({ toast: { info: jest.fn(), success: jest.fn(), error: jest.fn() } }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const haMin = (n) => new Date(Date.now() - n * 60000).toISOString();
const item = (id, minutos) => ({ id, product_name: id, quantity: 1, type: 'food', status: 'pending', sent_to_kitchen_at: haMin(minutos) });
const MESA = { id: 'o1', table_number: 5, created_at: haMin(41), items: [item('Sansão', 41), item('Davi', 1)] };

let container; let root;
const card = (n) => container.querySelector(`[data-testid="kitchen-order-o1-${n}"]`);

beforeEach(async () => {
  Element.prototype.scrollIntoView = jest.fn();
  useKdsSound.mockReturnValue({});
  ordersAPI.getOpen.mockResolvedValue({ data: [MESA] });
  ordersAPI.updateItemStatus.mockResolvedValue({});
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(<KitchenPage />); });
});
afterEach(() => { act(() => root.unmount()); container.remove(); });

test('a mesma mesa tem dois cartões com tempos próprios; só o antigo está atrasado', () => {
  expect(card(1).textContent).toMatch(/Mesa 5.*envio 1 de 2.*ATRASADO!.*41:0\d.*Sansão/);
  expect(card(2).textContent).toMatch(/Mesa 5.*envio 2 de 2.*01:0\d.*Davi/);
  expect(card(2).textContent).not.toContain('ATRASADO');
  const { lateOrderIds } = useKdsAlerts.mock.calls.at(-1)[0];
  expect(lateOrderIds).toEqual(['o1|Sansão']); // som só do lote atrasado
});

test('avançar o lote novo não mexe no antigo', async () => {
  await act(async () => { container.querySelector('[data-testid="kitchen-status-o1-2"]').click(); });
  expect(ordersAPI.updateItemStatus.mock.calls).toEqual([['o1', 'Davi', 'preparing']]);
});

test('Enter avança só o cartão selecionado', async () => {
  await act(async () => { window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' })); });
  expect(ordersAPI.updateItemStatus.mock.calls).toEqual([['o1', 'Sansão', 'preparing']]);
});
