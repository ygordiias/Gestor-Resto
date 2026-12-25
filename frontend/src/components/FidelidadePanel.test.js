import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import FidelidadePanel from './FidelidadePanel';
import { loyaltyAPI, productsAPI } from '../lib/api';

const mockPassa = ({ children }) => <div>{children}</div>;
jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock('../lib/utils', () => ({ formatCurrency: (v) => `R$ ${Number(v).toFixed(2)}` }));
jest.mock('../lib/api', () => ({
  productsAPI: { getAll: jest.fn() },
  loyaltyAPI: { getConfig: jest.fn(), saveConfig: jest.fn(), listCoupons: jest.fn(), createCoupon: jest.fn(), updateCoupon: jest.fn(),
    listRewards: jest.fn(), createReward: jest.fn(), updateReward: jest.fn(), createExamples: jest.fn(), findAccounts: jest.fn(), resetPin: jest.fn() },
}));
jest.mock('./ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('./ui/input', () => ({ Input: (p) => <input {...p} /> }));
jest.mock('./ui/label', () => ({ Label: (p) => <label {...p} /> }));
jest.mock('./ui/badge', () => ({ Badge: (p) => mockPassa(p) }));
jest.mock('./ui/card', () => {
  const Div = ({ children, ...p }) => <div {...p}>{children}</div>;
  return { Card: Div, CardContent: Div, CardDescription: Div, CardHeader: Div, CardTitle: Div };
});
jest.mock('./ui/dialog', () => ({ Dialog: ({ open, children }) => (open ? <div>{children}</div> : null), DialogContent: (p) => mockPassa(p),
  DialogHeader: (p) => mockPassa(p), DialogTitle: (p) => mockPassa(p), DialogDescription: (p) => mockPassa(p), DialogFooter: (p) => mockPassa(p) }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let container;
let root;
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const clicar = (id) => act(async () => { q(id).click(); });
const digitar = (id, valor) => act(async () => {
  const el = q(id);
  const tipo = el.tagName === 'SELECT' ? window.HTMLSelectElement : window.HTMLInputElement;
  Object.getOwnPropertyDescriptor(tipo.prototype, 'value').set.call(el, valor);
  el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
});
const CONFIG = { cupons_ativo: false, pontos_ativo: false, pontos_por_real: 1 };
const RECOMPENSA = { id: 'r1', product_id: 'davi', pontos: 250, dinheiro: 20, ativo: false };

beforeEach(async () => {
  jest.clearAllMocks();
  loyaltyAPI.getConfig.mockResolvedValue({ data: CONFIG });
  loyaltyAPI.listCoupons.mockResolvedValue({ data: [] });
  loyaltyAPI.listRewards.mockResolvedValue({ data: [RECOMPENSA] });
  productsAPI.getAll.mockResolvedValue({ data: [{ id: 'davi', name: 'O Rei Davi', price: 50 }] });
  for (const f of ['saveConfig', 'createCoupon', 'updateReward', 'createReward', 'createExamples', 'resetPin']) loyaltyAPI[f].mockResolvedValue({ data: {} });
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(<FidelidadePanel />); });
});
afterEach(() => { act(() => root.unmount()); container.remove(); });

test('nasce DESLIGADO; ligar só grava depois da confirmação', async () => {
  expect(q('chave-pontos_ativo').textContent).toContain('DESLIGADO');
  await clicar('botao-pontos_ativo');
  expect(loyaltyAPI.saveConfig).not.toHaveBeenCalled();
  expect(q('confirmar-aviso').textContent).toContain('nenhuma recompensa está ligada');
  await clicar('confirmar-nao');
  expect(loyaltyAPI.saveConfig).not.toHaveBeenCalled();
  await clicar('botao-pontos_ativo');
  loyaltyAPI.getConfig.mockResolvedValue({ data: { ...CONFIG, pontos_ativo: true } });
  await clicar('confirmar-sim');
  expect(loyaltyAPI.saveConfig).toHaveBeenCalledWith({ ...CONFIG, pontos_ativo: true });
  expect(q('chave-pontos_ativo').textContent).toMatch(/LIGADO/);
  expect(q('chave-pontos_ativo').textContent).not.toContain('DESLIGADO');
  // Desligar é direto, sem pergunta.
  await clicar('botao-pontos_ativo');
  expect(loyaltyAPI.saveConfig).toHaveBeenLastCalledWith(CONFIG);
});

test('cria cupom com vírgula no mínimo e código em maiúsculas', async () => {
  await clicar('cupom-novo');
  await digitar('cupom-codigo', 'natal10');
  await digitar('cupom-titulo', 'Natal');
  await digitar('cupom-percentual', '10');
  await digitar('cupom-minimo', '50,50');
  await clicar('cupom-salvar');
  expect(loyaltyAPI.createCoupon.mock.calls[0][0]).toMatchObject({ codigo: 'NATAL10', percentual: 10, minimo: 50.5, limite_total: null, ativo: false });
  expect(q('cupom-salvar')).toBeNull();
});

test('recompensa: mostra a faixa, liga e cria com a faixa calculada', async () => {
  expect(q('recompensa-r1').textContent).toContain('Faixa: 201 a 300 pontos');
  await clicar('recompensa-ativo-r1');
  expect(loyaltyAPI.updateReward).toHaveBeenCalledWith('r1', { product_id: 'davi', pontos: 250, dinheiro: 20, ativo: true });
  await clicar('recompensa-nova');
  await digitar('recompensa-produto', 'davi');
  await digitar('recompensa-pontos', '500');
  expect(q('recompensa-faixa').textContent).toContain('401 a 500 pontos');
  await clicar('recompensa-salvar');
  expect(loyaltyAPI.createReward).toHaveBeenCalledWith({ product_id: 'davi', pontos: 500, dinheiro: 0, ativo: false });
});

test('busca a conta pelo telefone e zera o PIN com confirmação', async () => {
  loyaltyAPI.findAccounts.mockResolvedValue({ data: { telefone: '16999990000', nome: 'Ana', saldo: 80 } });
  await digitar('conta-telefone', '16999990000');
  await clicar('conta-buscar');
  expect(loyaltyAPI.findAccounts).toHaveBeenCalledWith('16999990000');
  expect(q('conta-resultado').textContent).toContain('(16) 99999-0000 · 80 pontos');
  await clicar('conta-zerar-pin');
  expect(loyaltyAPI.resetPin).not.toHaveBeenCalled();
  await clicar('confirmar-sim');
  expect(loyaltyAPI.resetPin).toHaveBeenCalledWith('16999990000');
});

test('sem conseguir ler a configuração não mostra DESLIGADO por engano', async () => {
  act(() => root.unmount());
  root = createRoot(container);
  loyaltyAPI.getConfig.mockRejectedValue({ response: { data: { detail: 'Sem permissão' } } });
  await act(async () => { root.render(<FidelidadePanel />); });
  expect(q('fidelidade-erro').textContent).toContain('Sem permissão');
  expect(container.textContent).not.toContain('DESLIGADO');
});

test('criar exemplos diz o que ficou de fora e por quê', async () => {
  loyaltyAPI.createExamples.mockResolvedValue({ data: { criadas: [{ nome: 'Água' }], ignoradas: [{ nome: 'Amós', motivo: 'Produto não encontrado' }] } });
  await clicar('recompensa-exemplos');
  expect(q('exemplos-ignorados').textContent).toContain('Amós: Produto não encontrado');
});
