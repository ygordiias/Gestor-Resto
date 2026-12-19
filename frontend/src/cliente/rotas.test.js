import { caminhoNovo, loja } from './rotas';

test('a loja fica em /pedir', () => {
  expect(loja()).toBe('/pedir');
  expect(loja('/carrinho')).toBe('/pedir/carrinho');
});

test('links antigos /cliente levam ao mesmo lugar em /pedir', () => {
  expect(caminhoNovo('/cliente')).toBe('/pedir');
  expect(caminhoNovo('/cliente/')).toBe('/pedir/');
  expect(caminhoNovo('/cliente/acompanhar/tok-1', '?x=1', '#topo')).toBe('/pedir/acompanhar/tok-1?x=1#topo');
  expect(caminhoNovo('/cliente/confirmacao/abc')).toBe('/pedir/confirmacao/abc');
});
