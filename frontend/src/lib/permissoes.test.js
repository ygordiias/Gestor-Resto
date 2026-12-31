import { menuDe, podeAbrir, tem, telaInicial, telaDoCaminho, cargo } from './permissoes';

const garcom = { role: 'waiter', codigos: ['mesas', 'reservas', 'tarefas', 'fichas'] };
const joao = { role: 'waiter', codigos: ['mesas', 'reservas', 'tarefas', 'fichas', 'caixa'] };
const caixa = {
  role: 'cashier',
  codigos: ['mesas', 'reservas', 'caixa', 'pedidos_online', 'entrega_ligar', 'notas', 'atendimento', 'tarefas', 'fichas'],
};
const caixaSemCaixa = { role: 'cashier', codigos: ['mesas', 'reservas'] };
const superadmin = { role: 'superadmin', codigos: [] };
const tablet = { role: 'kitchen', is_device: true, codigos: ['churrasqueira', 'cozinha'] };

test('tem: qualquer um dos códigos; superadmin tudo', () => {
  expect(tem(garcom, 'caixa')).toBe(false);
  expect(tem(joao, 'caixa')).toBe(true);
  expect(tem(garcom, 'caixa', 'mesas')).toBe(true);
  expect(tem(superadmin, 'financeiro')).toBe(true);
  expect(tem(null, 'mesas')).toBe(false);
  expect(tem({ role: 'waiter' }, 'mesas')).toBe(false); // sem codigos do servidor: nada
});

test('menu segue os códigos, com a tela de entrada no topo', () => {
  expect(menuDe(garcom).map((t) => t.nome)).toEqual(['Mesas', 'Reservas', 'Tarefas', 'Fichas Tecnicas']);
  expect(menuDe(joao).map((t) => t.nome)).toEqual(['Mesas', 'Reservas', 'Caixa', 'Histórico de pedidos', 'Tarefas', 'Fichas Tecnicas']);
  const nomes = menuDe(caixa).map((t) => t.nome);
  expect(nomes[0]).toBe('Caixa');
  expect(nomes).toEqual(expect.arrayContaining(['Notas Fiscais', 'Histórico de Notas', 'Atendimento WhatsApp']));
  expect(menuDe(superadmin).map((t) => t.nome)).toContain('Configurações');
  expect(menuDe(tablet).map((t) => [t.id, t.nome, t.rotas[0]])).toEqual([
    ['cozinha', 'Cozinha', '/kds/kitchen'], ['churrasqueira', 'Churrasqueira', '/kds/grill']]);
});

test('tela inicial pelo modelo, ou a primeira que sobrou', () => {
  expect(telaInicial(garcom)).toBe('/tables');
  expect(telaInicial(caixa)).toBe('/cashier');
  expect(telaInicial(caixaSemCaixa)).toBe('/tables');
  expect(telaInicial({ role: 'waiter', codigos: [] })).toBe('/sem-acesso');
  expect(telaInicial(tablet)).toBe('/kds/kitchen');
  expect(telaInicial(null)).toBe('/login');
});

test('podeAbrir confere os endereços com parâmetro', () => {
  expect(podeAbrir(garcom, '/order/m1')).toBe(true);
  expect(podeAbrir(garcom, '/technical-sheets/abc')).toBe(true);
  expect(podeAbrir(garcom, '/technical-sheets/abc/edit')).toBe(false);
  expect(podeAbrir(garcom, '/cashier')).toBe(false);
  expect(podeAbrir(tablet, '/tasks')).toBe(false);
  // Aparelho fixo: só os endereços /kds/* do setor dele.
  expect(podeAbrir(tablet, '/kds/kitchen')).toBe(true);
  expect(podeAbrir(tablet, '/kds/grill')).toBe(true);
  expect(podeAbrir(tablet, '/kds/bar')).toBe(false);
  expect(podeAbrir(tablet, '/kitchen')).toBe(false);
  // Pessoa abre /kds/* pelo código da tela.
  expect(podeAbrir(superadmin, '/kds/bar')).toBe(true);
  expect(podeAbrir({ role: 'grill', codigos: ['churrasqueira'] }, '/kds/grill')).toBe(true);
  expect(podeAbrir(garcom, '/kds/kitchen')).toBe(false);
  expect(telaDoCaminho('/inexistente')).toBeNull();
});

test('cargo é separado dos códigos', () => {
  expect(cargo({ role: 'admin' })).toBe('admin');
  expect(cargo(joao)).toBe('equipe');
});

describe('tela de usuário (caixas de marcar)', () => {
  const { origem, marcado, alternar, resumoDaConta, mudancas } = require('./permissoes');
  const CAT = {
    modelos: [{ modelo: 'waiter', codigos: ['fichas', 'mesas', 'reservas', 'tarefas'] }],
    codigos: [{ codigo: 'caixa', nome: 'Caixa' }, { codigo: 'fichas', nome: 'Fichas técnicas' }, { codigo: 'mesas', nome: 'Mesas' }],
  };
  const joao = { role: 'waiter', liberados: [], retirados: [] };

  test('marcar código fora do modelo libera; desmarcar volta', () => {
    const f = alternar(CAT, joao, 'caixa');
    expect(f.liberados).toEqual(['caixa']);
    expect(origem(CAT, f, 'caixa')).toBe('liberado');
    expect(marcado(CAT, f, 'caixa')).toBe(true);
    expect(alternar(CAT, f, 'caixa').liberados).toEqual([]);
  });

  test('desmarcar código do modelo retira; o modelo não muda', () => {
    const f = alternar(CAT, joao, 'fichas');
    expect(f).toEqual({ role: 'waiter', liberados: [], retirados: ['fichas'] });
    expect(marcado(CAT, f, 'fichas')).toBe(false);
    expect(origem(CAT, f, 'mesas')).toBe('modelo');
  });

  test('superadmin tem tudo marcado', () => {
    expect(marcado(CAT, { role: 'superadmin' }, 'caixa')).toBe(true);
  });

  test('cartão e histórico em palavras', () => {
    expect(resumoDaConta(CAT, { role: 'waiter', liberados: ['caixa'], retirados: ['fichas'] }))
      .toBe('Garçom + Caixa − Fichas técnicas');
    expect(mudancas(CAT, { role: 'waiter', codigos: ['mesas', 'fichas'] }, { role: 'waiter', codigos: ['mesas', 'caixa'] }))
      .toEqual(['Ganhou: Caixa', 'Perdeu: Fichas técnicas']);
    expect(mudancas(CAT, null, { role: 'waiter', codigos: ['mesas'] })).toEqual(['Conta criada como Garçom']);
  });
});
