// Histórico de pedidos: textos e links da tela (os dados vêm prontos de backend/historico_pedidos.py).
import { CIDADE } from '../cliente/viaCep';
import { PAGAMENTO } from './siteOrderInfo';

const FUSO = 'America/Sao_Paulo';

// "30/12 21:43", no horário da loja.
export function dataHora(iso) {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return '';
  return d.toLocaleString('pt-BR', { timeZone: FUSO, day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }).replace(',', '');
}

// Google Maps com rua, número e bairro. Sem complemento: "apto 3" atrapalha a busca. null sem rua.
export function linkDoMapa(address) {
  if (!address?.street) return null;
  const cidade = address.city || `${CIDADE} - SP`;
  const texto = [address.street, address.neighborhood, cidade].filter(Boolean).join(', ');
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(texto)}`;
}

export function linkDeLigar(telefone) {
  const d = String(telefone || '').replace(/\D/g, '');
  if (d.length < 8) return null;
  return `tel:${d.length === 10 || d.length === 11 ? `+55${d}` : d}`;
}

export const nomeDaForma = (metodo) => PAGAMENTO[metodo] || metodo || 'Não informada';

const PASSOS = { created: 'Pedido feito', out: 'Saiu para entrega', closed: 'Fechado', cancelled: 'Cancelado', not_received: 'Não recebido' };
export const nomeDoPasso = (passo) => PASSOS[passo] || passo;

export function situacao(o) {
  if (o.status === 'cancelled') return 'CANCELADO';
  if (o.payment_status === 'not_received') return 'NÃO RECEBIDO';
  return o.is_comp ? 'CORTESIA' : null;
}

// Item que saiu sem a cozinha marcar "pronto". Vale também para os pedidos de antes do campo
// status_before_close, que ficaram "em preparo" para sempre.
export function semProntoDaCozinha(order, item) {
  if (order.status === 'cancelled' || item.status === 'cancelled') return false;
  return ['pending', 'preparing'].includes(item.status_before_close || item.status);
}
