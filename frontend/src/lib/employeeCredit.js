// Consumo de funcionários: formatação, erros da API, CSV e impressão do extrato.
// As regras (limite, prazo, exceção, quitação) ficam no backend (employee_credit.py).

export const METHOD_LABELS = {
  cash: 'Dinheiro',
  pix: 'Pix',
  card: 'Cartão',
  payroll: 'Desconto em folha',
  external_manual_settlement: 'Acerto manual',
};

// Formatadores criados uma vez: criar um por célula deixa as tabelas longas lentas.
const MONEY = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
const TIME = new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' });
const DAY = new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/Sao_Paulo' });

export const money = value => MONEY.format(Number(value || 0));

// "2026-12-05" → "05/12/2026"
export const brDate = day => (day && /^\d{4}-\d{2}-\d{2}$/.test(day) ? day.split('-').reverse().join('/') : '');

export const brTime = iso => {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return TIME.format(d);
};

// Dia do calendário em São Paulo, "2026-12-05" (não é o dia de operação).
export const realDay = iso => {
  const d = new Date(iso || '');
  return Number.isNaN(d.getTime()) ? '' : DAY.format(d);
};

// Erro do axios → { status, message, code, canException, detail }.
export function apiError(error) {
  const status = error?.response?.status;
  const detail = error?.response?.data?.detail;
  let message;
  if (typeof detail === 'string') message = detail;
  else if (detail && typeof detail.message === 'string') message = detail.message;
  else if (Array.isArray(detail)) message = 'Dados inválidos: confira os campos';
  else if (!error?.response) message = 'Sem conexão com o servidor';
  else message = 'Falha na operação';
  const obj = detail && typeof detail === 'object' && !Array.isArray(detail) ? detail : {};
  return { status, message, code: obj.code || null, canException: obj.can_exception === true, detail: obj };
}

export function describeTx(tx) {
  if (tx.type === 'purchase') {
    const items = (tx.items || []).map(i => `${i.quantity}× ${i.product_name}`).join(', ');
    return `Consumo${items ? ` (${items})` : ''}`;
  }
  if (tx.type === 'settlement') return `Quitação: ${METHOD_LABELS[tx.method] || 'Acerto'}`;
  if (tx.type === 'void') return 'Estorno de consumo';
  return tx.type || '';
}

export function txNote(tx) {
  const parts = [];
  if (tx.exception) {
    parts.push(`Exceção liberada por ${tx.exception.authorized_by || 'admin'}: ${tx.exception.reason}`);
  }
  if (tx.note) parts.push(tx.note);
  return parts.join(' · ');
}

const csvCell = value => {
  const text = String(value ?? '');
  return /[";\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
};
// Excel em português: ";" separa colunas e "," é a vírgula decimal.
const csvNumber = value => Number(value || 0).toFixed(2).replace('.', ',');
const csvLines = rows => '﻿' + rows.map(r => r.map(csvCell).join(';')).join('\r\n') + '\r\n';

export function statementCsv(statement) {
  const rows = [
    ['Funcionário', statement.employee?.name || ''],
    ['Período', `${brDate(statement.start)} a ${brDate(statement.end)}`],
    ['Saldo anterior', csvNumber(statement.opening_balance)],
    [],
    ['Data', 'Hora', 'Lançamento', 'Observação', 'Por', 'Valor', 'Saldo'],
    ...(statement.transactions || []).map(tx => [
      brDate(tx.business_date), brTime(tx.at), describeTx(tx), txNote(tx), tx.created_by || '',
      csvNumber(tx.delta), csvNumber(tx.balance),
    ]),
    [],
    ['Saldo final', csvNumber(statement.closing_balance)],
  ];
  return csvLines(rows);
}

export function overviewCsv(overview) {
  const rows = [
    ['Período', `${brDate(overview.start)} a ${brDate(overview.end)}`],
    [],
    ['Funcionário', 'Limite do mês', 'Usado no mês', 'Disponível', 'Em aberto (total)',
      'Consumido no período', 'Quitado no período', 'Situação'],
    ...(overview.employees || []).map(e => [
      e.name, csvNumber(e.limit), csvNumber(e.used), csvNumber(e.available), csvNumber(e.outstanding_total),
      csvNumber(e.period?.net_consumed), csvNumber(e.period?.settled_total), situation(e),
    ]),
  ];
  return csvLines(rows);
}

export function situation(emp) {
  if (emp.blocked) return emp.block_reason || 'Bloqueado';
  if (emp.grace) return emp.grace.message;
  return 'Liberado';
}

const esc = value => String(value ?? '')
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

export function statementPrintHtml(statement, restaurant = 'Gestor Restô') {
  const rows = (statement.transactions || []).map(tx => `
    <tr>
      <td>${esc(brDate(tx.business_date))} ${esc(brTime(tx.at))}</td>
      <td>${esc(describeTx(tx))}${txNote(tx) ? `<br><small>${esc(txNote(tx))}</small>` : ''}</td>
      <td class="r">${esc(money(tx.delta))}</td>
      <td class="r">${esc(money(tx.balance))}</td>
    </tr>`).join('') || '<tr><td colspan="4">Nenhum lançamento no período</td></tr>';
  return `<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Extrato de consumo - ${esc(statement.employee?.name)}</title>
<style>
  body { font-family: Arial, sans-serif; font-size: 12px; margin: 16px; color: #000; }
  h1 { font-size: 16px; margin: 0 0 4px; } p { margin: 2px 0; }
  table { width: 100%; border-collapse: collapse; margin-top: 8px; }
  th, td { border-bottom: 1px solid #999; padding: 4px; text-align: left; vertical-align: top; }
  .r { text-align: right; white-space: nowrap; } small { color: #333; }
  .tot { font-weight: bold; margin-top: 8px; }
</style></head><body>
  <h1>${esc(restaurant)} · Extrato de consumo</h1>
  <p><strong>Funcionário:</strong> ${esc(statement.employee?.name)}</p>
  <p><strong>Período:</strong> ${esc(brDate(statement.start))} a ${esc(brDate(statement.end))}</p>
  <p><strong>Saldo anterior:</strong> ${esc(money(statement.opening_balance))}</p>
  <table><thead><tr><th>Data</th><th>Lançamento</th><th class="r">Valor</th><th class="r">Saldo</th></tr></thead>
  <tbody>${rows}</tbody></table>
  <p class="tot">Saldo final do período: ${esc(money(statement.closing_balance))}</p>
  <p>Consumo de funcionário não é venda. Documento interno, não fiscal.</p>
</body></html>`;
}

export function downloadText(filename, text, type = 'text/csv;charset=utf-8') {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function printHtml(html) {
  const w = window.open('', '_blank', 'width=820,height=900');
  if (!w) return false;
  w.document.open();
  w.document.write(html);
  w.document.close();
  w.focus();
  setTimeout(() => w.print(), 250);
  return true;
}

export const newRequestId = () => (typeof window !== 'undefined' && window.crypto?.randomUUID?.()) ||
  `emp-${Date.now()}-${Math.random().toString(36).slice(2)}`;
