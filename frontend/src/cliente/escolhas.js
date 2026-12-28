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

// Quantas vezes a opção foi escolhida ("2x Bacon" = o id aparece duas vezes).
export const contar = (selected, group, optionId) => (selected[group.id] || []).filter((id) => id === optionId).length;

// Botões + e − dos adicionais: respeita o máximo do grupo.
export function mudarQuantidade(groups, selected, group, optionId, delta) {
  const picked = [...(selected[group.id] || [])];
  if (delta > 0) {
    if (picked.length >= group.max) return selected;
    picked.push(optionId);
  } else {
    const i = picked.lastIndexOf(optionId);
    if (i < 0) return selected;
    picked.splice(i, 1);
  }
  const updated = { ...selected, [group.id]: picked };
  if (!picked.length) delete updated[group.id];
  return prune(groups, updated);
}

const minimo = (g) => (g.required ? Math.max(1, g.min || 1) : 0);

// "Escolha 1", "Escolha de 2 a 3", "Até 5".
export function regraDoGrupo(g) {
  const min = minimo(g);
  if (min === g.max) return `Escolha ${g.max}`;
  return min ? `Escolha de ${min} a ${g.max}` : `Até ${g.max}`;
}

// Primeiro grupo obrigatório que ainda não chegou ao mínimo, ou null.
export function missingGroup(groups, selected) {
  return visibleGroups(groups, selected).find((g) => (selected[g.id] || []).length < minimo(g)) || null;
}

// Uma entrada por opção, com a quantidade.
export function selectedOptions(groups, selected) {
  return visibleGroups(groups, selected).flatMap((g) =>
    g.options.map((o) => ({ ...o, group: g.name, quantity: contar(selected, g, o.id) })).filter((o) => o.quantity));
}

export const nomeComQuantidade = (o) => (o.quantity > 1 ? `${o.quantity}x ${o.name}` : o.name);

export function unitPrice(product, selected) {
  const extra = selectedOptions(product.option_groups, selected).reduce((s, o) => s + Number(o.price || 0) * o.quantity, 0);
  return Math.round((Number(product.price || 0) + extra) * 100) / 100;
}

// Mesma escolha, mesma bebida do combo e mesma observação: soma na mesma linha da sacola.
export function lineKey(productId, selected, notes, combo = null) {
  const parts = Object.keys(selected || {}).sort().map((gid) => `${gid}=${[...selected[gid]].sort().join(',')}`);
  return [productId, parts.join(';'), (notes || '').trim(), ...(combo ? [`combo=${combo.id}`] : [])].join('|');
}

// "Transformar em combo": a bebida é uma linha própria, ligada ao lanche ("Combo Amós: + Coca-Cola lata").
export const nomeDoCombo = (lanche, combo) => `Combo ${lanche.trim()}: + ${combo.name}`;
export const descontoDoCombo = (combo) => Math.max(0, Math.round((combo.menu_price - combo.price) * 100) / 100);
// Unidade da linha: o lanche mais a bebida do combo.
export const precoComCombo = (preco, combo) => Math.round((Number(preco || 0) + Number(combo?.price || 0)) * 100) / 100;

export const money = (v) => `R$ ${Number(v || 0).toFixed(2).replace('.', ',')}`;
