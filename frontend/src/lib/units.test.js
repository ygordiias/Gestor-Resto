import { compatibleUnits, naturalUnit, toStockQty, formatUnitCost } from './units';

// Mesmas regras de backend/cmv.py (tests/test_cmv_custo_exclusao.py).
test('converte a quantidade da receita para a unidade do insumo', () => {
  expect(toStockQty(150, 'g', 'kg')).toBeCloseTo(0.15);
  expect(toStockQty(1, 'kg', 'gram')).toBe(1000);
  expect(toStockQty(300, 'ml', 'liter')).toBeCloseTo(0.3);
  expect(toStockQty(2, 'un', 'unit')).toBe(2);
});

test('sem unidade usa a quantidade como está (receitas antigas)', () => {
  expect(toStockQty(150, '', 'kg')).toBe(150);
  expect(toStockQty(0.2, undefined, 'kg')).toBe(0.2);
});

test('unidade incompatível devolve null', () => {
  expect(toStockQty(1, 'g', 'liter')).toBeNull();
  expect(toStockQty(1, 'un', 'kg')).toBeNull();
});

test('unidades oferecidas por insumo', () => {
  expect(compatibleUnits('kg')).toEqual(['g', 'kg']);
  expect(compatibleUnits('liter')).toEqual(['ml', 'L']);
  expect(naturalUnit('gram')).toBe('g');
});

test('custo unitário mostra 4 casas só quando precisa', () => {
  expect(formatUnitCost(0.042)).toBe('R$ 0,0420');
  expect(formatUnitCost(42)).toBe('R$ 42,00');
});

// Compra do insumo: mesmas regras de cmv.unit_cost_from_purchase (tests/test_cmv_custo_por_peso.py).
test('custo por unidade do estoque a partir da compra', () => {
  const { unitCostFromPurchase: f } = require('./units');
  expect(f('gram', 'kg', 30).value).toBeCloseTo(0.03);
  expect(f('kg', 'kg', 70).value).toBe(70);
  expect(f('ml', 'L', 12).value).toBeCloseTo(0.012);
  expect(f('unit', 'un', '4,20').value).toBeCloseTo(4.2);
  expect(f('unit', 'pacote', 30, 12, 'un').value).toBe(2.5);
  expect(f('gram', 'pacote', 20, 500, 'g').value).toBeCloseTo(0.04);
  expect(f('gram', 'pacote', '60,72', '2,024', 'kg').value).toBeCloseTo(0.03);
});

test('compra que não combina com o estoque dá erro', () => {
  const { unitCostFromPurchase: f } = require('./units');
  expect(f('liter', 'kg', 30).error).toMatch(/não combina/);
  expect(f('gram', 'pacote', 20, 500, 'ml').error).toMatch(/não combina/);
  expect(f('gram', 'pacote', 20, '', 'g').error).toMatch(/pacote/);
  expect(f('gram', 'kg', '').error).toMatch(/preço/);
});

test('parseDecimal aceita vírgula', () => {
  const { parseDecimal } = require('./units');
  expect(parseDecimal('2,024')).toBe(2.024);
  expect(parseDecimal('1.234,5')).toBe(1234.5);
  expect(parseDecimal('')).toBeNull();
});
