// Regras da sacola (design Sacola): cortesia, troco, validação e corpo do pedido.
import { problemaTelefone } from '../lib/telefone';
import { money } from './escolhas';
import { separarNumero } from './viaCep';

// Opção "Meu bairro não está na lista" do campo Bairro.
export const BAIRRO_FORA = 'fora';
export const AVISO_BAIRRO_FORA = 'Não entregamos nesse bairro ainda';

// Quanto falta em produtos (sem a taxa) para o pedido mínimo da entrega.
export const faltaParaMinimo = (config, subtotal) => Math.max(0, Math.round(((config?.delivery_min_order || 0) - subtotal) * 100) / 100);

// O que a loja faz agora. pickup_enabled=false (dia só de delivery) esconde a retirada; servidor
// antigo, sem o campo, continua com retirada.
export const formasDeReceber = (config) => ({
  entrega: !!config?.delivery_enabled && (config.delivery_zones || []).length > 0,
  retirada: config?.pickup_enabled !== false,
});

// Formas de pagamento. Online é só Pix, e só com a chave ligada no servidor; cartão é sempre na maquininha.
// O Pix na hora (QR na maquininha) continua mesmo com o Pix online ligado: o cliente escolhe.
export const PAGAMENTOS_NA_HORA = [
  { key: 'pix', label: 'Pix na entrega (QR na maquininha)', labelRetirada: 'Pix na retirada (QR na maquininha)' },
  { key: 'credit', label: 'Cartão de crédito' },
  { key: 'debit', label: 'Cartão de débito' },
  { key: 'voucher', label: 'Voucher (vale-refeição)' },
  { key: 'cash', label: 'Dinheiro' },
];
export const PIX_ONLINE = { key: 'pix_online', label: 'Pix' };
export const BANDEIRAS = [
  { key: 'alelo', label: 'Alelo' }, { key: 'pluxee', label: 'Pluxee/Sodexo' }, { key: 'vr', label: 'VR' }, { key: 'ticket', label: 'Ticket' },
];
export const formasDePagar = (config) => [...(config?.online_pix_enabled ? [PIX_ONLINE] : []), ...PAGAMENTOS_NA_HORA];

export const MAXIMO_POR_ITEM = 20;

// "batata 100 g" -> "Batata 100 g"
const capitaliza = (t) => (t ? t.charAt(0).toUpperCase() + t.slice(1) : t);

// Acompanhamentos inclusos (ex.: batata 100 g em cada lanche), somados por nome.
export function cortesias(cart) {
  const total = new Map();
  for (const item of cart || []) {
    if (!item.accompaniment) continue;
    const nome = capitaliza(item.accompaniment);
    total.set(nome, (total.get(nome) || 0) + item.quantity);
  }
  return [...total].map(([nome, quantidade]) => ({ nome, quantidade }));
}

// "50", "50,00" ou "50.5" -> número; vazio -> null; inválido -> NaN.
export function parseTroco(valor) {
  const texto = String(valor ?? '').replace(/^R\$\s*/i, '').trim();
  if (!texto) return null;
  if (!/^\d+([.,]\d{1,2})?$/.test(texto)) return NaN;
  return Number(texto.replace(',', '.'));
}

// "Rua das Flores, 120": a rua e o número em campos separados, ou os dois já juntos na rua.
export const ruaENumero = (form) => [form.address, form.number].map(t => (t || '').trim()).filter(Boolean).join(', ');

// Endereço que vai para a cozinha/entregador: rua e número + complemento.
export const enderecoCompleto = (form) =>
  [ruaENumero(form), form.complement].map(t => (t || '').trim()).filter(Boolean).join(' — ');

// Primeiro problema do formulário (texto para o cliente) ou null.
export function problema(form, { zone, total, subtotal = total, config = null }) {
  const erroTelefone = problemaTelefone(form.customer_phone);
  if (erroTelefone) return erroTelefone;
  if (!form.customer_name.trim()) return 'Informe seu nome';
  if (form.delivery_type === 'delivery') {
    if (!form.address.trim()) return 'Informe a rua para a entrega';
    if (!(form.number || '').trim() && !separarNumero(form.address).numero) return 'Informe o número da casa (ou "s/n")';
    if (form.delivery_zone_id === BAIRRO_FORA) {
      return formasDeReceber(config).retirada ? `${AVISO_BAIRRO_FORA}. Você pode retirar no balcão.` : AVISO_BAIRRO_FORA;
    }
    if (!zone) return 'Escolha o bairro';
    const falta = faltaParaMinimo(config, subtotal);
    if (falta) return `Faltam ${money(falta)} em produtos para o pedido mínimo da entrega`;
  }
  if (!formasDePagar(config).some(f => f.key === form.payment_method)) return 'Escolha a forma de pagamento';
  if (form.payment_method === 'voucher' && !BANDEIRAS.some(b => b.key === form.voucher_brand)) {
    return 'Escolha a bandeira do voucher';
  }
  if (form.payment_method === 'cash') {
    const troco = parseTroco(form.change_for);
    if (Number.isNaN(troco)) return 'Troco: use só números, ex.: 50,00';
    if (troco !== null && troco < total) return 'O troco precisa ser maior que o total do pedido';
    const maximo = config?.delivery_max_change || 0;
    if (form.delivery_type === 'delivery' && maximo && troco - total > maximo + 0.001) {
      return `Levamos troco de até ${money(maximo)}. Informe um valor menor ou pague com cartão`;
    }
  }
  return null;
}

// Cupom e recompensa só entram no corpo quando estão valendo no pedido.
export function corpoDoPedido(form, cart, { cupom = null, recompensa = null } = {}) {
  const entrega = form.delivery_type === 'delivery';
  return {
    customer_name: form.customer_name.trim(),
    customer_phone: form.customer_phone.trim(),
    delivery_type: form.delivery_type,
    address: entrega ? enderecoCompleto(form) : null,
    delivery_zone_id: entrega ? form.delivery_zone_id : null,
    payment_method: form.payment_method,
    voucher_brand: form.payment_method === 'voucher' ? form.voucher_brand : null,
    change_for: form.payment_method === 'cash' ? parseTroco(form.change_for) : null,
    items: cart.map(i => ({
      product_id: i.product_id,
      name: i.name,
      price: i.price,
      quantity: i.quantity,
      choices: i.choices || {},
      notes: i.notes || null,
      ...(i.combo ? { combo_drink_id: i.combo.id } : {}),
    })),
    ...(cupom ? { cupom: cupom.codigo } : {}),
    ...(recompensa ? { recompensa_id: recompensa.id } : {}),
  };
}
