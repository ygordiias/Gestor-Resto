// Conversão do formulário de produto (Cardápio) para o corpo enviado à API.
// Aceita vírgula ou ponto como separador decimal: "38,90" -> 38.9.

export function parseMoney(value) {
  const text = String(value ?? '').trim();
  if (!text) return null;
  if (!/^\d+([.,]\d+)?$/.test(text)) return NaN;
  return Number(text.replace(',', '.'));
}

// Texto do selo do destaque no site (carrossel do topo da loja).
export const SELO_MAX = 20;

// Devolve { data } pronto para salvar, ou { error } com a mensagem do toast.
export function buildProductPayload(form) {
  const price = parseMoney(form.price);
  if (!(price > 0)) {
    return { error: 'Preço de venda inválido (use um valor maior que zero, ex.: 38,90)' };
  }

  const cost = parseMoney(form.cost);
  if (cost !== null && !(cost >= 0)) {
    return { error: 'Custo inválido (use zero ou mais, ex.: 12,50)' };
  }

  const sitePrice = parseMoney(form.site_price);
  if (sitePrice !== null && !(sitePrice > 0)) {
    return { error: 'Preço no site inválido (deixe vazio para usar o preço de venda)' };
  }

  const selo = String(form.site_featured_label ?? '').replace(/\s+/g, ' ').trim();
  if (selo.length > SELO_MAX) {
    return { error: `Texto do selo do destaque: no máximo ${SELO_MAX} letras` };
  }

  return {
    data: {
      ...form,
      price,
      cost: cost ?? 0,
      // Vazio: o site usa o preço de venda (salão) e não inclui acompanhamento.
      site_price: sitePrice,
      site_side_product_id: form.site_side_product_id || null,
      // Só sai da loja quem foi desligado de propósito.
      site_visible: form.site_visible !== false,
      site_featured: form.site_featured === true,
      // Selo só vale com o destaque ligado; vazio, a loja mostra "DESTAQUE".
      site_featured_label: form.site_featured === true ? (selo || null) : null,
      // Pedido do site: caixa, bar ou vazio (automático). Só bebida.
      site_drink_by: form.type === 'drink' ? (form.site_drink_by || null) : null,
    },
  };
}
