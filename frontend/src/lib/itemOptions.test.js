import { itemOptionLines } from './itemOptions';

test('agrupa as escolhas por grupo, na ordem do pedido', () => {
  const item = { options: [
    { group_name: 'Como você quer?', name: '+ batata + refri' },
    { group_name: 'Refrigerante', name: 'Coca-Cola lata' },
    { group_name: 'Adicionais', name: 'Bacon' },
    { group_name: 'Adicionais', name: 'Cheddar' },
  ] };
  expect(itemOptionLines(item)).toEqual([
    'Como você quer?: + batata + refri', 'Refrigerante: Coca-Cola lata', 'Adicionais: Bacon, Cheddar']);
});

test('item sem escolhas (pedido antigo) não mostra nada', () => {
  expect(itemOptionLines({})).toEqual([]);
  expect(itemOptionLines(null)).toEqual([]);
});

test('adicional repetido aparece com a quantidade', () => {
  const bacon = { group_name: 'Adicionais', name: 'Bacon' };
  expect(itemOptionLines({ options: [bacon, bacon, { group_name: 'Adicionais', name: 'Ovo' }] })).toEqual(['Adicionais: 2x Bacon, Ovo']);
});
