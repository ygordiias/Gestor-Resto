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

// Compra do insumo — espelho de cmv.unit_cost_from_purchase (backend/cmv.py).
export const PURCHASE_UNITS = {
  kg: { label: 'kg (preço do quilo)', content: [1, 'kg'] },
  L: { label: 'L (preço do litro)', content: [1, 'L'] },
  un: { label: 'unidade (preço de 1)', content: [1, 'un'] },
  pacote: { label: 'pacote / caixa', content: null },
};

// Aceita "2,024" e "2.024"; vazio -> null.
export function parseDecimal(value) {
  if (value === null || value === undefined) return null;
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  let text = String(value).trim().replace(/\s/g, '');
  if (!text) return null;
  if (text.includes(',')) text = text.replace(/\./g, '').replace(',', '.');
  const n = Number(text);
  return Number.isFinite(n) ? n : null;
}

// Custo por unidade do ESTOQUE (4 casas); { error } se faltar dado ou a unidade não bater.
export function unitCostFromPurchase(stockUnit, purchaseUnit, price, packSize, packUnit) {
  const p = parseDecimal(price);
  if (!PURCHASE_UNITS[purchaseUnit]) return { error: 'escolha a unidade de compra' };
  if (p === null || p < 0) return { error: 'informe o preço de compra' };
  let content = PURCHASE_UNITS[purchaseUnit].content;
  if (!content) {
    const size = parseDecimal(packSize);
    if (size === null || size <= 0) return { error: 'informe quanto vem no pacote' };
    if (!RECIPE_UNITS[packUnit]) return { error: 'informe a unidade do conteúdo do pacote' };
    content = [size, packUnit];
  }
  const qty = toStockQty(content[0], content[1], stockUnit);
  if (qty === null || qty <= 0) {
    const s = STOCK_UNITS[stockUnit]?.short || stockUnit;
    return { error: `compra em ${content[1]} não combina com o estoque em ${s}` };
  }
  return { value: Math.round((p / qty) * 10000) / 10000 };
}
