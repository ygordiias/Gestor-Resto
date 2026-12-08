// Unidades da receita técnica — espelho de backend/cmv.py (mesmas regras de conversão).
// Ingrediente sem unidade (receitas antigas) usa a unidade do insumo, como sempre foi.

export const RECIPE_UNITS = {
  g: { dim: 'massa', factor: 1, label: 'g' },
  kg: { dim: 'massa', factor: 1000, label: 'kg' },
  ml: { dim: 'volume', factor: 1, label: 'ml' },
  L: { dim: 'volume', factor: 1000, label: 'L' },
  un: { dim: 'contagem', factor: 1, label: 'un' },
};

export const STOCK_UNITS = {
  gram: { dim: 'massa', factor: 1, short: 'g', label: 'Grama' },
  kg: { dim: 'massa', factor: 1000, short: 'kg', label: 'Quilograma' },
  liter: { dim: 'volume', factor: 1000, short: 'L', label: 'Litro' },
  ml: { dim: 'volume', factor: 1, short: 'ml', label: 'Mililitro' },
  unit: { dim: 'contagem', factor: 1, short: 'un', label: 'Unidade' },
};

export function compatibleUnits(stockUnit) {
  const dim = STOCK_UNITS[stockUnit]?.dim;
  return Object.keys(RECIPE_UNITS).filter(u => RECIPE_UNITS[u].dim === dim);
}

// Unidade de receita equivalente à do insumo (padrão para ingrediente novo).
export function naturalUnit(stockUnit) {
  return STOCK_UNITS[stockUnit]?.short || null;
}

// Quantidade na unidade do insumo; null se a unidade for incompatível.
export function toStockQty(qty, recipeUnit, stockUnit) {
  const q = parseFloat(qty) || 0;
  if (!recipeUnit) return q;
  const r = RECIPE_UNITS[recipeUnit];
  const s = STOCK_UNITS[stockUnit];
  if (!r || !s || r.dim !== s.dim) return null;
  return (q * r.factor) / s.factor;
}

// Custo unitário com até 4 casas (R$ 0,0420 por grama).
export function formatUnitCost(value) {
  const n = Number(value || 0);
  const decimals = Math.abs(n * 100 - Math.round(n * 100)) > 1e-9 ? 4 : 2;
  return `R$ ${n.toLocaleString('pt-BR', { minimumFractionDigits: decimals, maximumFractionDigits: 4 })}`;
}
