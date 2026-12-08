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
