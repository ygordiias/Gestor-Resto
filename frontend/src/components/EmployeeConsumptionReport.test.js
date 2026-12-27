import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import EmployeeConsumptionReport from './EmployeeConsumptionReport';

const mockChamadas = [];
let mockResposta;
const mockAvisos = [];
jest.mock('../lib/api', () => ({ __esModule: true, default: {
  get: (url, cfg) => { mockChamadas.push([url, cfg]); return mockResposta(url, cfg); } } }));
jest.mock('sonner', () => ({ toast: { error: (m) => mockAvisos.push(m) } }));
// PR 3: exportar (.xlsx) é do superadmin; o gerente vê o relatório sem o botão.
jest.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ user: global.__user }) }));
global.__user = { id: 'u-sol', role: 'superadmin' };
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const linha = (extra) => ({ at: '2026-12-05T23:00:00+00:00', business_date: '2026-12-05', employee: 'Joana', item: 'Lanche',
  quantity: 2, unit_price: 30, discount_pct: 10, total: 54, created_by: 'Caixa Ana', launch: 'A1B2C3', voided: false, ...extra });
const REL = { start: '2026-12-01', end: '2026-12-05', today: '2026-12-05',
  rows: [linha(), linha({ item: 'Suco', at: '2026-12-06T04:00:00+00:00', voided: true, voided_by: 'Admin', void_note: 'errado' })],
  by_employee: [{ employee_id: 'e1', employee: 'Joana', consumed: 54, paid: 20, balance: 34 }],
  by_item: [{ item: 'Lanche', quantity: 2, launches: 1, total: 54 }],
  totals: { consumed: 54, paid: 20, balance: 34, voided: 10 } };

let container; let root; let rel;
const texto = (el) => el.textContent.replace(/\s+/g, ' ');
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const botao = (t) => [...container.querySelectorAll('button')].find((b) => b.textContent.includes(t));
const mudar = (el, valor) => act(() => {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value').set.call(el, valor);
  el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
});
const consultar = () => act(async () => { botao('Consultar').click(); });

beforeEach(async () => {
  mockChamadas.length = 0; mockAvisos.length = 0; rel = REL;
  mockResposta = (url) => Promise.resolve({ data: url.endsWith('overview')
    ? { start: '2026-12-01', end: '2026-12-05', employees: [{ id: 'e1', name: 'Joana', active: true }, { id: 'e2', name: 'Bruno', active: false }] }
    : url.endsWith('.xlsx') ? new Blob(['x']) : rel });
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container);
  await act(async () => { root.render(<EmployeeConsumptionReport />); });
});
afterEach(() => { act(() => root.unmount()); container.remove(); });

test('começa no mês atual, filtra por funcionário e mostra totais e linhas', async () => {
  expect([...container.querySelectorAll('option')].map((o) => o.textContent)).toEqual(['Todos', 'Joana', 'Bruno (inativo)']);
  mudar(container.querySelector('select'), 'e1');
  await consultar();
  expect(mockChamadas[1][1].params).toEqual({ start: '2026-12-01', end: '2026-12-05', employee_id: 'e1' });
  expect(texto(q('consumption-totals'))).toMatch(/Consumido no período ?R\$ 54,00.*R\$ 20,00.*Saldo devedor hoje \(05\/12\/2026\) ?R\$ 34,00.*R\$ 10,00/);
  expect(texto(q('consumption-rows'))).toMatch(/05\/12\/2026 20:00 ?Joana ?Lanche ?2 ?R\$ 30,00 ?10% ?R\$ 54,00 ?Caixa Ana ?A1B2C3/);
});

test('estorno marcado; madrugada mostra a hora real e o dia em que conta', async () => {
  await consultar();
  const estornado = texto(q('consumption-rows').querySelectorAll('tbody tr')[1]);
  expect(estornado).toMatch(/06\/12\/2026 01:00 ?conta no dia 05\/12\/2026/);
  expect(estornado).toMatch(/Estornado por Admin: errado/);
});

test('resumos por funcionário e por item', async () => {
  await consultar();
  await act(async () => botao('Por funcionário').click());
  expect(texto(q('consumption-by-employee'))).toMatch(/Joana ?R\$ 54,00 ?R\$ 20,00 ?R\$ 34,00/);
  await act(async () => botao('Por item').click());
  expect(texto(q('consumption-by-item'))).toMatch(/Lanche ?2 ?1 ?R\$ 54,00/);
});

test('planilha usa os filtros da consulta na tela', async () => {
  URL.createObjectURL = () => 'blob:x'; URL.revokeObjectURL = () => {};
  let nome;
  const clique = jest.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function baixar() { nome = this.download; });
  await consultar();
  mudar(container.querySelector('select'), 'e2'); // mexeu depois de consultar
  await act(async () => botao('Exportar planilha').click());
  const [url, cfg] = mockChamadas[mockChamadas.length - 1];
  expect([url, cfg.responseType, cfg.params]).toEqual(['/employee-credit/report.xlsx', 'blob', { start: '2026-12-01', end: '2026-12-05' }]);
  expect(nome).toBe('consumo-funcionarios-2026-12-01-a-2026-12-05.xlsx');
  clique.mockRestore();
});

test('período invertido não consulta; vazio e erro avisam', async () => {
  mudar(container.querySelector('input'), '2026-12-31');
  await consultar();
  expect(mockAvisos).toEqual(['Informe um período válido']);
  expect(mockChamadas).toHaveLength(1);
  mudar(container.querySelector('input'), '2026-12-01');
  rel = { ...REL, rows: [], by_employee: [], by_item: [] };
  await consultar();
  expect(texto(container)).toContain('Nenhum consumo no período.');
  mockResposta = () => Promise.reject(new Error('rede'));
  await consultar();
  expect(mockAvisos[1]).toBe('Sem conexão com o servidor');
});

test('lista longa abre aos poucos', async () => {
  rel = { ...REL, rows: Array.from({ length: 150 }, () => linha()) };
  await consultar();
  expect(q('consumption-rows').querySelectorAll('tbody tr')).toHaveLength(100);
  await act(async () => botao('Mostrar mais (50 linhas)').click());
  expect(q('consumption-rows').querySelectorAll('tbody tr')).toHaveLength(150);
});

test('sem o código exportar o botão da planilha some (PR 3)', async () => {
  global.__user = { id: 'u-ana', role: 'admin', codigos: ['relatorios', 'consumo_cadastro', 'caixa'] };
  await act(async () => root.render(<EmployeeConsumptionReport />));
  await consultar();
  expect(texto(container)).toContain('Joana'); // o relatório aparece
  expect(q('consumption-export')).toBeNull();
  global.__user = { id: 'u-sol', role: 'superadmin' };
});
