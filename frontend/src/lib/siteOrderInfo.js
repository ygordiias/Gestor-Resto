// Entrega, pagamento e troco do pedido feito no site: as mesmas linhas no caixa e na comanda impressa.
import { formatarTelefone } from './telefone';

export const PAGAMENTO = { pix: 'Pix', card: 'Cartão', cash: 'Dinheiro', credit: 'Crédito', debit: 'Débito', voucher: 'Voucher', pix_online: 'Pix online' };
const reais = (v) => `R$ ${Number(v).toFixed(2).replace('.', ',')}`;

export function siteOrderLines(order) {
  if (order?.origin !== 'web') return [];
  const entrega = order.delivery_type === 'delivery';
  const lines = [entrega ? 'ENTREGA' : 'RETIRADA NO BALCÃO'];
  if (order.customer_name) lines.push(`Cliente: ${order.customer_name}`);
  if (order.customer_phone) lines.push(`Telefone: ${formatarTelefone(order.customer_phone)}`);
  if (entrega && order.address) lines.push(`Endereço: ${order.address}`);
  if (entrega && order.delivery_zone?.name) lines.push(`Bairro: ${order.delivery_zone.name}`);
  // O aviso de cobrança pronto vem do servidor (backend/cobranca.py). Sem ele (servidor antigo), as linhas de antes.
  if (order.pick_drinks) lines.push(order.pick_drinks); // bebidas que o caixa põe na embalagem (bebidas_caixa.py)
  if (order.charge?.text) return [...lines, order.charge.text];
  if (order.payment_method) lines.push(`Pagamento: ${PAGAMENTO[order.payment_method] || order.payment_method}`);
  const troco = Number(order.change_for) - Number(order.total);
  if (order.payment_method === 'cash' && troco > 0.001) {
    lines.push(`TROCO PARA ${reais(order.change_for)} (levar ${reais(troco)})`);
  }
  return lines;
}
