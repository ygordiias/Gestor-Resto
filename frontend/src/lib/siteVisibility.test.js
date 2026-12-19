import { ehAdicional, filtrarNaLoja, textoDaLoja } from './siteVisibility';

const PRODUTOS = [{ id: 'davi' }, { id: 'bacon' }, { id: 'novo' }];
const VIS = { davi: { visible: true, reason: null }, bacon: { visible: false, reason: 'adicional', used_in: ['Davi'] } };

test('filtro mostra só o que aparece na loja', () => {
  expect(filtrarNaLoja(PRODUTOS, VIS, true).map(p => p.id)).toEqual(['davi']);
  expect(filtrarNaLoja(PRODUTOS, VIS, false)).toBe(PRODUTOS);
  expect(filtrarNaLoja(PRODUTOS, null, true)).toBe(PRODUTOS); // sem resposta do servidor, não esconde nada
});

test('texto diz por que não aparece', () => {
  expect(textoDaLoja(VIS.davi)).toBe('Aparece na loja online');
  expect(textoDaLoja(VIS.bacon)).toBe('Só dentro do lanche (escolha de Davi)');
  expect(textoDaLoja({ reason: 'adicional', used_in: ['A', 'B', 'C', 'D'] })).toContain('A, B e mais 2');
  expect(textoDaLoja({ reason: 'desligado' })).toBe('Fora da loja online');
  expect(textoDaLoja({ reason: 'sem_opcao' })).toMatch(/escolha obrigatória/);
  expect(textoDaLoja(undefined)).toBe('');
});

test('adicional é por escolha ou por categoria', () => {
  expect([VIS.bacon, { reason: 'categoria_adicionais' }, VIS.davi, undefined].map(ehAdicional)).toEqual([true, true, false, false]);
});
