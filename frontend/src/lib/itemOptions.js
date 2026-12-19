// Escolhas do item do pedido (product_options.py), agrupadas para a cozinha e a impressão.
// Ex.: ["Como você quer?: + batata + refri", "Refrigerante: Coca-Cola lata", "Adicionais: Bacon, Cheddar"]
export function itemOptionLines(item) {
  const groups = [];
  (item?.options || []).forEach((opt) => {
    const name = opt.group_name || '';
    let group = groups.find((g) => g.name === name);
    if (!group) {
      group = { name, options: [] };
      groups.push(group);
    }
    group.options.push(opt.name);
  });
  return groups.map((g) => (g.name ? `${g.name}: ${g.options.join(', ')}` : g.options.join(', ')));
}
