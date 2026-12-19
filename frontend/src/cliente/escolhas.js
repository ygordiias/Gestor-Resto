// Escolhas do produto no site (o servidor confere tudo de novo e calcula o preço).
// selected = { [groupId]: [optionId, ...] }

export const hasChoices = (product) => (product?.option_groups || []).length > 0;

const chosenIds = (selected) => new Set(Object.values(selected || {}).flat());

// Grupos que aparecem: sem condição, ou cuja opção-condição está escolhida.
export function visibleGroups(groups, selected) {
  const chosen = chosenIds(selected);
  return (groups || []).filter((g) => !g.show_if || chosen.has(g.show_if));
}

// Remove escolhas de grupos que deixaram de aparecer (ex.: trocou "+ batata + refri" por "Só o lanche").
function prune(groups, selected) {
  let current = { ...selected };
  for (;;) {
    const visible = new Set(visibleGroups(groups, current).map((g) => g.id));
    const next = Object.fromEntries(Object.entries(current).filter(([gid]) => visible.has(gid)));
    if (Object.keys(next).length === Object.keys(current).length) return next;
    current = next;
  }
}

// Marca/desmarca. Grupo de 1 escolha troca a opção; de várias, respeita o máximo.
export function toggleOption(groups, selected, group, optionId) {
  const picked = selected[group.id] || [];
  let next;
  if (group.max === 1) {
    next = picked.includes(optionId) && !group.required ? [] : [optionId];
  } else if (picked.includes(optionId)) {
    next = picked.filter((id) => id !== optionId);
  } else if (picked.length < group.max) {
    next = [...picked, optionId];
  } else {
    return selected;
  }
  const updated = { ...selected, [group.id]: next };
  if (!next.length) delete updated[group.id];
  return prune(groups, updated);
}

// Primeiro grupo obrigatório sem escolha (para avisar o cliente), ou null.
export function missingGroup(groups, selected) {
  return visibleGroups(groups, selected).find((g) => g.required && !(selected[g.id] || []).length) || null;
}

export function selectedOptions(groups, selected) {
  return visibleGroups(groups, selected).flatMap((g) =>
    g.options.filter((o) => (selected[g.id] || []).includes(o.id)).map((o) => ({ ...o, group: g.name })));
}

export function unitPrice(product, selected) {
  const extra = selectedOptions(product.option_groups, selected).reduce((s, o) => s + Number(o.price || 0), 0);
  return Math.round((Number(product.price || 0) + extra) * 100) / 100;
}

// Mesma escolha e mesma observação: soma na mesma linha da sacola.
export function lineKey(productId, selected, notes) {
  const parts = Object.keys(selected || {}).sort().map((gid) => `${gid}=${[...selected[gid]].sort().join(',')}`);
  return [productId, parts.join(';'), (notes || '').trim()].join('|');
}

export const money = (v) => `R$ ${Number(v || 0).toFixed(2).replace('.', ',')}`;
