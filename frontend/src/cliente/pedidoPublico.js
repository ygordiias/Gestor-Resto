const API = process.env.REACT_APP_BACKEND_URL;

// Mensagem para link antigo (código sequencial) ou inválido: o servidor não diz se o pedido existe.
export const PEDIDO_NAO_ENCONTRADO = 'Peça o link do seu pedido pelo WhatsApp.';

// Busca o pedido pelo código secreto do link. Devolve { order } ou { notFound: true };
// outros erros (rede, limite de tentativas) lançam exceção.
export async function fetchPedido(codigo) {
  const res = await fetch(`${API}/api/public/pedido/${encodeURIComponent(codigo)}`);
  if (res.status === 404) return { notFound: true };
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return { order: await res.json() };
}

// Status sempre escrito em português (nunca o código interno nem só a cor).
const STATUS_LABELS = {
  pending: 'Recebido', preparing: 'Preparando', ready: 'Pronto', delivered: 'Entregue', cancelled: 'Cancelado',
};
export const statusLabel = (status) => STATUS_LABELS[status] || 'Recebido';
