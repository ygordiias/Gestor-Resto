import { filtrarProdutos, normalizar } from './busca';

const produtos = [
  { id: 1, name: 'Sansão', description: 'Dois hambúrgueres', category_id: 'lanches' },
  { id: 2, name: 'Batata frita', description: '', category_id: 'porcoes' },
  { id: 3, name: 'Guaraná', category_id: 'bebidas' },
];
const ids = (lista) => lista.map(p => p.id);

test('normalizar tira acentos e maiúsculas', () => {
  expect(normalizar('  Sansão ÉPICO ')).toBe('sansao epico');
  expect(normalizar(undefined)).toBe('');
});

test('busca ignora acentos nos dois sentidos e procura na descrição', () => {
  expect(ids(filtrarProdutos(produtos, { busca: 'sansao' }))).toEqual([1]);
  expect(ids(filtrarProdutos(produtos, { busca: 'GUARANÁ' }))).toEqual([3]);
  expect(ids(filtrarProdutos(produtos, { busca: 'hamburguer' }))).toEqual([1]);
});

test('categoria e busca juntas; sem filtro mostra tudo', () => {
  expect(ids(filtrarProdutos(produtos, { categoria: 'porcoes', busca: 'bat' }))).toEqual([2]);
  expect(ids(filtrarProdutos(produtos, { categoria: 'porcoes', busca: 'sansao' }))).toEqual([]);
  expect(ids(filtrarProdutos(produtos))).toEqual([1, 2, 3]);
});
