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
