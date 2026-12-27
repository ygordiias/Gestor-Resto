import { faixaDePontos, montarCupom, montarRecompensa, situacaoCupom } from './fidelidade';

test('faixas nas bordas', () => {
  expect([9, 10, 50, 51, 100, 101, 200, 201, 300, 301, 400, 401, 500, 501].map(faixaDePontos)).toEqual([
    null, 'Até 50 pontos', 'Até 50 pontos', '51 a 100 pontos', '51 a 100 pontos', '101 a 200 pontos', '101 a 200 pontos',
    '201 a 300 pontos', '201 a 300 pontos', '301 a 400 pontos', '301 a 400 pontos', '401 a 500 pontos', '401 a 500 pontos', null]);
  expect(faixaDePontos('')).toBeNull();
});

test('situação do cupom', () => {
  const c = { ativo: true, inicio: '2026-12-25', fim: '2026-12-31', limite_total: 10, usos: 2 };
  const em = (extra, hoje = '2026-12-26') => situacaoCupom({ ...c, ...extra }, hoje);
  expect(em({})).toBe('Valendo');
  expect(em({}, '2026-12-31')).toBe('Valendo');
  expect(em({}, '2027-01-01')).toBe('Vencido');
  expect(em({}, '2026-12-24')).toBe('Agendado');
  expect(em({ usos: 10 })).toBe('Esgotado');
  expect(em({ ativo: false })).toBe('Desligado');
});

test('cupom: monta para a API e recusa o que o servidor recusaria', () => {
  const f = { codigo: 'natal10', titulo: 'Natal', percentual: '10', minimo: '50,00', inicio: '2026-12-25', fim: '2026-12-31', limite_total: '', ativo: false };
  expect(montarCupom(f).data).toEqual({ ...f, codigo: 'NATAL10', percentual: 10, minimo: 50, limite_total: null });
  for (const ruim of [{ codigo: 'A B' }, { codigo: 'ÉÉÉ' }, { percentual: '91' }, { percentual: '10,5' }, { fim: '2026-12-24' }, { minimo: 'x' }, { limite_total: '0' }, { titulo: ' ' }]) {
    expect(montarCupom({ ...f, ...ruim }).error).toBeTruthy();
  }
});

test('recompensa: 10 a 500 pontos, dinheiro vazio é grátis', () => {
  const f = { product_id: 'p', pontos: '120', dinheiro: '20,00', ativo: false };
  expect(montarRecompensa(f).data).toEqual({ product_id: 'p', pontos: 120, dinheiro: 20, ativo: false });
  expect(montarRecompensa({ ...f, dinheiro: '' }).data.dinheiro).toBe(0);
  for (const ruim of [{ pontos: '9' }, { pontos: '501' }, { product_id: '' }, { dinheiro: '-1' }]) expect(montarRecompensa({ ...f, ...ruim }).error).toBeTruthy();
});
