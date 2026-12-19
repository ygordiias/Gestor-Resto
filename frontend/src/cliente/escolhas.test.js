import { visibleGroups, toggleOption, missingGroup, unitPrice, lineKey, selectedOptions, money } from './escolhas';

const GROUPS = [
  { id: 'g-como', name: 'Como você quer?', required: true, max: 1, show_if: null, options: [
    { id: 'o-so', name: 'Só o lanche', price: 0 },
    { id: 'o-bat', name: '+ batata', price: 8 },
    { id: 'o-combo', name: '+ batata + refri', price: 14 },
  ] },
  { id: 'g-refri', name: 'Refrigerante', required: true, max: 1, show_if: 'o-combo', options: [
    { id: 'o-coca', name: 'Coca-Cola lata', price: 0 },
  ] },
  { id: 'g-add', name: 'Adicionais', required: false, max: 2, show_if: null, options: [
    { id: 'o-bacon', name: 'Bacon', price: 4 },
    { id: 'o-cheddar', name: 'Cheddar', price: 3 },
    { id: 'o-ovo', name: 'Ovo', price: 2.5 },
  ] },
];
const AMOS = { id: 'p-amos', price: 30, option_groups: GROUPS };
const ids = (gs) => gs.map((g) => g.id);

test('o grupo do refri só aparece com "+ batata + refri"', () => {
  expect(ids(visibleGroups(GROUPS, {}))).toEqual(['g-como', 'g-add']);
  expect(ids(visibleGroups(GROUPS, { 'g-como': ['o-combo'] }))).toEqual(['g-como', 'g-refri', 'g-add']);
});

test('trocar o combo por "só o lanche" apaga o refri escolhido', () => {
  let sel = toggleOption(GROUPS, {}, GROUPS[0], 'o-combo');
  sel = toggleOption(GROUPS, sel, GROUPS[1], 'o-coca');
  expect(sel).toEqual({ 'g-como': ['o-combo'], 'g-refri': ['o-coca'] });
  sel = toggleOption(GROUPS, sel, GROUPS[0], 'o-so');
  expect(sel).toEqual({ 'g-como': ['o-so'] });
});

test('obrigatório de 1 escolha não desmarca; adicionais respeitam o máximo', () => {
  let sel = toggleOption(GROUPS, {}, GROUPS[0], 'o-so');
  expect(toggleOption(GROUPS, sel, GROUPS[0], 'o-so')).toEqual(sel);
  sel = toggleOption(GROUPS, sel, GROUPS[2], 'o-bacon');
  sel = toggleOption(GROUPS, sel, GROUPS[2], 'o-cheddar');
  expect(toggleOption(GROUPS, sel, GROUPS[2], 'o-ovo')['g-add']).toEqual(['o-bacon', 'o-cheddar']);
  expect(toggleOption(GROUPS, sel, GROUPS[2], 'o-bacon')['g-add']).toEqual(['o-cheddar']);
});

test('avisa o primeiro grupo obrigatório que falta', () => {
  expect(missingGroup(GROUPS, {}).name).toBe('Como você quer?');
  expect(missingGroup(GROUPS, { 'g-como': ['o-combo'] }).name).toBe('Refrigerante');
  expect(missingGroup(GROUPS, { 'g-como': ['o-so'] })).toBeNull();
});

test('preço do lanche com os acréscimos', () => {
  const sel = { 'g-como': ['o-combo'], 'g-refri': ['o-coca'], 'g-add': ['o-ovo'] };
  expect(unitPrice(AMOS, sel)).toBe(46.5);
  expect(selectedOptions(GROUPS, sel).map((o) => o.name)).toEqual(['+ batata + refri', 'Coca-Cola lata', 'Ovo']);
});

test('mesma escolha e observação viram a mesma linha da sacola', () => {
  const a = lineKey('p', { b: ['2', '1'], a: ['x'] }, ' sem cebola ');
  expect(a).toBe(lineKey('p', { a: ['x'], b: ['1', '2'] }, 'sem cebola'));
  expect(a).not.toBe(lineKey('p', { a: ['x'], b: ['1', '2'] }, ''));
});

test('preço do site sempre com vírgula', () => {
  expect(money(12)).toBe('R$ 12,00');
  expect(money(7.5)).toBe('R$ 7,50');
  expect(money('50.5')).toBe('R$ 50,50');
  expect(money(null)).toBe('R$ 0,00');
});
