// Identificação do pedido nas telas (KDS, Caixa, avisos). Regra única:
//
// - Mesa/comanda, balcão e site: o Nº do Gestor ("Nº 152") é o número grande.
//   Embaixo: "Mesa 5 · COMANDA 210" (ou "Balcão"); site mostra também "EM-0001".
// - Plataforma (NostFood, iFood e 99, inclusive lançados à mão no caixa): o
//   número que a equipe confere no tablet é o grande: o código curto
//   ("99 #252001") quando existe; senão o número completo. O número completo
//   (external_order_number) aparece menor embaixo quando difere do curto, e o
//   "Nº 152" do Gestor vem depois, também menor.
// - Pedido aberto antes do Nº existir: "#" + 6 primeiros caracteres do id.
//   O cabeçalho nunca fica sem número.

const PLATFORM_LABEL = { '99food': '99', ifood: 'iFood', nostfood: 'NostFood' };

export function gestorNumber(order) {
  if (order?.order_number != null && order.order_number !== '') return `Nº ${order.order_number}`;
  const id = String(order?.id || '').replace(/-/g, '');
  return id ? `#${id.slice(0, 6).toUpperCase()}` : 'Nº ?';
}

function platformOf(order) {
  const origin = (order?.external_origin_platform || '').toLowerCase();
  if (origin) return origin;
  if (order?.external_source === 'nostfood') return 'nostfood';
  return (order?.platform || '').toLowerCase();
}

export function isPlatformOrder(order) {
  if (!order) return false;
  if (order.external_source === 'nostfood') return true;
  return ['ifood', '99food'].includes((order.platform || '').toLowerCase());
}

export function placeLabel(order) {
  if (!order) return '';
  const parts = [];
  if (order.table_number != null) parts.push(`Mesa ${order.table_number}`);
  if (order.tab_number != null) parts.push(`COMANDA ${order.tab_number}`);
  if (parts.length) return parts.join(' · ');
  const type = (order.delivery_type || '').toLowerCase();
  if (type === 'delivery') return 'Delivery';
  if (['pickup', 'retirada'].includes(type)) return 'Retirada';
  return 'Balcão';
}

// { primary, fullNumber, gestor, place, siteCode, reference, customer }
export function orderIdentity(order) {
  const o = order || {};
  const gestor = gestorNumber(o);
  const place = placeLabel(o);
  const customer = o.customer_name || null;
  if (isPlatformOrder(o)) {
    const label = PLATFORM_LABEL[platformOf(o)] || 'Online';
    const code = o.external_display_code ? String(o.external_display_code) : '';
    const full = o.external_order_number ? String(o.external_order_number) : '';
    const shown = code || full;
    return {
      platform: true,
      primary: shown ? `${label} #${shown}` : gestor,
      fullNumber: code && full && full !== code ? full : null,
      gestor: shown ? gestor : null, // já é o grande quando não há número da plataforma
      place,
      siteCode: null,
      reference: null,
      customer,
    };
  }
  return {
    platform: false,
    primary: gestor,
    fullNumber: null,
    gestor: null,
    place,
    siteCode: o.order_code || null,
    // Balcão lançado no caixa com uma referência digitada (ex.: "B1").
    reference: !o.order_code && o.external_order_number ? String(o.external_order_number) : null,
    customer,
  };
}

// Uma linha, para avisos, buscas e impressão: "99 #252001 · Nº 152" / "Nº 152 · Mesa 5 · COMANDA 210".
export function orderTitle(order) {
  const id = orderIdentity(order);
  const parts = [id.primary];
  if (id.gestor) parts.push(id.gestor);
  if (!id.platform && id.place) parts.push(id.place);
  if (id.siteCode) parts.push(id.siteCode);
  return parts.join(' · ');
}
