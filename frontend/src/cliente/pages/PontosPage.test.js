import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import PontosPage from './PontosPage';
import CuponsPage from './CuponsPage';
import { CriarContaPontos } from '../components/ContaPontos';
import { FidelidadeProvider } from '../FidelidadeProvider';
import { esquecerDados } from '../dadosCliente';

const mockNavigate = jest.fn();
jest.mock('react-router-dom', () => ({ useNavigate: () => mockNavigate, useLocation: () => ({ state: null }) }), { virtual: true });
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
beforeEach(() => { mockNavigate.mockClear(); container = document.createElement('div'); root = createRoot(container); });
afterEach(() => act(() => root.unmount()));
const q = (id) => container.querySelector(`[data-testid="${id}"]`);

test('Seus pontos mostra "Em breve" e nenhum saldo, regra ou resgate', async () => {
  await act(async () => { root.render(<PontosPage />); });
  const texto = q('pontos').textContent;
  expect(q('pontos-em-breve').textContent).toBe('Em breve');
  expect(texto).not.toMatch(/\d+\s*(pontos|pts)/i); // nenhum número de pontos
  expect(texto).not.toMatch(/R\$/); // nenhuma regra de valor
  expect(texto).not.toMatch(/Resgatar|saldo/i);
  expect(container.querySelector('a[href], button:not([data-testid="loja-voltar"])')).toBeNull();
  await act(async () => { q('loja-voltar').click(); });
  expect(mockNavigate).toHaveBeenCalledWith('/pedir');
});


const REGRAS = {
  cupons_ativo: true, pontos_ativo: true, pontos_por_real: 1,
  cupons: [{ codigo: 'EMAUS10', titulo: '10% no pedido', percentual: 10, minimo: 40, fim: '2027-01-15' }],
  recompensas: [
    { id: 'r1', nome: 'Água', pontos: 50, dinheiro: 0, preco: 5 },
    { id: 'r2', nome: 'Amós', pontos: 120, dinheiro: 20, preco: 27.9 },
    { id: 'r3', nome: 'Davi', pontos: 500, dinheiro: 0, preco: 41.9 }],
};
const CONTA = { telefone_mascarado: '(16) 9****-0000', nome: 'Ana', saldo: 130 };
let respostas; let chamadas;
const json = (body, status = 200) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
function servidor(extra = {}) {
  chamadas = [];
  respostas = { '/public/fidelidade': () => json(REGRAS), '/public/pontos/eu': () => json({ ...CONTA, extrato: [{ tipo: 'ganho', pontos: 58, em: '2026-12-25T01:00:00Z' }] }),
    '/public/pontos/entrar': () => json({ token: 'tk', ...CONTA }), '/public/pontos/conta': () => json({ token: 'tk', ...CONTA, saldo: 0 }), '/public/pontos/sair': () => json({ ok: true }), ...extra };
  global.fetch = jest.fn((url, opts = {}) => {
    const rota = url.slice(url.indexOf('/public'));
    chamadas.push([rota, opts.body ? JSON.parse(opts.body) : null, opts.headers?.['X-Loja-Token']]);
    return respostas[rota] ? respostas[rota]() : json({ detail: 'Not Found' }, 404);
  });
}
function digitar(id, valor) {
  Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(q(id), valor);
  q(id).dispatchEvent(new Event('input', { bubbles: true }));
}
const comFidelidade = (filho) => act(async () => { document.body.appendChild(container); root.render(<FidelidadeProvider>{filho}</FidelidadeProvider>); });

describe('com o servidor', () => {
  beforeEach(() => window.localStorage.clear());
  afterEach(() => { container.remove(); delete global.fetch; });

  test.each([['404', () => json({}, 404)], ['rede fora', () => Promise.reject(new Error('x'))], ['desligado', () => json({ ...REGRAS, cupons_ativo: false, pontos_ativo: false })]])(
    '%s: Cupons e Pontos ficam "Em breve"', async (_, resposta) => {
      servidor({ '/public/fidelidade': resposta });
      await comFidelidade(<><CuponsPage /><PontosPage /></>);
      expect(q('cupons-em-breve').textContent).toMatch(/Em breve/);
      expect(q('pontos-em-breve')).not.toBeNull();
      expect(container.textContent).not.toMatch(/EMAUS10|Água/);
    });

  test('entra com telefone e PIN, vê saldo, faixas, falta e extrato; escolhe uma troca só', async () => {
    servidor();
    await comFidelidade(<PontosPage />);
    expect(q('trocar-r1').textContent).toBe('Entrar para trocar');
    expect(q('cadastro-pontos')).not.toBeNull(); // cliente novo vê o cadastro primeiro
    await act(async () => { q('trocar-r1').click(); });
    expect(q('modo-entrar').getAttribute('aria-pressed')).toBe('true');
    await act(async () => { digitar('pontos-telefone', '16999990000'); digitar('pontos-pin', '12ab3456789'); });
    expect(q('pontos-pin').value).toBe('123456');
    await act(async () => { q('pontos-entrar').click(); });
    expect(chamadas.find(c => c[0] === '/public/pontos/entrar')[1]).toEqual({ telefone: '(16) 99999-0000', pin: '123456' });
    expect(chamadas.find(c => c[0] === '/public/pontos/eu')[2]).toBe('tk');
    expect(q('saldo').textContent).toBe('130');
    expect(container.textContent).toMatch(/Até 50 pontosLiberada/);
    expect(container.textContent).toMatch(/401 a 500 pontosBloqueada/);
    expect(q('trocar-r3').disabled).toBe(true);
    expect(q('trocar-r3').textContent).toBe('Faltam 370 pontos');
    expect(q('extrato').textContent).toMatch(/Pedido entregue.*\+58/);
    await act(async () => { q('trocar-r1').click(); });
    expect(q('saldo').textContent).toBe('80');
    await act(async () => { q('trocar-r2').click(); }); // troca a escolhida: 120 cabem em 130
    expect(q('saldo').textContent).toBe('10');
    expect(q('trocar-r1').getAttribute('aria-pressed')).toBe('false');
    expect(window.localStorage.getItem('emaus.pontos.v1')).toBe('tk');
    await act(async () => { esquecerDados(); }); // LGPD: sai da conta também
    expect(q('acesso-pontos')).not.toBeNull();
    expect(window.localStorage.getItem('emaus.pontos.v1')).toBeNull();
    expect(chamadas.some(c => c[0] === '/public/pontos/sair' && c[2] === 'tk')).toBe(true);
  });

  test('PIN errado mostra o motivo; sessão vencida volta para a entrada', async () => {
    window.localStorage.setItem('emaus.pontos.v1', 'velho');
    servidor({ '/public/pontos/eu': () => json({ detail: 'x' }, 401), '/public/pontos/entrar': () => json({ detail: 'Telefone ou PIN incorreto' }, 401) });
    await comFidelidade(<PontosPage />);
    expect(window.localStorage.getItem('emaus.pontos.v1')).toBeNull();
    await act(async () => { q('modo-entrar').click(); });
    expect(q('sem-cadastro')).toBeNull();
    await act(async () => { digitar('pontos-telefone', '16999990000'); digitar('pontos-pin', '111111'); });
    await act(async () => { q('pontos-entrar').click(); });
    expect(q('pontos-erro').textContent).toBe('Telefone ou PIN incorreto');
    expect(q('sem-cadastro').textContent).toMatch(/Ainda não tem cadastro\? Crie em 1 minuto/);
    await act(async () => { q('sem-cadastro-criar').click(); });
    expect(q('pontos-telefone').value).toBe('(16) 99999-0000'); // leva o telefone digitado
  });

  test('Criar conta sem pedido: envia nome, telefone e PIN e explica o que falta', async () => {
    const pendente = { telefone_mascarado: '(16) 9****-0000', nome: 'Bia Souza', saldo: 0, confirmada: false };
    servidor({ '/public/pontos/cadastro': () => json({ token: 'tk', ...pendente }), '/public/pontos/eu': () => json({ ...pendente, extrato: [] }) });
    await comFidelidade(<PontosPage />);
    expect([q('modo-criar').textContent, q('modo-entrar').textContent]).toEqual(['Criar conta', 'Já tenho conta']);
    await act(async () => { q('cadastro-enviar').click(); });
    expect(q('cadastro-erro').textContent).toBe('Informe seu nome');
    await act(async () => { digitar('conta-nome', 'Bia Souza'); digitar('pontos-telefone', '16999990000'); digitar('novo-pin', '902146'); digitar('repete-pin', '902146'); });
    await act(async () => { q('cadastro-enviar').click(); });
    expect(chamadas.find(c => c[0] === '/public/pontos/cadastro')[1]).toEqual({ nome: 'Bia Souza', telefone: '(16) 99999-0000', pin: '902146' });
    expect(q('conta-pendente').textContent).toMatch(/Pronto!Sua conta fica ativa no seu primeiro pedido pelo site com este telefone\./);
    expect(q('pendente-pedir').textContent).toBe('Fazer meu pedido');
    await act(async () => { q('pendente-entrar').click(); });
    expect(q('entrar-pontos')).not.toBeNull();
  });

  test('criar conta: PINs iguais, com o link secreto do pedido', async () => {
    servidor();
    await comFidelidade(<CriarContaPontos trackingToken="tok-1" cliente={{ customer_name: 'Ana', customer_phone: '16999990000' }} />);
    expect(container.textContent).toMatch(/Quer ganhar pontos com este pedido\? Crie sua conta/);
    expect([q('conta-nome').value, q('pontos-telefone').value, q('pontos-telefone').readOnly]).toEqual(['Ana', '(16) 99999-0000', true]);
    await act(async () => { digitar('novo-pin', '123456'); digitar('repete-pin', '123450'); });
    await act(async () => { q('criar-conta-botao').click(); });
    expect(q('conta-erro').textContent).toMatch(/iguais/);
    await act(async () => { digitar('repete-pin', '123456'); });
    await act(async () => { q('criar-conta-botao').click(); });
    expect(chamadas.find(c => c[0] === '/public/pontos/conta')[1]).toEqual({ tracking_token: 'tok-1', pin: '123456', nome: 'Ana' });
    expect(q('conta-pronta').textContent).toMatch(/Conta criada/);
  });

  test('na confirmação, telefone que já tem conta leva para "Já tenho conta"', async () => {
    servidor({ '/public/pontos/conta': () => json({ detail: 'Este telefone já tem conta. Entre com o seu PIN.' }, 409) });
    await comFidelidade(<CriarContaPontos trackingToken="tok-1" cliente={{ customer_name: 'Ana', customer_phone: '16999990000' }} />);
    await act(async () => { digitar('novo-pin', '902146'); digitar('repete-pin', '902146'); });
    await act(async () => { q('criar-conta-botao').click(); });
    await act(async () => { q('conta-entrar').click(); });
    expect(mockNavigate).toHaveBeenCalledWith('/pedir/pontos', { state: { modo: 'entrar' } });
  });

  test('cupom: mostra regra e validade; "Usar" vira "Na sacola" (texto, não só cor)', async () => {
    servidor();
    await comFidelidade(<CuponsPage />);
    expect(q('cupom-EMAUS10').textContent).toMatch(/partir de R\$.40,00.*15\/01\/2027/);
    await act(async () => { q('usar-EMAUS10').click(); });
    expect(q('usar-EMAUS10').textContent).toBe('Na sacola');
    await act(async () => { q('usar-EMAUS10').click(); });
    expect(q('usar-EMAUS10').textContent).toBe('Usar');
  });
});
