import { changeFor, evaluate, splitParts } from './cashierTools';

test('divide em partes iguais com o centavo que sobra na 1ª parte', () => {
  expect(splitParts(10001, 3)).toEqual([3335, 3333, 3333]);
  expect(splitParts(1000, 3)).toEqual([334, 333, 333]);
  expect(splitParts(1000, 4)).toEqual([250, 250, 250, 250]);
  expect(splitParts(2, 2)).toEqual([1, 1]);
  for (const [t, n] of [[10001, 3], [12345, 7], [99, 2]]) {
    expect(splitParts(t, n).reduce((a, b) => a + b, 0)).toBe(t);
  }
  expect(splitParts(1, 2)).toEqual([]);
  expect(splitParts(1000, 1)).toEqual([]);
  expect(splitParts(1000, 51)).toEqual([]);
});

test('troco do dinheiro recebido', () => {
  expect(changeFor(50, 43.2)).toBe(6.8);
  expect(changeFor('100', '33.35')).toBe(66.65);
  expect(changeFor(43.2, 43.2)).toBe(0);
  expect(changeFor(40, 43.2)).toBeNull();
  expect(changeFor('', 10)).toBeNull();
});

test('calculadora sem eval', () => {
  expect(evaluate('12,5 + 3 × 2')).toBe(18.5);
  expect(evaluate('(10 + 5) ÷ 3')).toBe(5);
  expect(evaluate('100 - 33,35 - 33,33')).toBe(33.32);
  expect(evaluate('0.1+0.2')).toBe(0.3);
  expect(evaluate('-5 * -2')).toBe(10);
  expect(evaluate('2x3')).toBe(6);
  expect(evaluate('1/0')).toBeNull();
  expect(evaluate('alert(1)')).toBeNull();
  expect(evaluate('2+')).toBeNull();
  expect(evaluate('(2')).toBeNull();
  expect(evaluate('')).toBeNull();
});
