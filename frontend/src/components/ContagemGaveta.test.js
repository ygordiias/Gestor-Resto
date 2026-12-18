import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { ContagemGaveta, HistoricoCaixa, centavosDe, conferirContagem } from './ContagemGaveta';
import api from '../lib/api';

jest.mock('../lib/api', () => ({ __esModule: true, default: { get: jest.fn() } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container; let root;
beforeEach(() => { container = document.createElement('div'); root = createRoot(container); });
afterEach(() => act(() => root.unmount()));
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const txt = (id) => q(id).textContent.replace(/\s+/g, ' ');

test('valores digitados no caixa', () => {
  expect(centavosDe('1.234,56')).toBe(123456);
  expect(centavosDe('170')).toBe(17000);
  expect(centavosDe('R$ 170,5')).toBe(17050);
  expect(centavosDe('')).toBeNull();
  expect(centavosDe('abc')).toBeNull();
  expect(centavosDe('-5')).toBeNull();
});

test('bateu: sem justificativa; diferença: justificativa obrigatória', () => {
  expect(conferirContagem(170, '', '')).toMatchObject({ pronto: false, erro: 'Informe o dinheiro contado' });
  expect(conferirContagem(170, '170,00', '')).toMatchObject({ pronto: true, diferenca: 0, precisaJustificar: false });
  expect(conferirContagem(170, '165', '')).toMatchObject({ pronto: false, diferenca: -5, precisaJustificar: true });
  expect(conferirContagem(170, '165', 'troco a mais')).toMatchObject({ pronto: true });
});

test('mostra esperado, diferença e pede a justificativa', () => {
  act(() => root.render(<ContagemGaveta esperado={170} contado="165" onContado={jest.fn()} justificativa="" onJustificativa={jest.fn()} />));
  expect(txt('contagem-esperado')).toMatch(/170,00/);
  expect(txt('contagem-diferenca')).toMatch(/Falta ?R\$ ?5,00/);
  expect(q('contagem-justificativa')).not.toBeNull();
  act(() => root.render(<ContagemGaveta esperado={170} contado="170" onContado={jest.fn()} justificativa="" onJustificativa={jest.fn()} />));
  expect(txt('contagem-diferenca')).toMatch(/Bateu/);
  expect(q('contagem-justificativa')).toBeNull();
});

test('histórico do caixa com contado, diferença e justificativa', async () => {
  api.get.mockResolvedValue({ data: [{ id: 'r1', closed_at: '2026-12-18T03:00:00Z', closed_by: 'Caixa Ana',
    expected_cash: 170, counted_cash: 165, cash_difference: -5, difference_justification: 'troco a mais',
    service_fee_removed_count: 1, service_fee_removed_total: 7.8, delivery_change_pending_count: 0 }] });
  await act(async () => { root.render(<HistoricoCaixa atualizar={0} />); });
  expect(api.get).toHaveBeenCalledWith('/cash-register/history', { params: { limit: 15 } });
  const t = txt('historico-r1');
  expect(t).toMatch(/Esperado R\$ ?170,00 · Contado R\$ ?165,00 · falta R\$ ?5,00/);
  expect(t).toMatch(/Justificativa: troco a mais/);
  expect(t).toMatch(/10% retirados: 1/);
});
