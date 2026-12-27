import { etapasDoPedido, statusLabel, statusTexto } from './pedidoPublico';

test('status do pedido sempre em português', () => {
  expect(statusLabel('pending')).toBe('Recebido');
  expect(statusLabel('preparing')).toBe('Em preparo');
  expect(statusLabel('ready')).toBe('Pronto');
  expect(statusLabel('out_for_delivery')).toBe('Saiu para entrega');
  expect(statusLabel('delivered')).toBe('Entregue');
  expect(statusLabel('cancelled')).toBe('Cancelado');
  expect(statusLabel('qualquer')).toBe('Recebido');
});

test('etapas e frase mudam entre entrega e retirada', () => {
  const nomes = (tipo) => etapasDoPedido({ delivery_type: tipo }).map(e => e.nome);
  expect(nomes('delivery')).toEqual(['Recebido', 'Em preparo', 'Pronto', 'Saiu para entrega', 'Entregue']);
  expect(nomes('retirada')).toEqual(['Recebido', 'Em preparo', 'Pronto para retirar', 'Entregue']);
  expect(statusTexto({ status: 'ready', delivery_type: 'retirada' })).toMatch(/buscar no balcão/);
  expect(statusTexto({ status: 'ready', delivery_type: 'delivery' })).toMatch(/vai sair/);
});
