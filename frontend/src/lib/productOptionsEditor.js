// Editor de adicionais e escolhas do produto (o servidor valida tudo: product_options.py).

export const newId = () => Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);

export const emptyOption = (extra = {}) => ({
  id: newId(), name: '', price: '', product_id: '', ...extra,
});

export const MAX_PICKS = 20; // igual a product_options.MAX_PICKS

export const DRINK_PRICE = '6,00';

export const emptyGroup = (extra = {}) => ({
  id: newId(), name: '', required: false, max: 1, show_if: null, options: [emptyOption()], ...extra,
});

// Modelo das plataformas (99/iFood): "Como você quer?" + "Refrigerante" (só com "+ batata + refri").
// Os acréscimos ficam em branco para o admin preencher; os refris são escolhidos do cadastro.
export function comboTemplate() {
  const combo = emptyOption({ name: '+ batata + refri' });
  return [
    emptyGroup({
      name: 'Como você quer?', required: true, max: 1,
      options: [
        emptyOption({ name: 'Só o lanche', price: '0' }),
        emptyOption({ name: '+ batata' }),
        combo,
      ],
    }),
    emptyGroup({ name: 'Refrigerante', required: true, max: 1, show_if: combo.id, options: [] }),
  ];
}

// Modelo do site: o lanche já vem com batata; um grupo opcional "Quer bebida?" com as bebidas
// do cadastro a R$ 6,00 (o admin apaga as que não são refrigerante e ajusta os valores).
export function drinkTemplate(drinks = []) {
  return [emptyGroup({
    name: 'Quer bebida?', required: false, max: 1,
    options: drinks.map((d) => emptyOption({ name: d.name, price: DRINK_PRICE, product_id: d.id })),
  })];
}

// Acréscimo sugerido para a próxima bebida do grupo: o da última bebida já ligada (senão 0).
export function nextDrinkPrice(group) {
  const linked = (group?.options || []).filter((o) => o.product_id);
  return linked.length ? linked[linked.length - 1].price : '0';
}

// Cópia das escolhas de outro produto, para o formulário (preço como texto).
export function fromSaved(groups) {
  return (groups || []).map((g) => ({
    id: g.id, name: g.name || '', required: !!g.required, min: g.min || 1, max: g.max || 1, show_if: g.show_if || null,
    options: (g.options || []).map((o) => ({
      id: o.id, name: o.name || '', price: o.price == null ? '' : Number(o.price).toFixed(2).replace('.', ','),
      product_id: o.product_id || '',
    })),
  }));
}

export function toPayload(groups) {
  return groups.map((g) => ({
    id: g.id, name: g.name.trim(), required: !!g.required,
    ...(g.required && Number(g.min) > 1 ? { min: Number(g.min) } : {}), // sem min: obrigatório = 1
    max: Number(g.max) || 1, show_if: g.show_if || null,
    options: g.options.map((o) => ({
      id: o.id, name: o.name.trim(), price: String(o.price).trim(),
      product_id: o.product_id || null,
    })),
  }));
}

// Opções dos grupos anteriores, para "Aparece só quando escolher".
export function triggerChoices(groups, index) {
  return groups.slice(0, index).flatMap((g) =>
    g.options.filter((o) => o.name.trim()).map((o) => ({ id: o.id, label: `${g.name || 'Grupo'} › ${o.name}` })));
}

// Ao apagar um grupo ou opção, quem dependia dele volta a aparecer sempre.
export function dropTriggers(groups) {
  const ids = new Set(groups.flatMap((g) => g.options.map((o) => o.id)));
  return groups.map((g) => (g.show_if && !ids.has(g.show_if) ? { ...g, show_if: null } : g));
}

export function summary(groups) {
  if (!groups?.length) return 'Sem escolhas';
  return groups.map((g) => g.name).join(' · ');
}
