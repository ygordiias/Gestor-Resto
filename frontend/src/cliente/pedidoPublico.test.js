import { statusLabel } from './pedidoPublico';

test('status do pedido sempre em português', () => {
  expect(statusLabel('pending')).toBe('Recebido');
  expect(statusLabel('preparing')).toBe('Preparando');
  expect(statusLabel('ready')).toBe('Pronto');
  expect(statusLabel('delivered')).toBe('Entregue');
  expect(statusLabel('cancelled')).toBe('Cancelado');
  expect(statusLabel('qualquer')).toBe('Recebido');
});
