import { corpoDoPedido, cortesias, parseTroco, problema } from './sacola';

const form = {
  customer_name: 'Ana', customer_phone: '(16) 99999-0000', delivery_type: 'delivery', address: 'Rua A, 10',
  complement: '', delivery_zone_id: 'z1', payment_method: 'pix', change_for: '',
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

test('corpo do pedido: retirada não leva endereço; troco só no dinheiro', () => {
  const cart = [{ product_id: 'p1', name: 'Sansão', price: 34, quantity: 1, choices: { g: ['o'] }, notes: '' }];
  const ret = corpoDoPedido({ ...form, delivery_type: 'retirada', change_for: '50' }, cart);
  expect(ret).toMatchObject({ address: null, delivery_zone_id: null, change_for: null });
  expect(ret.items).toEqual([{ product_id: 'p1', name: 'Sansão', price: 34, quantity: 1, choices: { g: ['o'] }, notes: null }]);
  expect(corpoDoPedido({ ...form, complement: 'fundos' }, cart).address).toBe('Rua A, 10 — fundos');
});
