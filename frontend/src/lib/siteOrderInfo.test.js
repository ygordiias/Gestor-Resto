import { siteOrderLines } from './siteOrderInfo';

const PEDIDO = {
  origin: 'web', delivery_type: 'delivery', customer_name: 'Ana', customer_phone: '16999990000', address: 'Rua A, 10',
  delivery_zone: { name: 'Centro' }, delivery_fee: 5, payment_method: 'cash', change_for: 100, total: 73,
};

test('entrega em dinheiro: endereço, bairro e troco a levar', () => {
  expect(siteOrderLines(PEDIDO)).toEqual(['ENTREGA', 'Cliente: Ana', 'Telefone: (16) 99999-0000', 'Endereço: Rua A, 10',
    'Bairro: Centro', 'Pagamento: Dinheiro', 'TROCO PARA R$ 100,00 (levar R$ 27,00)']);
});

test('retirada, sem troco e pedido que não é do site', () => {
  expect(siteOrderLines({ origin: 'web', delivery_type: 'retirada', payment_method: 'pix', total: 30, change_for: null }))
    .toEqual(['RETIRADA NO BALCÃO', 'Pagamento: Pix']);
  expect(siteOrderLines({ ...PEDIDO, origin: undefined })).toEqual([]);
  expect(siteOrderLines(null)).toEqual([]);
});

test('com o aviso do servidor, a comanda leva o texto pronto no lugar do pagamento e do troco', () => {
  const texto = 'COBRAR R$ 73,00 — dinheiro, levar troco para R$ 100,00 (troco R$ 27,00)';
  const linhas = siteOrderLines({ ...PEDIDO, charge: { text: texto } });
  expect(linhas[linhas.length - 1]).toBe(texto);
  expect(linhas.some(l => l.startsWith('Pagamento:') || l.startsWith('TROCO'))).toBe(false);
});

test('bebidas que o caixa pega aparecem na comanda antes da cobrança', () => {
  const pick_drinks = 'PEGAR BEBIDAS: 1x Coca-Cola 350ml';
  const linhas = siteOrderLines({ ...PEDIDO, pick_drinks, charge: { text: 'COBRAR' } });
  expect(linhas.slice(-2)).toEqual([pick_drinks, 'COBRAR']);
});
