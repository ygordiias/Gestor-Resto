import { ehAdicional, textoDaLoja } from './siteVisibility';

const VIS = { davi: { visible: true, reason: null }, bacon: { visible: false, reason: 'adicional', used_in: ['Davi'] } };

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
