import { comboTemplate, drinkTemplate, nextDrinkPrice, dropTriggers, fromSaved, toPayload, triggerChoices, summary } from './productOptionsEditor';

test('modelo do combo: refri só aparece com "+ batata + refri" e as batatas marcam "inclui batata"', () => {
  const [como, refri] = comboTemplate();
  expect(como.name).toBe('Como você quer?');
  expect(como.options.map((o) => [o.name, o.price])).toEqual([
    ['Só o lanche', '0'], ['+ batata', ''], ['+ batata + refri', '']]);
  expect(refri.show_if).toBe(como.options[2].id);
  expect(refri.required).toBe(true);
});

test('ida e volta do formulário: preço com vírgula e produto vazio vira null', () => {
  const saved = [{ id: 'g', name: 'Adicionais', required: false, max: 2, show_if: null,
    options: [{ id: 'o', name: 'Bacon', price: 4.5, product_id: null}] }];
  const form = fromSaved(saved);
  expect(form[0].options[0].price).toBe('4,50');
  expect(toPayload(form)).toEqual([{ id: 'g', name: 'Adicionais', required: false, max: 2, show_if: null,
    options: [{ id: 'o', name: 'Bacon', price: '4,50', product_id: null}] }]);
});

test('"Aparece só com" lista as opções dos grupos anteriores; apagar a opção solta o grupo', () => {
  const groups = comboTemplate();
  expect(triggerChoices(groups, 1).map((t) => t.label)).toContain('Como você quer? › + batata + refri');
  expect(triggerChoices(groups, 0)).toEqual([]);
  const semCombo = [{ ...groups[0], options: groups[0].options.slice(0, 2) }, groups[1]];
  expect(dropTriggers(semCombo)[1].show_if).toBeNull();
});

test('resumo no cartão do produto', () => {
  expect(summary([])).toBe('Sem escolhas');
  expect(summary(comboTemplate())).toBe('Como você quer? · Refrigerante');
});

test('modelo "Lanche com batata": "Quer bebida?" opcional com as bebidas a R$ 6,00', () => {
  const [beb] = drinkTemplate([{ id: 'p-coca', name: 'Coca-Cola lata' }]);
  expect([beb.name, beb.required, beb.max]).toEqual(['Quer bebida?', false, 1]);
  expect(beb.options.map((o) => [o.name, o.price, o.product_id])).toEqual([['Coca-Cola lata', '6,00', 'p-coca']]);
  expect(nextDrinkPrice(beb)).toBe('6,00');
  expect(nextDrinkPrice({ options: [] })).toBe('0');
});
