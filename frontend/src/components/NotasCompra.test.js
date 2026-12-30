import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import NotasCompra from './NotasCompra';
import { fraseDoResultado } from './ResultadoMes';
import { financeAPI, stockAPI } from '../lib/api';

const mockQr = 'https://www.nfce.fazenda.sp.gov.br/qrcode?p=35260537866791000147650020000717961837664556|3|1';
jest.mock('../lib/api', () => ({ __esModule: true, default: { get: jest.fn() }, financeAPI: {
  scanPurchase: jest.fn(), createPurchase: jest.fn(), listPurchases: jest.fn(), uploadReceipt: jest.fn(), report: jest.fn() },
  stockAPI: { interpretar: jest.fn(), darEntrada: jest.fn(), entradas: jest.fn(), desfazerEntrada: jest.fn() } }));
jest.mock('../lib/utils', () => ({ formatCurrency: (v) => `R$ ${Number(v).toFixed(2)}` }));
jest.mock('./NotaScanner', () => ({ onTexto }) => <button data-testid="ler" onClick={() => onTexto(mockQr)}>ler</button>);
jest.mock('./ui/card', () => ({ Card: (p) => <div {...p} />, CardContent: (p) => <div {...p} />,
  CardHeader: (p) => <div {...p} />, CardTitle: (p) => <h2 {...p} /> }));
jest.mock('./ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('./ui/input', () => ({ Input: (p) => <input {...p} /> }));
jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let caixa;
let raiz;
beforeEach(async () => {
  financeAPI.listPurchases.mockResolvedValue({ data: { total: 0, items: [], por_tipo: [], valor_total: 0 } });
  financeAPI.createPurchase.mockResolvedValue({ data: { id: 'e1' } });
  stockAPI.interpretar.mockResolvedValue({ data: { linhas: [], itens: [] } });
  stockAPI.darEntrada.mockResolvedValue({ data: {} });
  caixa = document.createElement('div');
  document.body.appendChild(caixa);
  raiz = createRoot(caixa);
  await act(async () => raiz.render(<NotasCompra />));
});
afterEach(() => { act(() => raiz.unmount()); caixa.remove(); jest.clearAllMocks(); });

const q = (id) => caixa.querySelector(`[data-testid="${id}"]`);
const clicar = (id) => act(async () => q(id).click());
const digitar = (id, valor) => act(async () => {
  Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(q(id), valor);
  q(id).dispatchEvent(new Event('input', { bubbles: true }));
});
const LIDA = { chave: '35260537866791000147650020000717961837664556', numero_nota: '71796', valor: 300, data: '2026-05-06',
  fornecedor: 'Mercado X', tipo_sugerido: null, itens: [{ nome: 'Carne', quantidade: 5, unidade: 'KG', valor_unitario: 60, valor_total: 300 }],
  ja_lancada: null, consultada: true };

test('escanear, escolher categoria, descrever e salvar', async () => {
  financeAPI.scanPurchase.mockResolvedValue({ data: LIDA });
  await clicar('nota-escanear');
  await clicar('ler');
  expect(q('nota-valor').value).toBe('300,00');
  await clicar('nota-tipo-carne');
  await digitar('nota-descricao', 'Carne da semana');
  await clicar('nota-salvar');
  expect(financeAPI.createPurchase).toHaveBeenCalledWith(expect.objectContaining({
    tipo: 'carne', descricao: 'Carne da semana', valor: 300, chave: LIDA.chave, fornecedor: 'Mercado X', pago: true, itens: LIDA.itens }));
  expect(q('nota-escanear')).not.toBeNull();
});

test('o que a pessoa digitou enquanto buscava não é trocado', async () => {
  let responder;
  financeAPI.scanPurchase.mockReturnValue(new Promise((ok) => { responder = ok; }));
  await clicar('nota-escanear');
  await clicar('ler');
  await digitar('nota-valor', '299,90');
  await act(async () => responder({ data: LIDA }));
  expect(q('nota-valor').value).toBe('299,90');
});

test('sem conexão na consulta, a chave lida vai junto', async () => {
  financeAPI.scanPurchase.mockRejectedValue(new Error('rede'));
  await clicar('nota-escanear');
  await clicar('ler');
  await digitar('nota-valor', '50');
  await clicar('nota-tipo-pao');
  await digitar('nota-descricao', 'Pão');
  await clicar('nota-salvar');
  expect(financeAPI.createPurchase).toHaveBeenCalledWith(expect.objectContaining({ chave: LIDA.chave, valor: 50 }));
});

test('nota repetida avisa e não deixa salvar', async () => {
  financeAPI.scanPurchase.mockResolvedValue({ data: { ...LIDA, ja_lancada: { descricao: 'Carne', valor: 300, data: '2026-05-06', por: 'Ygor' } } });
  await clicar('nota-escanear');
  await clicar('ler');
  expect(q('nota-repetida').textContent).toContain('já foi lançada');
  expect(q('nota-salvar')).toBeNull();
});

const ESTOQUE = [{ id: 's1', nome: 'Hamburguer 150g', unidade: 'un', saldo: 10 }];
const linha = (x) => ({ lido: 'CARNE', stock_item_id: 's1', quantidade: 200, custo_total: 300, conferir: false, aviso: null,
  nome_lido: 'CARNE', quantidade_lida: 30, ...x });

test('nota com item reconhecido dá entrada no estoque, com custo', async () => {
  financeAPI.scanPurchase.mockResolvedValue({ data: { ...LIDA, tipo_sugerido: 'carne' } });
  stockAPI.interpretar.mockResolvedValue({ data: { itens: ESTOQUE, linhas: [linha(), linha({ stock_item_id: null, lido: 'SACOLA', quantidade: null })] } });
  await clicar('nota-escanear');
  await clicar('ler');
  await digitar('nota-descricao', 'Carne');
  await clicar('nota-salvar');
  expect(stockAPI.darEntrada).toHaveBeenCalledWith(expect.objectContaining({ origem: 'nota', despesa_id: 'e1',
    linhas: [{ stock_item_id: 's1', quantidade: 200, custo_total: 300, nome_lido: 'CARNE', quantidade_lida: 30 }] }));
});

test('item do estoque sem quantidade não deixa salvar pela metade', async () => {
  financeAPI.scanPurchase.mockResolvedValue({ data: { ...LIDA, tipo_sugerido: 'carne' } });
  stockAPI.interpretar.mockResolvedValue({ data: { itens: ESTOQUE, linhas: [linha({ quantidade: null })] } });
  await clicar('nota-escanear');
  await clicar('ler');
  await digitar('nota-descricao', 'Carne');
  await clicar('nota-salvar');
  expect(financeAPI.createPurchase).not.toHaveBeenCalled();
});

test('frase do resultado', () => {
  expect(fraseDoResultado({ situacao: 'lucro', lucro_cmv: 220, lucro_compras: 200 })).toBe('Lucro entre R$ 200.00 e R$ 220.00.');
  expect(fraseDoResultado({ situacao: 'prejuizo', lucro_cmv: null, lucro_compras: -50 })).toBe('Prejuízo de R$ 50.00.');
  expect(fraseDoResultado({ situacao: 'atencao', lucro_cmv: 30, lucro_compras: -10 })).toBe('O resultado fica entre R$ -10.00 e R$ 30.00.');
});
