import { apiError, statementCsv, statementPrintHtml, situation, overviewCsv, describeTx } from './employeeCredit';

const statement = {
  employee: { id: 'emp-1', name: 'Joana; "Jô"' },
  start: '2026-12-01', end: '2026-12-31',
  opening_balance: 40, closing_balance: 10,
  transactions: [
    { id: 'a', type: 'purchase', at: '2026-12-03T23:00:00+00:00', business_date: '2026-12-03',
      items: [{ quantity: 2, product_name: 'Suco' }], delta: 20, balance: 60, created_by: 'Caixa',
      exception: { authorized_by: 'Admin', reason: 'Feriado' } },
    { id: 'b', type: 'settlement', method: 'pix', at: '2026-12-05T23:00:00+00:00', business_date: '2026-12-05',
      delta: -50, balance: 10, created_by: 'Caixa', note: '<script>x</script>' },
  ],
};

test('erro de bloqueio traz mensagem, código e se aceita exceção', () => {
  const err = { response: { status: 409, data: { detail: { code: 'limit', message: 'Limite de R$ 100,00 atingido', can_exception: true } } } };
  expect(apiError(err)).toMatchObject({ status: 409, code: 'limit', canException: true, message: 'Limite de R$ 100,00 atingido' });
  expect(apiError({ response: { status: 403, data: { detail: 'Senha do administrador inválida' } } }).message)
    .toBe('Senha do administrador inválida');
  expect(apiError({ response: { status: 422, data: { detail: [{ msg: 'x' }] } } }).message).toMatch(/Dados inválidos/);
  expect(apiError(new Error('Network Error')).message).toBe('Sem conexão com o servidor');
});

test('CSV do extrato: ponto e vírgula, vírgula decimal, aspas e BOM para o Excel', () => {
  const csv = statementCsv(statement);
  expect(csv.startsWith('﻿')).toBe(true);
  expect(csv).toContain('"Joana; ""Jô"""');
  expect(csv).toContain('03/12/2026;');
  expect(csv).toContain('Consumo (2× Suco);Exceção liberada por Admin: Feriado;Caixa;20,00;60,00');
  expect(csv).toContain('Quitação: Pix');
  expect(csv).toContain('-50,00;10,00');
  expect(csv).toContain('Saldo final;10,00');
});

test('página de impressão escapa o texto e mostra os saldos', () => {
  const html = statementPrintHtml(statement);
  expect(html).not.toContain('<script>x</script>');
  expect(html).toContain('&lt;script&gt;');
  expect(html).toContain('01/12/2026 a 31/12/2026');
  expect(html).toMatch(/Saldo final do período: R\$\s10,00/);
});

test('situação na visão geral', () => {
  expect(situation({ blocked: true, block_reason: 'Bloqueado: saldo de novembro/2026' })).toMatch(/novembro/);
  expect(situation({ blocked: false, grace: { message: 'saldo de novembro/2026 em aberto: R$ 40,00, quitar até dia 10' } }))
    .toMatch(/quitar até dia 10/);
  expect(situation({ blocked: false, grace: null })).toBe('Liberado');
  const csv = overviewCsv({ start: '2026-12-01', end: '2026-12-05', employees: [
    { name: 'Ana', limit: 100, used: 30, available: 70, outstanding_total: 30, blocked: false, grace: null,
      period: { net_consumed: 30, settled_total: 0 } }] });
  expect(csv).toContain('Ana;100,00;30,00;70,00;30,00;30,00;0,00;Liberado');
  expect(describeTx({ type: 'void' })).toBe('Estorno de consumo');
});
