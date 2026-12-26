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
  pending: 'Recebido', preparing: 'Em preparo', ready: 'Pronto', out_for_delivery: 'Saiu para entrega',
  delivered: 'Entregue', cancelled: 'Cancelado',
};
export const statusLabel = (status) => STATUS_LABELS[status] || 'Recebido';

// Etapas na ordem. Só a entrega tem "Saiu para entrega"; na retirada, "Pronto para retirar".
export function etapasDoPedido(order) {
  const entrega = order?.delivery_type === 'delivery';
  return [
    { id: 'pending', nome: 'Recebido' },
    { id: 'preparing', nome: 'Em preparo' },
    { id: 'ready', nome: entrega ? 'Pronto' : 'Pronto para retirar' },
    ...(entrega ? [{ id: 'out_for_delivery', nome: 'Saiu para entrega' }] : []),
    { id: 'delivered', nome: 'Entregue' },
  ];
}

// Frase da etapa atual, para o cliente saber o que fazer.
export function statusTexto(order) {
  const entrega = order?.delivery_type === 'delivery';
  switch (order?.status) {
    case 'preparing': return 'A cozinha está preparando seu pedido.';
    case 'ready': return entrega ? 'Seu pedido está pronto e vai sair para a entrega.' : 'Pode vir buscar no balcão!';
    case 'out_for_delivery': return 'Seu pedido está a caminho.';
    case 'delivered': return 'Bom apetite! Obrigado pelo pedido.';
    case 'cancelled': return 'Este pedido foi cancelado. Qualquer dúvida, fale com a loja.';
    default: return 'Seu pedido chegou e está na fila da cozinha.';
  }
}
