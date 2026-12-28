import { descontoDoCombo, lineKey, nomeDoCombo, precoComCombo } from './escolhas';
import { corpoDoPedido } from './sacola';
import { descontoDoCupom } from './fidelidade';
import { nomeDoItem } from '../lib/itemOptions';

const COCA = { id: 'coca', name: 'Coca-Cola lata', menu_price: 7.5, price: 7.5, on_promo: false };
const linha = (combo) => ({ product_id: 'p', name: 'Amós', price: 27.9, quantity: 2, choices: {}, notes: '', combo });

test('nome, preço e linha própria do combo', () => {
  expect(nomeDoCombo('Amós ', COCA)).toBe('Combo Amós: + Coca-Cola lata');
  expect(precoComCombo(27.9, COCA)).toBe(35.4);
  expect(precoComCombo(27.9, null)).toBe(27.9);
  expect(descontoDoCombo({ ...COCA, price: 6 })).toBe(1.5);
  expect(lineKey('p', {}, '', COCA)).not.toBe(lineKey('p', {}, ''));
});

test('pedido leva só o id da bebida, e nada sem combo', () => {
  const form = { customer_name: 'Ana', customer_phone: '1', delivery_type: 'retirada', payment_method: 'pix' };
  const itens = corpoDoPedido(form, [linha(COCA), linha(null)]).items;
  expect(itens[0].combo_drink_id).toBe('coca');
  expect(itens[1]).not.toHaveProperty('combo_drink_id');
});

test('cupom: conta por item, e bebida com desconto do combo ou promoção não acumula', () => {
  expect(descontoDoCupom([linha(null)], 10)).toBe(5.58);
  expect(descontoDoCupom([linha(COCA)], 10)).toBe(7.08);
  expect(descontoDoCupom([linha({ ...COCA, price: 6 })], 10)).toBe(5.58);
  expect(descontoDoCupom([linha({ ...COCA, on_promo: true })], 10)).toBe(5.58);
});

test('cozinha, bar e comanda mostram o vínculo com o lanche', () => {
  expect(nomeDoItem({ product_name: 'Coca-Cola lata ', combo: { name: 'Amós' } })).toBe('Combo Amós: + Coca-Cola lata');
  expect(nomeDoItem({ product_name: 'Amós' })).toBe('Amós');
});
