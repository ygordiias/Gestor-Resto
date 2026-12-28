// Escolhas do item do pedido (product_options.py), agrupadas para a cozinha e a impressão.
// Ex.: ["Como você quer?: + batata + refri", "Refrigerante: Coca-Cola lata", "Adicionais: 2x Bacon, Cheddar"]
export function itemOptionLines(item) {
  const groups = new Map();
  (item?.options || []).forEach((opt) => {
    const name = opt.group_name || '';
    if (!groups.has(name)) groups.set(name, new Map());
    const options = groups.get(name);
    options.set(opt.name, (options.get(opt.name) || 0) + 1);
  });
  return [...groups].map(([name, options]) => {
    const text = [...options].map(([option, n]) => (n > 1 ? `${n}x ${option}` : option)).join(', ');
    return name ? `${name}: ${text}` : text;
  });
}

// Bebida do "Transformar em combo" do site (backend/combo.py): "Combo Amós: + Coca-Cola lata".
export function nomeDoItem(item) {
  const nome = item?.product_name || '';
  return item?.combo?.name ? `Combo ${item.combo.name}: + ${nome.trim()}` : nome;
}
