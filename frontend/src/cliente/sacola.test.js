import { corpoDoPedido, cortesias, parseTroco, problema } from './sacola';

const form = {
  customer_name: 'Ana', customer_phone: '(16) 99999-0000', delivery_type: 'delivery', address: 'Rua A, 10',
  complement: '', delivery_zone_id: 'z1', payment_method: 'debit', change_for: '',
};
const zone = { id: 'z1', fee: 5 };

test('cortesias somam a batata de cada lanche; item sem acompanhamento não entra', () => {
  expect(cortesias([
    { quantity: 2, accompaniment: 'batata 100 g' }, { quantity: 1, accompaniment: 'batata 100 g' }, { quantity: 3 },
  ])).toEqual([{ nome: 'Batata 100 g', quantidade: 3 }]);
  expect(cortesias([])).toEqual([]);
});

test('troco aceita vírgula, ponto e "R$"; texto é inválido', () => {
  expect(parseTroco('50,50')).toBe(50.5);
  expect(parseTroco('R$ 100')).toBe(100);
  expect(parseTroco('')).toBeNull();
  expect(parseTroco('cinquenta')).toBeNaN();
});

test('validação na ordem do formulário', () => {
  expect(problema({ ...form, customer_phone: '' }, { zone, total: 40 })).toMatch(/Informe seu WhatsApp ou telefone/);
  expect(problema({ ...form, customer_phone: '9999' }, { zone, total: 40 })).toMatch(/DDD/);
  expect(problema({ ...form, customer_name: ' ' }, { zone, total: 40 })).toMatch(/nome/);
  expect(problema({ ...form, address: '' }, { zone, total: 40 })).toMatch(/rua/);
  expect(problema(form, { zone: undefined, total: 40 })).toMatch(/bairro/);
  expect(problema({ ...form, payment_method: 'cash', change_for: '20' }, { zone, total: 40 })).toMatch(/maior/);
  expect(problema({ ...form, delivery_type: 'retirada', address: '' }, { zone: undefined, total: 40 })).toBeNull();
  expect(problema(form, { zone, total: 40 })).toBeNull();
});

test('pedido mínimo, troco máximo e bairro não atendido', () => {
  const config = { delivery_min_order: 50, delivery_max_change: 40 };
  expect(problema(form, { zone, total: 45, subtotal: 40, config })).toBe('Faltam R$ 10,00 em produtos para o pedido mínimo da entrega');
  expect(problema({ ...form, delivery_type: 'retirada' }, { total: 40, subtotal: 40, config })).toBeNull();
  expect(problema({ ...form, delivery_zone_id: 'fora' }, { total: 60, config })).toMatch(/Ainda não entregamos nesse bairro/);
  const cash = { ...form, payment_method: 'cash', change_for: '100' };
  expect(problema(cash, { zone, total: 55, subtotal: 50, config })).toMatch(/troco de até R\$ 40,00/);
  expect(problema(cash, { zone, total: 60, subtotal: 55, config })).toBeNull();
});

test('corpo do pedido: retirada não leva endereço; troco só no dinheiro', () => {
  const cart = [{ product_id: 'p1', name: 'Sansão', price: 34, quantity: 1, choices: { g: ['o'] }, notes: '' }];
  const ret = corpoDoPedido({ ...form, delivery_type: 'retirada', change_for: '50' }, cart);
  expect(ret).toMatchObject({ address: null, delivery_zone_id: null, change_for: null });
  expect(ret.items).toEqual([{ product_id: 'p1', name: 'Sansão', price: 34, quantity: 1, choices: { g: ['o'] }, notes: null }]);
  expect(corpoDoPedido({ ...form, complement: 'fundos' }, cart).address).toBe('Rua A, 10 — fundos');
});
