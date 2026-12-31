// Histórico de pedidos: lista, busca, detalhe com endereço e reimpressão; nada que mude o pedido.
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import OrderHistoryPage from './OrderHistoryPage';
import { etiquetaHtml, printPreBill } from '../lib/impressao';
import { linkDeLigar, linkDoMapa, semProntoDaCozinha } from '../lib/historicoPedidos';
import { OrderHeader } from '../components/OrderHeader';

const mockHistory = jest.fn();
const mockDetail = jest.fn();
jest.mock('../lib/api', () => ({ __esModule: true, default: {}, ordersAPI: { history: (...a) => mockHistory(...a), historyDetail: (...a) => mockDetail(...a) } }));
const mockPassa = ({ children }) => <div>{children}</div>;
jest.mock('../components/Layout', () => (p) => mockPassa(p));
jest.mock('../components/CashierBilling', () => ({ preBillLineExtras: () => '' }));
jest.mock('../components/ItemOptions', () => () => null);
jest.mock('../components/ui/button', () => ({ Button: ({ variant, size, asChild, children, ...p }) => (asChild ? children : <button {...p}>{children}</button>) }));
jest.mock('../components/ui/input', () => ({ Input: (p) => <input {...p} /> }));
jest.mock('../components/ui/dialog', () => ({ Dialog: ({ open, children }) => (open ? <div data-testid="janela">{children}</div> : null),
  DialogContent: (p) => mockPassa(p), DialogHeader: (p) => mockPassa(p), DialogTitle: (p) => mockPassa(p), DialogDescription: (p) => mockPassa(p) }));
jest.mock('../lib/utils', () => ({ cn: (...a) => a.filter(Boolean).join(' '), formatCurrency: (v) => `R$ ${Number(v || 0).toFixed(2)}` }));
jest.mock('sonner', () => ({ toast: { success: () => {}, error: () => {} } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const LINHA = { id: 'a', order_code: 'EM-0011', order_number: 12, source: 'online', origin: 'web', delivery_type: 'delivery', kind: 'entrega',
  origin_label: 'Site', customer_name: 'José Teste', customer_phone: '16990000011', neighborhood: 'Centro', total: 48, status: 'delivered',
  closed_at: '2026-12-31T00:43:00+00:00', closed_by: 'Carla' };
const ORDER = { ...LINHA, items: [{ id: 'i1', product_name: 'Ester', quantity: 1, unit_price: 42, status: 'delivered', status_before_close: 'preparing' }] };
const ADDRESS = { street: 'Rua Exemplo, 120', complement: 'apto 3, portão azul', neighborhood: 'Centro' };
const DETALHE = { order: ORDER, summary: LINHA, address: ADDRESS, payments: [{ method: 'pix', amount: 48, change: 0, by: 'Carla' }],
  steps: [{ step: 'created', at: '2026-12-30T23:50:00+00:00' }, { step: 'out', at: '2026-12-31T00:20:00+00:00', by: 'Beto' },
    { step: 'closed', at: '2026-12-31T00:43:00+00:00', by: 'Carla' }] };
const resposta = (extra = {}) => Promise.resolve({ data: { start: '2026-12-29', end: '2026-12-30', all_days: false, total: 1, page: 1, has_more: false, orders: [LINHA], ...extra } });

let container;
let root;
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const digitar = (el, valor) => act(async () => {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value').set.call(el, valor);
  el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
});
beforeEach(async () => {
  jest.useFakeTimers();
  mockHistory.mockReset().mockImplementation(() => resposta());
  mockDetail.mockReset().mockResolvedValue({ data: DETALHE });
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(<OrderHistoryPage />); });
});
afterEach(async () => { await act(async () => root.unmount()); container.remove(); jest.useRealTimers(); });

test('a linha mostra código, tipo, cliente, telefone, bairro, total, hora de São Paulo e quem fechou', () => {
  const texto = q('historico-a').textContent;
  ['EM-0011', 'Nº 12', 'ENTREGA', 'José Teste', '(16) 99000-0011', 'Centro', 'R$ 48.00', '30/12 21:43', 'Carla', 'Site'].forEach((t) => expect(texto).toContain(t));
  expect(mockHistory).toHaveBeenLastCalledWith({ page: 1 }); // hoje e ontem: quem decide é o servidor
  expect(q('historico-de').value).toBe('2026-12-29');
});

test('busca espera a pessoa parar de digitar e vale para todos os dias', async () => {
  mockHistory.mockImplementation(() => resposta({ all_days: true, total: 0, orders: [] }));
  await digitar(q('historico-busca'), 'EM-00');
  await digitar(q('historico-busca'), 'EM-0099');
  expect(mockHistory).toHaveBeenCalledTimes(1);
  await act(async () => { jest.advanceTimersByTime(400); });
  expect(mockHistory).toHaveBeenCalledTimes(2);
  expect(mockHistory).toHaveBeenLastCalledWith({ q: 'EM-0099', page: 1 });
  expect(q('historico-vazio').textContent).toContain('Nenhum pedido fechado com essa busca');
  expect(q('historico-de').disabled).toBe(true);
});

test('filtros vão para o servidor e mudar uma data fixa a outra', async () => {
  await act(async () => { q('historico-tipo-retirada').click(); });
  await digitar(q('historico-origem'), '99');
  await digitar(q('historico-de'), '2026-12-20');
  expect(mockHistory).toHaveBeenLastCalledWith({ kind: 'retirada', origin: '99', start: '2026-12-20', end: '2026-12-30', page: 1 });
});

test('mostrar mais soma a página seguinte', async () => {
  mockHistory.mockImplementation(({ page, kind }) => (kind ? resposta({ has_more: true, total: 51, page, orders: [{ ...LINHA, id: `p${page}` }] }) : resposta()));
  await act(async () => { q('historico-tipo-entrega').click(); });
  await act(async () => { q('historico-mais').click(); });
  expect(q('historico-p1') && q('historico-p2')).toBeTruthy();
});

test('erro aparece com tentar de novo', async () => {
  mockHistory.mockRejectedValueOnce({ response: { data: { detail: 'Data inválida' } } });
  await act(async () => { q('historico-tipo-salao').click(); });
  const alerta = container.querySelector('[role="alert"]');
  expect(alerta.textContent).toContain('Data inválida');
  await act(async () => { alerta.querySelector('button').click(); });
  expect(q('historico-a')).toBeTruthy();
});

test('detalhe: endereço completo, mapa, ligar, WhatsApp, pagamento e quem fez; nada que altere', async () => {
  await act(async () => { q('historico-a').click(); });
  expect(mockDetail).toHaveBeenCalledWith('a');
  const texto = q('historico-detalhe').textContent;
  ['Rua Exemplo, 120', 'Centro', 'apto 3, portão azul', 'Ester', 'A cozinha não marcou como pronto', 'Pix · recebido por Carla',
    'Saiu para entrega · 30/12 21:20 · Beto', 'Fechado · 30/12 21:43 · Carla'].forEach((t) => expect(texto).toContain(t));
  expect(decodeURIComponent(q('abrir-mapa').href)).toContain('Rua Exemplo, 120, Centro, São Carlos - SP');
  expect(q('ligar-cliente').getAttribute('href')).toBe('tel:+5516990000011');
  expect(q('customer-whatsapp').href).toContain('wa.me/5516990000011');
  const botoes = [...q('historico-detalhe').querySelectorAll('button')].map((b) => b.textContent);
  expect(botoes).toEqual(['Reimprimir comanda', 'Etiqueta de entrega']);
});

test('reimpressão da comanda diz que é reimpressão e quando fechou; a pré-conta do Caixa não muda', async () => {
  let html = '';
  const janela = { document: { open: () => {}, write: (h) => { html = h; }, close: () => {} } };
  const abrir = jest.spyOn(window, 'open').mockReturnValue(janela);
  await act(async () => { q('historico-a').click(); });
  await act(async () => { q('reimprimir-comanda').click(); });
  expect(html).toContain('REIMPRESSÃO DE COMANDA');
  expect(html).toContain('Fechado em 30/12 21:43 por Carla');
  expect(html).not.toContain('Pagamento não confirmado');
  await act(async () => { q('reimprimir-etiqueta').click(); });
  expect(html).toContain('Rua Exemplo, 120');
  printPreBill(ORDER, '80');
  expect(html).toContain('PRÉ-CONTA - NÃO FISCAL');
  expect(html).toContain('Pagamento não confirmado');
  abrir.mockRestore();
});

test('etiqueta escapa o que o cliente escreveu', () => {
  const html = etiquetaHtml({ ...ORDER, customer_name: '<img src=x>' }, { ...ADDRESS, complement: '<script>1</script>' });
  expect(html).not.toContain('<img');
  expect(html).not.toContain('<script>1');
  expect(html).toContain('EM-0011');
});

test('links e aviso da cozinha', () => {
  expect(linkDoMapa({})).toBe(null);
  expect(linkDeLigar('')).toBe(null);
  expect(semProntoDaCozinha({ status: 'delivered' }, { status: 'preparing' })).toBe(true); // pedido antigo
  expect(semProntoDaCozinha({ status: 'delivered' }, { status: 'delivered', status_before_close: 'ready' })).toBe(false);
  expect(semProntoDaCozinha({ status: 'cancelled' }, { status: 'preparing' })).toBe(false);
});

test('card do Caixa: EM-0011 é o grande; nas outras telas continua o Nº', async () => {
  const numero = () => q('order-header-number').textContent;
  await act(async () => { root.render(<OrderHeader order={LINHA} codigoGrande />); });
  expect(numero()).toBe('EM-0011');
  expect(q('order-header-gestor').textContent).toBe('Nº 12');
  await act(async () => { root.render(<OrderHeader order={LINHA} />); });
  expect(numero()).toBe('Nº 12');
  await act(async () => { root.render(<OrderHeader order={{ id: 'm', order_number: 3, table_number: 5 }} codigoGrande />); });
  expect(numero()).toBe('Nº 3');
});
