import { menuDe, podeAbrir, tem, telaInicial, telaDoCaminho, cargo } from './permissoes';

const garcom = { role: 'waiter', codigos: ['mesas', 'reservas', 'tarefas', 'fichas'] };
const joao = { role: 'waiter', codigos: ['mesas', 'reservas', 'tarefas', 'fichas', 'caixa'] };
const caixa = {
  role: 'cashier',
  codigos: ['mesas', 'reservas', 'caixa', 'pedidos_online', 'entrega_ligar', 'notas', 'atendimento', 'tarefas', 'fichas'],
};
const caixaSemCaixa = { role: 'cashier', codigos: ['mesas', 'reservas'] };
const superadmin = { role: 'superadmin', codigos: [] };
const tablet = { role: 'kitchen', is_device: true, codigos: ['cozinha'] };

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
  expect(menuDe(joao).map((t) => t.nome)).toEqual(['Mesas', 'Reservas', 'Caixa', 'Tarefas', 'Fichas Tecnicas']);
  const nomes = menuDe(caixa).map((t) => t.nome);
  expect(nomes[0]).toBe('Caixa');
  expect(nomes).toEqual(expect.arrayContaining(['Notas Fiscais', 'Histórico de Notas', 'Atendimento WhatsApp']));
  expect(menuDe(superadmin).map((t) => t.nome)).toContain('Configurações');
  expect(menuDe(tablet).map((t) => t.nome)).toEqual(['Cozinha']);
});

test('tela inicial pelo modelo, ou a primeira que sobrou', () => {
  expect(telaInicial(garcom)).toBe('/tables');
  expect(telaInicial(caixa)).toBe('/cashier');
  expect(telaInicial(caixaSemCaixa)).toBe('/tables');
  expect(telaInicial({ role: 'waiter', codigos: [] })).toBe('/sem-acesso');
  expect(telaInicial(tablet)).toBe('/kitchen');
  expect(telaInicial(null)).toBe('/login');
});

test('podeAbrir confere os endereços com parâmetro', () => {
  expect(podeAbrir(garcom, '/order/m1')).toBe(true);
  expect(podeAbrir(garcom, '/technical-sheets/abc')).toBe(true);
  expect(podeAbrir(garcom, '/technical-sheets/abc/edit')).toBe(false);
  expect(podeAbrir(garcom, '/cashier')).toBe(false);
  expect(podeAbrir(tablet, '/tasks')).toBe(false);
  expect(telaDoCaminho('/inexistente')).toBeNull();
});

test('cargo é separado dos códigos', () => {
  expect(cargo({ role: 'admin' })).toBe('admin');
  expect(cargo(joao)).toBe('equipe');
});
