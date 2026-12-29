// Link de acompanhar do pedido do site: usa o código secreto (tracking_token), nunca o EM-0001.
// Sempre no domínio do cliente, mesmo quando a equipe copia pelo Gestor.
import { URL_DA_LOJA } from './enderecoDaLoja';

export function trackingLinkFromToken(token, origin = URL_DA_LOJA) {
  if (!token) return null;
  return `${origin}/pedir/acompanhar/${encodeURIComponent(token)}`;
}

// Link de um pedido visto pela equipe: só pedido do site com código secreto.
export function siteTrackingLink(order, origin = URL_DA_LOJA) {
  if (!order || order.origin !== 'web' || !order.tracking_token) return null;
  return trackingLinkFromToken(order.tracking_token, origin);
}

// Mensagem pronta que o cliente manda para o WhatsApp da loja depois de pedir.
export function siteWhatsAppMessage(order, link) {
  if (!order) return '';
  let msg = `Pedido *${order.order_code}*\n\n`;
  (order.items || []).forEach(i => {
    msg += `${i.quantity}x ${i.name}\n`;
  });
  msg += `\nTotal: *R$ ${Number(order.total || 0).toFixed(2).replace('.', ',')}*`;
  if (order.delivery_type) {
    msg += `\nEntrega: ${order.delivery_type === 'delivery' ? 'Delivery' : 'Retirada'}`;
  }
  if (link) msg += `\nAcompanhar: ${link}`;
  return msg;
}
