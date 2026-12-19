// Lotes do KDS (kds_batches.py): cada envio para a cozinha tem o próprio cronômetro.
import { isOnlineOrder } from '../components/OnlineOrderBadge';

const MESMO_ENVIO_MS = 10 * 1000; // itens antigos do mesmo envio têm milésimos de diferença

const ms = (iso) => { const t = new Date(iso || '').getTime(); return Number.isFinite(t) ? t : null; };

// Hora do envio do item. Pedido antigo, sem o campo: melhor horário que existe, como "estimado".
export function sentAt(order, item) {
  const exato = ms(item.sent_to_kitchen_at);
  if (exato !== null) return { at: exato, estimated: false };
  return { at: ms(item.created_at) ?? ms(order.created_at), estimated: true };
}

/**
 * Separa os itens de uma tela (stationFilter) em lotes, do mais antigo para o mais novo.
 * { key, order, items, at, estimated, number, total }: "envio 2 de 2" conta todos os envios da
 * comanda para esta tela, mesmo os já entregues ou cancelados.
 */
export function splitBatches(order, stationFilter) {
  const marked = (order?.items || []).filter(stationFilter)
    .map(item => ({ item, ...sentAt(order, item) }))
    .sort((a, b) => (a.at ?? 0) - (b.at ?? 0));
  const batches = [];
  marked.forEach(({ item, at, estimated }) => {
    const last = batches[batches.length - 1];
    const same = last && last.estimated === estimated
      && (at === last.lastAt || (estimated && at !== null && at - last.lastAt <= MESMO_ENVIO_MS));
    if (same) {
      last.items.push(item);
      last.lastAt = at;
    } else {
      batches.push({ order, items: [item], at, lastAt: at, estimated });
    }
  });
  return batches.map(({ lastAt, ...batch }, index) => ({
    // O 1º item do lote identifica o cartão: não muda quando outro lote chega ou termina.
    ...batch, key: `${order.id}|${batch.items[0].id}`, number: index + 1, total: batches.length,
  }));
}

// Mais antigo primeiro; empate pela chave, para a ordem não pular.
export const byOldest = (a, b) => (a.at ?? 0) - (b.at ?? 0) || a.key.localeCompare(b.key);

// Mesa e balcão: 30 min. Delivery/online: 45 min. Laranja a partir de 70% do limite.
export function batchTiming(batch, now) {
  const delivery = isOnlineOrder(batch.order);
  const limit = (delivery ? 45 : 30) * 60;
  const elapsed = batch.at === null ? 0 : Math.max(0, Math.floor((now - batch.at) / 1000));
  return { delivery, limit, elapsed, late: elapsed > limit, warning: elapsed <= limit && elapsed >= limit * 0.7 };
}

/** Observação de um item aparece só no cartão do lote dele; a do pedido inteiro, em todos. */
export const batchItemFilter = (batch, stationFilter) => {
  const ids = new Set(batch.items.map(item => item.id));
  return (item) => stationFilter(item) && (ids.has(item.id) || item.status === 'delivered');
};

// Horário de São Paulo, mesmo com o fuso do aparelho errado.
const hora = new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' });
const diaHora = new Intl.DateTimeFormat('pt-BR', {
  timeZone: 'America/Sao_Paulo', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
const dia = new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo' });
export const horaSP = (t, now = Date.now()) => (dia.format(t) === dia.format(now) ? hora : diaHora).format(t);

// ["Enviado às 19:40 · envio 2 de 2", "Cliente pediu no app às 19:02"]
export function batchLines(batch, now = Date.now()) {
  const lines = [];
  if (batch.at !== null) {
    lines.push(`${isOnlineOrder(batch.order) ? 'Entrou no Gestor' : 'Enviado'} às ${horaSP(batch.at, now)}`
      + (batch.estimated ? ' (estimado)' : '')
      + (batch.total > 1 ? ` · envio ${batch.number} de ${batch.total}` : ''));
  }
  const pedidoNoApp = ms(batch.order.external_created_at_utc);
  if (pedidoNoApp !== null) lines.push(`Cliente pediu no app às ${horaSP(pedidoNoApp, now)}`);
  return lines;
}
