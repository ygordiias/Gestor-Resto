import { toast } from 'sonner';
import { preBillLineExtras } from '../components/CashierBilling';
import { itemDisplayName } from '../components/OnlineOrderBadge';
import { orderSummary } from './billing';
import { itemOptionLines } from './itemOptions';
import { orderTitle } from './orderIdentity';
import { siteOrderLines } from './siteOrderInfo';
import { formatarTelefone, telefoneValido } from './telefone';
import { formatCurrency } from './utils';

// ======================================================
// GESTOR RESTO - IMPRESSAO TERMICA
// Etapa 1: pre-conta nao fiscal
// Compatível com Chrome / Windows 11
// Bobinas de 58 mm e 80 mm
// ======================================================

export const escapeReceipt = (value) =>
  String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[ch]));

// `reimpressao` ({ fechado }): pedido já fechado, reimpresso pelo Histórico.
export function printPreBill(order, paperWidth = '80', reimpressao = null) {
  if (!order) return;

  const width = paperWidth === '58' ? '58mm' : '80mm';

  const receiptWindow = window.open(
    '',
    '_blank',
    'width=450,height=650'
  );

  if (!receiptWindow) {
    toast.error(
      'O Chrome bloqueou a impressão. Permita pop-ups para este site.'
    );
    return;
  }

  // Mesmo número dos cards e do KDS (lib/orderIdentity.js).
  const identifier = orderTitle(order);

  const items = (order.items || []).filter(
    (item) => item.status !== 'cancelled'
  );

  // Observações novas (KDS): as de um item saem embaixo dele; as do pedido
  // inteiro (ou de item que não aparece aqui) saem num bloco próprio.
  const observations = order.observations || [];
  const printedIds = new Set(items.map(item => item.id));
  const observationLine = (obs) => {
    const when = obs.created_at
      ? new Date(obs.created_at).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
      : '';
    const who = [obs.author_name, when].filter(Boolean).join(', ');
    return `${escapeReceipt(obs.text)}${who ? ` (${escapeReceipt(who)})` : ''}`;
  };
  const itemObservations = (item) => observations
    .filter(obs => obs.item_id === item.id)
    .map(obs => `<tr><td colspan="2" class="note">Observação: ${observationLine(obs)}</td></tr>`)
    .join('');
  const orderObservations = observations.filter(obs => !obs.item_id || !printedIds.has(obs.item_id));
  const orderObservationsHtml = orderObservations.length
    ? `<div class="line"></div><p><strong>OBSERVAÇÕES</strong></p>${orderObservations
      .map(obs => `<div class="note">${obs.item_name ? `${escapeReceipt(obs.item_name)}: ` : ''}${observationLine(obs)}</div>`)
      .join('')}`
    : '';

  const rows = items.map((item) => `
    <tr>
      <td>
        ${escapeReceipt(item.quantity)}x
        ${escapeReceipt(itemDisplayName(item))}
      </td>
      <td class="right">
        ${escapeReceipt(
          formatCurrency(
            Number(item.unit_price || 0) *
            Number(item.quantity || 0)
          )
        )}
      </td>
    </tr>
    ${preBillLineExtras(item, escapeReceipt)}
    ${itemOptionLines(item)
      .map(line => `<tr><td colspan="2" class="note">${escapeReceipt(line)}</td></tr>`)
      .join('')}
    ${
      item.notes
        ? `<tr>
            <td colspan="2" class="note">
              Obs.: ${escapeReceipt(item.notes)}
            </td>
          </tr>`
        : ''
    }
    ${itemObservations(item)}
  `).join('');

  // Promoções, descontos e cortesias saem separados (já estão fora do subtotal).
  const summary = orderSummary(order);
  const summaryRow = (label, value) => `
          <tr>
            <td>${escapeReceipt(label)}</td>
            <td class="right">${escapeReceipt(formatCurrency(value))}</td>
          </tr>`;
  const adjustmentsHtml = [
    summary.promo > 0 ? summaryRow('Promoções concedidas', summary.promo) : '',
    summary.discount > 0 ? summaryRow('Descontos concedidos', summary.discount) : '',
    summary.courtesy > 0 ? summaryRow('Cortesias', summary.courtesy) : '',
  ].join('');
  const paidHtml = summary.paid > 0 ? `
        <table>
          ${summaryRow('Pago', summary.paid)}
          <tr><td><strong>FALTA PAGAR</strong></td>
            <td class="right"><strong>${escapeReceipt(formatCurrency(summary.remaining))}</strong></td></tr>
        </table>
        <div class="line"></div>` : '';

  // Pedido do site: entrega, endereço, pagamento e troco.
  const siteHtml = siteOrderLines(order)
    .map((line) => (line === order.pick_drinks
      ? `<div style="border:2px solid #000;padding:4px;margin:4px 0;font-size:15px;font-weight:bold">${escapeReceipt(line)}</div>`
      : `<div>${escapeReceipt(line)}</div>`)).join('');

  const html = `
    <!doctype html>
    <html lang="pt-BR">
      <head>
        <meta charset="utf-8" />
        <title>${reimpressao ? 'Reimpressão' : 'Pré-conta'} - ${escapeReceipt(identifier)}</title>

        <style>
          @page {
            size: ${width} auto;
            margin: 2mm;
          }

          * {
            box-sizing: border-box;
          }

          body {
            font-family: monospace;
            font-size: 12px;
            width: ${width};
            max-width: 100%;
            margin: 0 auto;
            padding: 3mm;
            color: #000;
          }

          h1, h2, p {
            text-align: center;
            margin: 3px 0;
          }

          h1 {
            font-size: 16px;
          }

          h2 {
            font-size: 12px;
          }

          .line {
            border-top: 1px dashed #000;
            margin: 8px 0;
          }

          table {
            width: 100%;
            border-collapse: collapse;
          }

          td {
            vertical-align: top;
            padding: 3px 0;
          }

          .right {
            text-align: right;
            white-space: nowrap;
          }

          .note {
            font-size: 10px;
          }

          .total {
            font-size: 15px;
            font-weight: bold;
            display: flex;
            justify-content: space-between;
          }

          @media print {
            body {
              width: auto;
              padding: 0;
            }
          }
        </style>
      </head>

      <body>
        <h1>EMAÚS</h1>
        <h2>HAMBURGUERIA & RESTAURANTE</h2>

        <p>${reimpressao ? 'REIMPRESSÃO DE COMANDA - NÃO FISCAL' : 'PRÉ-CONTA - NÃO FISCAL'}</p>

        <div class="line"></div>

        <p>${escapeReceipt(identifier)}</p>
        <p>${escapeReceipt(reimpressao ? reimpressao.fechado : new Date().toLocaleString('pt-BR'))}</p>

        <div class="line"></div>
        ${siteHtml ? `${siteHtml}<div class="line"></div>` : ''}

        <table>
          ${rows}
        </table>
        ${orderObservationsHtml}

        <div class="line"></div>

        <table>
          ${adjustmentsHtml}
          <tr>
            <td>Subtotal</td>
            <td class="right">
              ${escapeReceipt(
                formatCurrency(order.subtotal ?? order.total)
              )}
            </td>
          </tr>

          <tr>
            <td>Serviço</td>
            <td class="right">
              ${escapeReceipt(
                formatCurrency(order.service_fee ?? 0)
              )}
            </td>
          </tr>
          ${order.origin === 'web' && order.delivery_fee > 0 ? summaryRow('Taxa de entrega', order.delivery_fee) : ''}
        </table>

        <div class="line"></div>

        <div class="total">
          <span>TOTAL</span>
          <span>
            ${escapeReceipt(formatCurrency(order.total))}
          </span>
        </div>

        <div class="line"></div>
        ${paidHtml}

        <p>Documento não fiscal.</p>
        ${reimpressao ? '' : '<p>Pagamento não confirmado.</p>'}

        <script>
          window.addEventListener('load', () => {
            window.focus();
            window.print();
          });
        </script>
      </body>
    </html>
  `;

  receiptWindow.document.open();
  receiptWindow.document.write(html);
  receiptWindow.document.close();
}

// Etiqueta que vai colada na sacola: código grande, cliente, endereço e o que tem dentro.
// `address` vem em partes do servidor (backend/historico_pedidos.py).
export function etiquetaHtml(order, address, paperWidth = '80') {
  const e = escapeReceipt;
  const entrega = order.delivery_type === 'delivery';
  const linha = (rotulo, valor) => (valor ? `<p><b>${rotulo}:</b> ${e(valor)}</p>` : '');
  const fone = order.customer_phone;
  const itens = (order.items || []).filter((i) => i.status !== 'cancelled')
    .map((i) => `<li>${e(i.quantity)}x ${e(itemDisplayName(i))}${itemOptionLines(i).map((l) => `<br><small>${e(l)}</small>`).join('')}${
      i.notes ? `<br><small>Obs.: ${e(i.notes)}</small>` : ''}</li>`).join('');
  return `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8" /><title>Etiqueta - ${e(orderTitle(order))}</title>
    <style>
      @page { size: ${paperWidth === '58' ? '58mm' : '80mm'} auto; margin: 2mm; }
      * { box-sizing: border-box; }
      body { font-family: sans-serif; font-size: 14px; width: ${paperWidth === '58' ? '58mm' : '80mm'}; max-width: 100%; margin: 0 auto; padding: 3mm; color: #000; }
      p { margin: 4px 0; overflow-wrap: anywhere; } ul { margin: 4px 0; padding-left: 16px; }
      .codigo { font-size: ${paperWidth === '58' ? 26 : 34}px; font-weight: 900; text-align: center; margin: 0; }
      .tipo { border: 2px solid #000; font-size: 18px; font-weight: 900; text-align: center; padding: 3px; }
      .rua { font-size: 17px; font-weight: 700; } .linha { border-top: 1px dashed #000; margin: 6px 0; }
      @media print { body { width: auto; padding: 0; } }
    </style></head><body>
    <p class="codigo">${e(order.order_code || orderTitle(order))}</p>
    <p class="tipo">${entrega ? 'ENTREGA' : 'RETIRADA'}</p>
    ${linha('Cliente', order.customer_name)}
    ${linha('Telefone', fone && (telefoneValido(fone) ? formatarTelefone(fone) : fone))}
    ${entrega ? `<div class="linha"></div>${address?.street ? `<p class="rua">${e(address.street)}</p>` : ''}
    ${linha('Bairro', address?.neighborhood)}${linha('Complemento/referência', address?.complement)}` : ''}
    <div class="linha"></div><ul>${itens}</ul><div class="linha"></div>
    <p><b>Total:</b> ${e(formatCurrency(order.total))}</p>
    ${order.charge?.text ? `<p><b>${e(order.charge.text)}</b></p>` : ''}
    <script>window.addEventListener('load', () => { window.focus(); window.print(); });</script>
    </body></html>`;
}

export function printEtiqueta(order, address, paperWidth = '80') {
  const janela = window.open('', '_blank', 'width=450,height=650');
  if (!janela) {
    toast.error('O Chrome bloqueou a impressão. Permita pop-ups para este site.');
    return;
  }
  janela.document.open();
  janela.document.write(etiquetaHtml(order, address, paperWidth));
  janela.document.close();
}
