import { esquecerPedidos, guardarPedido, lerPedidos, marcarFim } from './pedidosDoAparelho';

const HORA = 3600000;
beforeEach(() => window.localStorage.clear());
const codigos = (agora) => lerPedidos(agora).map(p => p.codigo);

test('guarda no máximo os 3 mais recentes, sem repetir', () => {
  const t = Date.now();
  ['A', 'B', 'C', 'D', 'D'].forEach((c, i) => guardarPedido({ token: `t${c}`, codigo: c }, t + i));
  expect(codigos(t + 10)).toEqual(['D', 'C', 'B']);
});

test('qualquer pedido some em 24 h; entregue ou cancelado, 2 h depois do fim', () => {
  const t = Date.now();
  guardarPedido({ token: 'a', codigo: 'A' }, t);
  guardarPedido({ token: 'b', codigo: 'B' }, t);
  marcarFim('a', t + HORA);
  marcarFim('a', t + 9 * HORA); // só a primeira hora do fim vale
  expect(codigos(t + 2.9 * HORA)).toEqual(['B', 'A']);
  expect(codigos(t + 3 * HORA)).toEqual(['B']);
  expect(codigos(t + 24 * HORA)).toEqual([]);
});

test('valor estragado ou navegador sem armazenamento não quebra', () => {
  window.localStorage.setItem('emaus.pedidos.v1', '{ruim');
  expect(lerPedidos()).toEqual([]);
  const espia = jest.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('cheio'); });
  expect(() => guardarPedido({ token: 'a', codigo: 'A' })).not.toThrow();
  espia.mockRestore();
  const ler = jest.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('bloqueado'); });
  expect(lerPedidos()).toEqual([]);
  ler.mockRestore();
  expect(() => esquecerPedidos()).not.toThrow();
});
