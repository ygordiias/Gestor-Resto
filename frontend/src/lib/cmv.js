// Rótulos do CMV — espelho de backend/cmv.py.
export const COST_SOURCE_LABEL = {
  receita: 'receita',
  estoque: 'estoque',
  manual: 'manual',
};

export const CHANNELS = [
  { key: 'salao', label: 'Salão' },
  { key: 'site_whatsapp', label: 'Web/WhatsApp' },
  { key: '99food', label: '99' },
  { key: 'ifood', label: 'iFood' },
];

// Falta de saldo nunca bloqueia o pedido: o servidor só devolve avisos (stock_warnings).
export function stockWarningsText(response) {
  const warnings = response?.data?.stock_warnings || [];
  return warnings.length ? `Atenção ao estoque: ${warnings.join('; ')}` : null;
}

// Tipo do custo (backend/cmv.py cost_kind): "calculado" (receita ou estoque) ou "manual".
export function costKindText(row) {
  if (!row?.cost_kind) return '';
  if (row.cost_kind === 'manual') return 'manual';
  return `calculado (${COST_SOURCE_LABEL[row.cost_source] || row.cost_source})`;
}

// Alerta de custo provavelmente errado (backend/cmv.py cost_alert): casos A, B, C e geral.
export const COST_ALERT_CASE = {
  A: 'Caso A',
  B: 'Caso B',
  C: 'Caso C',
  geral: 'Atenção',
};

// Unidade sugerida para a porção de um insumo do estoque (g para peso, ml para volume).
export function portionUnit(stockUnit) {
  if (stockUnit === 'kg' || stockUnit === 'gram') return 'g';
  if (stockUnit === 'liter' || stockUnit === 'ml') return 'ml';
  return 'un';
}
