import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import Layout from '../components/Layout';
import FinancialModulesPanel from '../components/FinancialModulesPanel';
import CashierItemsDialog from '../components/CashierItemsDialog';
import SplitBill from '../components/SplitBill';
import Calculator from '../components/Calculator';
import { MergeOrderDialog, TableMoveDialog } from '../components/MoveDialogs';
import { changeFor } from '../lib/cashierTools';
import PlatformTotals, { hasPlatformBreakdown } from '../components/PlatformTotals';
import AddObservationDialog from '../components/AddObservationDialog';
import CustomerPhone from '../components/CustomerPhone';
import { siteOrderLines } from '../lib/siteOrderInfo';
import CopySiteOrderLink from '../components/CopySiteOrderLink';
import { TaxaServicoControle, DezRetirados } from '../components/TaxaServico';
import { ContagemGaveta, HistoricoCaixa, conferirContagem } from '../components/ContagemGaveta';
import { TrocoDelivery, TrocosPendentes, pagaEmDinheiroNaEntrega } from '../components/TrocoDelivery';
import {
  BillingSummary,
  CourtesyDialog,
  DiscountDialog,
  ItemBillingActions,
  ItemBillingInfo,
  PartialPaymentDialog,
  PartialPaymentsList,
  isSalonBilling,
  preBillLineExtras,
} from '../components/CashierBilling';
import { orderSummary } from '../lib/billing';
import { stockWarningsText } from '../lib/cmv';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Badge } from '../components/ui/badge';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { ScrollArea } from '../components/ui/scroll-area';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../components/ui/dialog';
import { ordersAPI, cashRegisterAPI, tablesAPI, invoicesAPI, productsAPI, nostfoodAPI } from '../lib/api';
import { cn, formatCurrency, formatDate } from '../lib/utils';
import socketService from '../lib/socket';
import { useKdsLive } from '../lib/kdsLive';
import { useOnlineOrderAlerts } from '../lib/onlineOrderAlerts';
import OnlineOrderAlert from '../components/OnlineOrderAlert';
import { toast } from 'sonner';
import {
  OnlineOrderBadge,
  orderDisplayLabel,
  itemDisplayName,
  isOnlineOrder,
  isCollectOnDelivery,
  isPlatformSettled,
  owesCash,
} from '../components/OnlineOrderBadge';
import { useAuth } from '../contexts/AuthContext';
import { OrderHeader } from '../components/OrderHeader';
import { orderTitle } from '../lib/orderIdentity';
import { itemOptionLines } from '../lib/itemOptions';
import ItemOptions from '../components/ItemOptions';
import {
  CreditCard,
  Receipt,
  X,
  Plus,
  Minus,
  QrCode,
  Banknote,
  Gift,
  Sparkles
} from 'lucide-react';

const PAYMENT_METHODS = [
  { value: 'cash', label: 'Dinheiro', icon: Banknote },
  { value: 'credit', label: 'Crédito', icon: CreditCard },
  { value: 'debit', label: 'Débito', icon: CreditCard },
  { value: 'pix', label: 'PIX', icon: QrCode },
  { value: 'voucher', label: 'Vale', icon: Gift },
];
// ======================================================
// GESTOR RESTO - IMPRESSAO TERMICA
// Etapa 1: pre-conta nao fiscal
// Compatível com Chrome / Windows 11
// Bobinas de 58 mm e 80 mm
// ======================================================

const escapeReceipt = (value) =>
  String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[ch]));

function printPreBill(order, paperWidth = '80') {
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
    .map((line) => `<div>${escapeReceipt(line)}</div>`).join('');

  const html = `
    <!doctype html>
    <html lang="pt-BR">
      <head>
        <meta charset="utf-8" />
        <title>Pré-conta - ${escapeReceipt(identifier)}</title>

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

        <p>PRÉ-CONTA - NÃO FISCAL</p>

        <div class="line"></div>

        <p>${escapeReceipt(identifier)}</p>
        <p>${escapeReceipt(new Date().toLocaleString('pt-BR'))}</p>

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
        <p>Pagamento não confirmado.</p>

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
// Impressão térmica da prévia do fechamento
function printCashPreview(report, paperWidth, receiptWindow) {
  const width = paperWidth === '58' ? '58mm' : '80mm';

  const amount = (value) =>
    escapeReceipt(formatCurrency(Number(value || 0)));

  const row = (label, value) => `
    <tr>
      <td>${escapeReceipt(label)}</td>
      <td class="right">${amount(value)}</td>
    </tr>
  `;

  const methods = report.payment_methods || {};
  const isFinal = Boolean(report.closed_at);
  const dateLabel = isFinal ? 'Encerramento' : 'Consulta';
  const dateValue = report.closed_at || report.generated_at;

  const html = `
    <!doctype html>
    <html lang="pt-BR">
    <head>
      <meta charset="utf-8" />
      <title>${isFinal ? 'Fechamento definitivo' : 'Prévia do fechamento'} - EMAÚS</title>
      <style>
        @page {
          size: ${width} auto;
          margin: 2mm;
        }
        * { box-sizing: border-box; }
        body {
          width: ${width};
          max-width: 100%;
          margin: 0 auto;
          padding: 2mm;
          color: #000;
          font: 12px monospace;
        }
        h1, h2, p {
          text-align: center;
          margin: 4px 0;
        }
        h1 { font-size: 17px; }
        h2 { font-size: 12px; }
        table {
          width: 100%;
          border-collapse: collapse;
        }
        td {
          padding: 3px 0;
          vertical-align: top;
        }
        .right {
          text-align: right;
          white-space: nowrap;
        }
        .line {
          border-top: 1px dashed #000;
          margin: 8px 0;
        }
        .strong {
          font-weight: bold;
          font-size: 14px;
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
      <p><strong>${isFinal ? 'FECHAMENTO DEFINITIVO' : 'PRÉVIA DO FECHAMENTO'}</strong></p>
      <p>${isFinal ? 'CAIXA ENCERRADO - VIA PARA ARQUIVO' : 'CAIXA NÃO ENCERRADO'}</p>

      <div class="line"></div>

      <p>Caixa: ${escapeReceipt(report.register_id || '-')}</p>
      <p>Abertura: ${escapeReceipt(new Date(report.opened_at).toLocaleString('pt-BR'))}</p>
      <p>${dateLabel}: ${escapeReceipt(dateValue ? new Date(dateValue).toLocaleString('pt-BR') : '-')}</p>
      ${isFinal ? `<p>Operador: ${escapeReceipt(report.closed_by || '-')}</p>` : ''}

      <div class="line"></div>

      <table>
        ${row('Dinheiro (líquido)', methods.cash)}
        ${row('PIX', methods.pix)}
        ${row('Crédito', methods.credit)}
        ${row('Débito', methods.debit)}
        ${row('Cartão antigo', methods.card)}
        ${row('Vale', methods.voucher)}
      </table>

      <div class="line"></div>

      <table>
        ${row('Vendas conciliadas', report.total_sales)}
        <tr>
          <td>Comandas fechadas</td>
          <td class="right">${escapeReceipt(report.closed_orders || 0)}</td>
        </tr>
        <tr>
          <td>Comandas abertas</td>
          <td class="right">${escapeReceipt(report.open_orders || 0)}</td>
        </tr>

${row('Troco considerado', report.total_change)}
      </table>

      <div class="line"></div>

      <p><strong>CONCEDIDO NOS ITENS</strong></p>
      <table>
        ${row('Promoções', report.item_promo_total)}
        ${Object.entries(report.item_promo_by_name || {}).map(([name, value]) => row(`  ${name}`, value)).join('')}
        ${row('Descontos manuais', report.item_discount_total)}
        ${row('Cortesias de item', report.item_courtesy_total)}
        ${report.courtesy_amount != null ? row('Comandas cortesia/permuta', report.courtesy_amount) : ''}
      </table>
      ${report.open_partial_payments?.orders
        ? `<p>Pagamentos parciais em comandas abertas: ${escapeReceipt(report.open_partial_payments.orders)}
            (${amount(report.open_partial_payments.amount)}). Entram na conferência quando a comanda fechar.</p>`
        : ''}

      <div class="line"></div>

      <p><strong>PEDIDOS ONLINE EM ABERTO</strong></p>
      <table>
        ${Object.entries(report.online_open || {}).map(([platform, data]) => `
          <tr>
            <td>
              ${escapeReceipt(platform.toUpperCase())}
              (${escapeReceipt(String(data.orders || 0))} pedidos)
            </td>
            <td class="right">${amount(data.gross || 0)}</td>
          </tr>
        `).join('') || `
          <tr>
            <td>Nenhum pedido online em aberto</td>
          </tr>
        `}
        <tr class="strong">
          <td>TOTAL BRUTO ONLINE ABERTO</td>
          <td class="right">
            ${amount(
              Object.values(report.online_open || {}).reduce(
                (total, data) => total + Number(data.gross || 0),
                0
              )
            )}
          </td>
        </tr>
      </table>

      <div class="line"></div>

      <p><strong>PEDIDOS ONLINE FINALIZADOS</strong></p>
      <table>
        ${Object.entries(report.online_completed || {}).map(([platform, data]) => `
          <tr>
            <td>
              ${escapeReceipt(platform.toUpperCase())}
              (${escapeReceipt(String(data.orders || 0))} pedidos)
            </td>
            <td class="right">${amount(data.gross || 0)}</td>
          </tr>
        `).join('') || `
          <tr>
            <td>Nenhum pedido online finalizado</td>
          </tr>
        `}
        <tr class="strong">
          <td>TOTAL BRUTO ONLINE FINALIZADO</td>
          <td class="right">
            ${amount(
              Object.values(report.online_completed || {}).reduce(
                (total, data) => total + Number(data.gross || 0),
                0
              )
            )}
          </td>
        </tr>
      </table>

      <p>Valores brutos, sem desconto das taxas.</p>
      <p>Repasse realizado pelas plataformas.</p>
      <p>Pedidos online nao entram na gaveta.</p>

      <div class="line"></div>

      ${Number(report.employee_receipts?.total || 0) ? `
      <table>
        <tr class="strong"><td>RECEBIMENTOS DE FUNCIONÁRIOS</td><td></td></tr>
        ${row('Dinheiro', report.employee_receipts.cash)}
        ${row('Pix', report.employee_receipts.pix)}
        ${row('Cartão', report.employee_receipts.card)}
        ${row('Total', report.employee_receipts.total)}
      </table>
      <p>Quitação de consumo de funcionários: não é venda.</p>
      <p>Só o dinheiro entra na gaveta.</p>

      <div class="line"></div>
      ` : ''}

      ${Number(report.delivery_change_pending?.count || 0) ? `
        <p class="strong">TROCO DE DELIVERY PENDENTE</p>
        <table>
          ${report.delivery_change_pending.items.map((i) => row(`${i.label}${i.customer ? ' · ' + i.customer : ''}`, i.change)).join('')}
          ${row('Fora da gaveta', report.delivery_change_pending.total)}
        </table>
        <div class="line"></div>
      ` : ''}
      ${Number(report.service_fee_removed?.count || 0) ? `
        <p class="strong">10% RETIRADOS</p>
        <table>
          ${report.service_fee_removed.items.map((i) => row(`${i.order_label} · ${i.by} · ${i.reason}`, i.amount)).join('')}
          ${row('Total retirado', report.service_fee_removed.total)}
        </table>
        <div class="line"></div>
      ` : ''}

      <table>
        ${row('Fundo inicial', report.initial_amount)}
        ${row('Reforços', report.deposits)}
        ${row('Sangrias', report.withdrawals)}
        ${Number(report.employee_receipts?.cash || 0) ? row('Recebimentos de funcionários (dinheiro)', report.employee_receipts.cash) : ''}
        <tr class="strong">
          <td>ESPERADO NA GAVETA</td>
          <td class="right">${amount(report.expected_cash)}</td>
        </tr>
        ${report.counted_cash !== undefined && report.counted_cash !== null ? `
          ${row('Contado na gaveta', report.counted_cash)}
          ${row(Number(report.cash_difference) === 0 ? 'Diferença (bateu)' : Number(report.cash_difference) > 0 ? 'Sobra' : 'Falta', Math.abs(Number(report.cash_difference || 0)))}
        ` : ''}
      </table>

      ${report.difference_justification ? `<p>Justificativa: ${escapeReceipt(report.difference_justification)}</p>` : ''}
      <div class="line"></div>

      <p>${isFinal ? 'Relatório definitivo salvo no sistema.' : 'Conferência parcial, não fiscal.'}</p>
      <p>${isFinal ? 'Reimpressão permitida. Documento não fiscal.' : 'Não altera nem encerra o caixa.'}</p>

      ${

        report.warnings?.length
          ? `
            <div class="line"></div>
            <p>ATENÇÃO: ${escapeReceipt(report.warnings.length)} inconsistência(s)</p>
            <p>${escapeReceipt(report.warnings.join(' | '))}</p>
          `
          : ''
      }

      <script>
        window.addEventListener('load', () => {
          window.focus();
          window.print();
        });
      <\/script>
    </body>
    </html>
  `;

  receiptWindow.document.open();
  receiptWindow.document.write(html);
  receiptWindow.document.close();
}
// Componente de pagamento com estado controlado
function PaymentRow({ payment, index, onUpdate, onRemove, canRemove }) {
  const handleMethodChange = useCallback((value) => {
    onUpdate(index, 'method', value);
  }, [index, onUpdate]);

  const handleAmountChange = useCallback((e) => {
    onUpdate(index, 'amount', e.target.value);
  }, [index, onUpdate]);

  return (
    <div className="flex gap-2 items-center">
      <Select value={payment.method} onValueChange={handleMethodChange}>
        <SelectTrigger className="w-24 sm:w-32" data-testid={`payment-method-${index}`}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {PAYMENT_METHODS.map((m) => (
            <SelectItem key={m.value} value={m.value}>
              {m.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Input
        type="number"
        step="0.01"
        value={payment.amount}
        onChange={handleAmountChange}
        className="flex-1"
        data-testid={`payment-amount-${index}`}
      />
      {canRemove && (
        <Button
          variant="ghost"
          size="icon"
          onClick={() => onRemove(index)}
          className="shrink-0"
          data-testid={`remove-payment-${index}`}
        >
          <X className="h-4 w-4" />
        </Button>
      )}
    </div>
  );
}

const CASHIER_POLL_MS = 30000;

export default function CashierPage() {
  const { user } = useAuth();
  const isAdmin = ['admin', 'superadmin'].includes(user?.role);
  const [orders, setOrders] = useState([]);
    // Configuração da impressora térmica
  const [paperWidth, setPaperWidth] = useState(() => {
    try {
      return localStorage.getItem('gestorresto_receipt_width') || '80';
    } catch {
      return '80';
    }
  });
  const [tables, setTables] = useState([]);
  const [register, setRegister] = useState(null);
  const [selectedOrderId, setSelectedOrderId] = useState(null);
  const [observationOpen, setObservationOpen] = useState(false);
  const [orderSearch, setOrderSearch] = useState('');
  const [closingOrder, setClosingOrder] = useState(false);
  const [payments, setPayments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [openRegisterAmount, setOpenRegisterAmount] = useState('');
  const [movementAmount, setMovementAmount] = useState('');
  const [movementReason, setMovementReason] = useState('');
  // Cancelamento individual de item
  const [cancelItemState, setCancelItemState] = useState(null); // { item }
  const [cancelQty, setCancelQty] = useState(1);
  const [cancelReason, setCancelReason] = useState('');
  const [cancelAdminEmail, setCancelAdminEmail] = useState('');
  const [cancelAdminPassword, setCancelAdminPassword] = useState('');
  const [cancelRestore, setCancelRestore] = useState('no'); // 'yes' | 'no'
  const [cancelSubmitting, setCancelSubmitting] = useState(false);
  // Pedido online (iFood / 99Food / Outro)
  const [onlineDialogOpen, setOnlineDialogOpen] = useState(false);
  const [onlinePlatform, setOnlinePlatform] = useState('ifood');
  const [onlineExternalNumber, setOnlineExternalNumber] = useState('');
  const [onlineDeliveryType, setOnlineDeliveryType] = useState('delivery');
  const [onlineItems, setOnlineItems] = useState([]); // [{product_id, quantity}]
  const [onlineProducts, setOnlineProducts] = useState([]);
  const [onlineSubmitting, setOnlineSubmitting] = useState(false);
  // Cobrança por item e pagamento parcial
  const [courtesyItem, setCourtesyItem] = useState(null);
  const [discountItem, setDiscountItem] = useState(null);
  const [partialOpen, setPartialOpen] = useState(false);
  // Fase 3: caixa lança itens ('add') ou abre venda avulsa de balcão ('counter').
  const [itemsMode, setItemsMode] = useState(null);
  const [calcOpen, setCalcOpen] = useState(false);
  const [moveMode, setMoveMode] = useState(null); // 'merge' (comanda) | 'table'
  const [cashReceived, setCashReceived] = useState('');
  const isMountedRef = useRef(true);
  const fetchVersion = useRef(0);
  const [loaded, setLoaded] = useState(false); // a primeira busca deu certo

  // Encontra o pedido selecionado de forma memoizada
  const selectedOrder = useMemo(() => {
    return orders.find(o => o.id === selectedOrderId) || null;
  }, [orders, selectedOrderId]);
  // Valor que o fechamento cobra: total menos o que já foi pago em parciais.
  const amountDue = selectedOrder ? orderSummary(selectedOrder).remaining : 0;

  const fetchData = useCallback(async () => {
    if (!isMountedRef.current) return;
    const version = ++fetchVersion.current; // resposta atrasada não apaga a mais nova
    try {
      const [ordersRes, tablesRes, registerRes] = await Promise.all([
        ordersAPI.getOpen(),
        tablesAPI.getAll(),
        cashRegisterAPI.getCurrent(),
      ]);
      if (isMountedRef.current && version === fetchVersion.current) {
        setOrders(ordersRes.data);
        setTables(tablesRes.data);
        setRegister(registerRes.data);
        setLoaded(true);
        setLoading(false);
      }
    } catch (error) {
      console.error('Error fetching data:', error);
      if (isMountedRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    isMountedRef.current = true;

    const handleOrderClosed = () => {
      if (isMountedRef.current) fetchData();
    };
    const handleTablesUpdate = () => {
      if (isMountedRef.current) fetchData();
    };

    fetchData();
    socketService.connect();
    socketService.on('order_closed', handleOrderClosed);
    socketService.on('tables_updated', handleTablesUpdate);
    socketService.on('new_online_order', () => fetchData());

    return () => {
      isMountedRef.current = false;
      socketService.off('order_closed');
      socketService.off('tables_updated');
      socketService.off('new_online_order');
    };
  }, [fetchData]);

  // Busca de novo ao reconectar, ao voltar para a aba e, de reserva, a cada 30 s.
  const liveStatus = useKdsLive([fetchData], { intervalMs: CASHIER_POLL_MS });
  const onlineAlerts = useOnlineOrderAlerts(loaded ? orders : null);

  const handleOpenRegister = async () => {
    if (!openRegisterAmount || parseFloat(openRegisterAmount) < 0) {
      toast.error('Informe o valor inicial do caixa');
      return;
    }

    try {
      await cashRegisterAPI.open({
        opened_by: 'Operador',
        initial_amount: parseFloat(openRegisterAmount),
      });
      toast.success('Caixa aberto com sucesso!');
      setOpenRegisterAmount('');
      fetchData();
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Erro ao abrir caixa');
    }
  };

  // Fluxo em duas etapas: imprime/conferência -> confirmação -> fechamento.
  // window.print() NÃO comprova que a impressora realmente imprimiu.
  const [previewLoading, setPreviewLoading] = useState(false);
  const [closeFlowBusy, setCloseFlowBusy] = useState(false);
  const [preparedClosing, setPreparedClosing] = useState(null);
  const [printConfirmed, setPrintConfirmed] = useState(false);
  // Contagem da gaveta no fechamento (ContagemGaveta.js) e recarga do histórico.
  const [contado, setContado] = useState('');
  const [justificativa, setJustificativa] = useState('');
  const [historicoVersao, setHistoricoVersao] = useState(0);

  const fetchCashReport = async (path) => {
    const response = await fetch(
      `${process.env.REACT_APP_BACKEND_URL}/api${path}`,
      { headers: { Authorization: `Bearer ${localStorage.getItem('token')}` } }
    );
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(
        typeof body.detail === 'string'
          ? body.detail
          : body.detail?.message || 'Erro ao consultar relatório do caixa'
      );
    }
    return body;
  };

  const openReceiptWindow = () => {
    const receiptWindow = window.open('', '_blank', 'width=450,height=650');
    if (!receiptWindow) {
      toast.error('Pop-up bloqueado. Permita a impressão para este site.');
      return null;
    }
    receiptWindow.document.write('<p>Preparando comprovante...</p>');
    return receiptWindow;
  };

  const handleCashPreview = async () => {
    if (previewLoading || closeFlowBusy) return;
    const receiptWindow = openReceiptWindow();
    if (!receiptWindow) return;
    setPreviewLoading(true);
    try {
      const report = await fetchCashReport('/cash-register/preview');
      printCashPreview(report, paperWidth, receiptWindow);
      if (report.warnings?.length) {
        toast.warning('A prévia contém inconsistências. Confira os valores.');
      }
    } catch (error) {
      receiptWindow.close();
      toast.error(error.message || 'Erro ao gerar prévia');
    } finally {
      setPreviewLoading(false);
    }
  };

  // O primeiro clique em "Fechar Caixa" SOMENTE abre a prévia para impressão.
  const handleCloseRegister = async () => {
    if (closeFlowBusy || previewLoading) return;
    const collect = orders.filter(owesCash);
    if (collect.length) {
      toast.error(
        'Pedidos a cobrar na entrega ainda pendentes: ' +
        collect.map(o => `${orderTitle(o)} (${formatCurrency(o.total)})`).join(', ') +
        '. Receba o pagamento ou, se o cliente não pagou, um admin marca "Não recebido".',
        { duration: 10000 }
      );
      return;
    }
    if (orders.some(order => !isOnlineOrder(order) && !order.is_test)) {
      toast.error('Finalize as comandas presenciais antes de fechar o caixa.');
      return;
    }

    const receiptWindow = openReceiptWindow();
    if (!receiptWindow) return; // pop-up bloqueado -> não fecha

    setCloseFlowBusy(true);
    setPreparedClosing(null);
    setPrintConfirmed(false);
    try {
      const report = await fetchCashReport('/cash-register/preview');
      if (report.open_orders > 0 || report.warnings?.length) {
        throw new Error('Fechamento bloqueado: comandas presenciais abertas ou pagamentos inconsistentes.');
      }
      if (!report.preview_token) {
        throw new Error('Backend sem proteção de prévia: não é seguro fechar o caixa.');
      }
      printCashPreview(report, paperWidth, receiptWindow);
      setPreparedClosing(report);
    } catch (error) {
      receiptWindow.close();
      toast.error(error.message || 'Não foi possível preparar o fechamento');
    } finally {
      setCloseFlowBusy(false);
    }
  };

  // O operador marca manualmente que a via saiu e foi conferida.
  const confirmCloseRegister = async () => {
    if (!preparedClosing || !printConfirmed || closeFlowBusy) return;
    const contagem = conferirContagem(preparedClosing.expected_cash, contado, justificativa);
    if (!contagem.pronto) { toast.error(contagem.erro); return; }
    // Abre ANTES da chamada assíncrona para não ser bloqueado pelo navegador.
    const finalWindow = openReceiptWindow();
    if (!finalWindow) return; // não encerra sem janela de impressão disponível

    const targetRegisterId = preparedClosing.register_id;
    setCloseFlowBusy(true);
    try {
      const result = await cashRegisterAPI.close({
        preview_token: preparedClosing.preview_token,
        printed_confirmed: true,
        counted_cash: contado,
        difference_justification: justificativa.trim() || undefined,
      });
      const finalReport = result.data.report;
      if (!finalReport || !finalReport.closed_at) {
        throw new Error('Caixa encerrou, mas o relatório final não foi retornado. Use Reimprimir.');
      }
      printCashPreview(finalReport, paperWidth, finalWindow);
      setPreparedClosing(null);
      setPrintConfirmed(false);
      setContado(''); setJustificativa(''); setHistoricoVersao((v) => v + 1);
      toast.success('Caixa encerrado. Comprovante salvo para reimpressão.');
      await fetchData();
    } catch (error) {
      // Se a conexão caiu após o POST, o servidor pode ter fechado o caixa.
      // Nunca repetir o POST sem antes consultar o registro salvo.
      try {
        const saved = await fetchCashReport(
          `/cash-register/${encodeURIComponent(targetRegisterId)}/closing-report`
        );
        printCashPreview(saved, paperWidth, finalWindow);
        setPreparedClosing(null);
        setPrintConfirmed(false);
        toast.success('Fechamento localizado no histórico e comprovante recuperado.');
        await fetchData();
      } catch (lookupError) {
        finalWindow.close();
        setPreparedClosing(null);
        setPrintConfirmed(false);
        toast.error(
          error.response?.data?.detail?.message ||
          error.response?.data?.detail ||
          error.message ||
          'Não foi possível confirmar o encerramento. Verifique o caixa antes de tentar novamente.'
        );
      }
    } finally {
      setCloseFlowBusy(false);
    }
  };

  const handleReprintLastClose = async () => {
    const receiptWindow = openReceiptWindow();
    if (!receiptWindow) return;
    try {
      const report = await fetchCashReport('/cash-register/last-closed/report');
      printCashPreview(report, paperWidth, receiptWindow);
    } catch (error) {
      receiptWindow.close();
      toast.error(error.message || 'Não foi possível recuperar o fechamento');
    }
  };

  const handleWithdrawal = async () => {
    if (!movementAmount || !movementReason) {
      toast.error('Preencha valor e motivo');
      return;
    }

    try {
      await cashRegisterAPI.withdrawal({
        amount: parseFloat(movementAmount),
        reason: movementReason,
      });
      toast.success('Sangria registrada');
      setMovementAmount('');
      setMovementReason('');
      fetchData();
    } catch (error) {
      toast.error('Erro ao registrar sangria');
    }
  };

  const handleDeposit = async () => {
    if (!movementAmount || !movementReason) {
      toast.error('Preencha valor e motivo');
      return;
    }

    try {
      await cashRegisterAPI.deposit({
        amount: parseFloat(movementAmount),
        reason: movementReason,
      });
      toast.success('Reforço registrado');
      setMovementAmount('');
      setMovementReason('');
      fetchData();
    } catch (error) {
      toast.error('Erro ao registrar reforço');
    }
  };

  const selectOrder = useCallback((order) => {
    setSelectedOrderId(order.id);
    setPayments([{ id: Date.now(), method: 'cash', amount: orderSummary(order).remaining }]);
  }, []);

  // "Ver pedido" do aviso: limpa a busca para o cartão aparecer na lista.
  const openAlertedOrder = (order) => {
    setOrderSearch('');
    selectOrder(order);
  };

  useEffect(() => { setCashReceived(''); }, [selectedOrderId]);

  // F2 abre a calculadora do caixa (Fase 3.3).
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'F2') {
        e.preventDefault();
        setCalcOpen(true);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const applyCalculatorValue = useCallback((value) => {
    if (selectedOrderId) {
      setPayments(prev => (prev.length
        ? prev.map((p, i) => (i === 0 ? { ...p, amount: value } : p))
        : [{ id: Date.now(), method: 'cash', amount: value }]));
      toast.success(`Valor ${formatCurrency(value)} colocado no 1º pagamento`);
    } else {
      toast.info(`Resultado: ${formatCurrency(value)} (selecione uma comanda para usar no pagamento)`);
    }
  }, [selectedOrderId]);

  // Depois de mexer na cobrança (cortesia, desconto, parcial, estorno): recarrega e
  // ajusta o pagamento padrão para o novo "Falta pagar".
  const refreshBilling = useCallback(async () => {
    await fetchData();
    try {
      const res = await ordersAPI.get(selectedOrderId);
      if (res.data && isMountedRef.current) {
        setOrders(prev => prev.map(o => (o.id === res.data.id ? res.data : o)));
        setPayments([{ id: Date.now(), method: 'cash', amount: orderSummary(res.data).remaining }]);
      }
    } catch {
      // a lista já foi recarregada; segue com ela
    }
  }, [fetchData, selectedOrderId]);

  const clearSelection = useCallback(() => {
    setSelectedOrderId(null);
    setPayments([]);
  }, []);

  const addPayment = useCallback(() => {
    setPayments(prev => [...prev, { id: Date.now(), method: 'cash', amount: 0 }]);
  }, []);

  const updatePayment = useCallback((index, field, value) => {
    setPayments(prev => {
      const newPayments = [...prev];
      newPayments[index] = {
        ...newPayments[index],
        [field]: field === 'amount' ? (parseFloat(value) || 0) : value
      };
      return newPayments;
    });
  }, []);

  const removePayment = useCallback((index) => {
    setPayments(prev => prev.filter((_, i) => i !== index));
  }, []);

  const getTotalPayments = useMemo(() => {
    return payments.reduce((sum, p) => sum + (parseFloat(p.amount) || 0), 0);
  }, [payments]);

  const handleRequestCleaning = async (tableId, tableNumber) => {
    if (orders.some(o => o.table_id === tableId && !o.is_closed)) {
      toast.error('A mesa ainda possui comandas abertas');
      return;
    }
    try {
      await tablesAPI.update(tableId, { status: 'cleaning' });
      toast.success(`Limpeza solicitada para Mesa ${tableNumber}`);
      fetchData();
    } catch (error) {
      toast.error('Erro ao solicitar limpeza');
    }
  };
      const handleCloseOrder = async () => {
  if (!selectedOrder || closingOrder) return;

  if (isPlatformSettled(selectedOrder)) {
  setClosingOrder(true);

  try {
    const response = await fetch(
      `${process.env.REACT_APP_BACKEND_URL}/api/orders/${selectedOrder.id}/complete-online`,
      {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${localStorage.getItem('token')}`
        }
      }
    );

    const result = await response.json();

    if (!response.ok) {
      throw new Error(
        typeof result.detail === 'string'
          ? result.detail
          : 'Erro ao finalizar pedido online'
      );
    }

    toast.success(
      'Pedido online finalizado — aguardando repasse da plataforma.'
    );

    clearSelection();
    await fetchData();

  } catch (error) {
    toast.error(error.message || 'Erro ao finalizar pedido online');
  } finally {
    setClosingOrder(false);
  }

  return;
}

    if (getTotalPayments + 0.001 < amountDue) {
      toast.error('Valor dos pagamentos insuficiente');
      return;
    }
    setClosingOrder(true);
    const closedOrder = selectedOrder;
    try {
      await ordersAPI.close(closedOrder.id, payments.map(p => ({ method: p.method, amount: Number(p.amount) || 0 })));
      toast.success(closedOrder.tab_number != null
        ? `Comanda ${closedOrder.tab_number} fechada com sucesso!`
        : 'Pedido fechado com sucesso!');
      clearSelection();
      // Reconsulta o servidor: outra comanda pode ter sido aberta durante o pagamento.
      const refreshed = await ordersAPI.getOpen();
      const remaining = (refreshed.data || []).filter(o =>
        o.table_id === closedOrder.table_id && !o.is_closed);
      await fetchData();
      if (window.confirm('Deseja emitir Nota Fiscal?')) {
        try {
          await invoicesAPI.create({ order_id: closedOrder.id });
          toast.success('NF-e criada (MOCK)');
        } catch (e) {
          toast.error('Pagamento concluído, mas não foi possível gerar a nota fiscal');
        }
      }
      if (closedOrder.table_id && remaining.length === 0) {
        if (window.confirm(`Todas as comandas da mesa ${closedOrder.table_number} foram fechadas. Solicitar limpeza?`)) {
          // O servidor deve impedir limpeza se outra comanda tiver sido vinculada nesse intervalo.
          await tablesAPI.update(closedOrder.table_id, { status: 'cleaning' });
          toast.info(`Mesa ${closedOrder.table_number} aguardando limpeza`);
          await fetchData();
        }
      } else if (closedOrder.table_id) {
        toast.info(`Mesa ${closedOrder.table_number} continua ocupada: ${remaining.length} pedido(s)/comanda(s) aberto(s).`);
      }
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Erro ao fechar comanda ou atualizar a mesa');
      await fetchData();
    } finally {
      setClosingOrder(false);
    }
  };

  const openCancelItem = (item) => {
    setCancelItemState({ item });
    setCancelQty(item.quantity || 1);
    setCancelReason('');
    setCancelAdminEmail('');
    setCancelAdminPassword('');
    setCancelRestore(item.stock_deducted ? 'no' : 'no');
  };

  const closeCancelItem = () => {
    setCancelItemState(null);
    setCancelSubmitting(false);
  };

  const submitCancelItem = async () => {
    if (!cancelItemState || !selectedOrder) return;
    const item = cancelItemState.item;
    const qtyNum = parseInt(cancelQty, 10);
    if (!qtyNum || qtyNum <= 0 || qtyNum > item.quantity) {
      toast.error('Quantidade inválida');
      return;
    }
    if (!cancelReason.trim()) {
      toast.error('Informe o motivo');
      return;
    }
    if (!cancelAdminEmail.trim() || !cancelAdminPassword) {
      toast.error('Credenciais do administrador são obrigatórias');
      return;
    }
    setCancelSubmitting(true);
    try {
      const res = await ordersAPI.cancelItem(selectedOrder.id, item.id, {
        quantity: qtyNum,
        reason: cancelReason.trim(),
        admin_email: cancelAdminEmail.trim(),
        admin_password: cancelAdminPassword,
        restore_stock: item.stock_deducted ? (cancelRestore === 'yes') : false,
      });
      toast.success(
        `Item cancelado (${qtyNum}x) — autorizado por ${res.data.authorized_by}${res.data.stock_restored ? ' • estoque devolvido' : ''}`
      );
      closeCancelItem();
      await fetchData();
    } catch (e) {
      toast.error(e.response?.data?.detail || e.message || 'Erro ao cancelar item');
      setCancelSubmitting(false);
    }
  };

  const openOnlineOrderDialog = async () => {
    setOnlinePlatform('ifood');
    setOnlineExternalNumber('');
    setOnlineDeliveryType('delivery');
    setOnlineItems([{ product_id: '', quantity: 1, notes: '' }]);
    setOnlineDialogOpen(true);
    try {
      const res = await productsAPI.getAll();
      setOnlineProducts((res.data || []).filter((p) => p.is_available !== false));
    } catch (e) {
      toast.error('Erro ao carregar produtos');
    }
  };

  const addOnlineItem = () => setOnlineItems((s) => [...s, { product_id: '', quantity: 1, notes: '' }]);
  const removeOnlineItem = (idx) => setOnlineItems((s) => s.filter((_, i) => i !== idx));
  const updateOnlineItem = (idx, field, val) => setOnlineItems((s) =>
    s.map((it, i) => (i === idx ? { ...it, [field]: val } : it))
  );

  const filteredOrders = orders.filter(order => {
    const term = orderSearch.trim().toLowerCase();
    if (!term) return true;
    return [order.tab_number != null ? String(order.tab_number) : '',
      order.table_number != null ? String(order.table_number) : '',
      order.external_order_number || '', orderDisplayLabel(order), order.waiter_name || '',
      order.order_number != null ? String(order.order_number) : '', order.order_code || '']
      .some(value => String(value).toLowerCase().includes(term));
  });

  const onlineTotal = onlineItems.reduce((acc, it) => {
    const p = onlineProducts.find((x) => x.id === it.product_id);
    return acc + (p ? (p.price || 0) * (parseInt(it.quantity, 10) || 0) : 0);
  }, 0);

  const submitOnlineOrder = async () => {
    if (!onlineExternalNumber.trim()) {
      toast.error('Informe o número do pedido externo');
      return;
    }
    const valid = onlineItems.filter((it) => it.product_id && (parseInt(it.quantity, 10) || 0) > 0);
    if (valid.length === 0) {
      toast.error('Adicione pelo menos 1 item válido');
      return;
    }
    const payloadItems = valid.map((it) => {
      const p = onlineProducts.find((x) => x.id === it.product_id);
      return {
        product_id: p.id,
        product_name: p.name,
        quantity: parseInt(it.quantity, 10),
        unit_price: p.price,
        type: p.type || 'food',
        notes: it.notes ? it.notes.trim() : null,
      };
    });
    setOnlineSubmitting(true);
    try {
      const res = await ordersAPI.createOnline({
        platform: onlinePlatform,
        external_order_number: onlineExternalNumber.trim(),
        delivery_type: onlineDeliveryType,
        items: payloadItems,
      });
      toast.success(`Pedido online criado: ${res.data.platform.toUpperCase()} #${res.data.external_order_number}`);
      const stockWarning = stockWarningsText(res);
      if (stockWarning) toast.warning(stockWarning, { duration: 8000 });
      setOnlineDialogOpen(false);
      await fetchData();
    } catch (e) {
      toast.error(e.response?.data?.detail || 'Erro ao criar pedido online');
    } finally {
      setOnlineSubmitting(false);
    }
  };

  if (loading) {
    return (
      <Layout title="Caixa">
        <div className="flex items-center justify-center h-64">
          <div className="animate-pulse text-primary font-heading text-xl">
            Carregando...
          </div>
        </div>
      </Layout>
    );
  }

  // Caixa não aberto
  if (!register) {
    return (
      <Layout title="Caixa">
        <div className="max-w-md mx-auto space-y-4 px-4" data-testid="cashier-page">
          <OnlineOrderAlert alerts={onlineAlerts} status={liveStatus} />
          <Card>
            <CardHeader>
              <CardTitle className="font-heading text-center">
                Abrir Caixa
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                <Label>Valor inicial do caixa</Label>
                <Input
                  type="number"
                  placeholder="0,00"
                  value={openRegisterAmount}
                  onChange={(e) => setOpenRegisterAmount(e.target.value)}
                  data-testid="open-register-amount"
                />
              </div>
              <Button
                className="w-full font-heading uppercase tracking-widest"
                onClick={handleOpenRegister}
                data-testid="open-register-btn"
              >
                Abrir Caixa
              </Button>
              <Button
                type="button"
                variant="outline"
                className="w-full"
                onClick={handleReprintLastClose}
                data-testid="reprint-closed-register-btn"
              >
                <Receipt className="h-4 w-4 mr-2" />
                Reimprimir último fechamento
              </Button>
            </CardContent>
          </Card>
          <Card className="mt-4">
            <CardContent className="pt-4">
              <HistoricoCaixa atualizar={historicoVersao} />
            </CardContent>
          </Card>
          <FinancialModulesPanel />        
        </div>
      </Layout>
    );
  }   
    return (
    <Layout title="Caixa">
      <div
        className="space-y-4 sm:space-y-6"
        data-testid="cashier-page"
      >
        <OnlineOrderAlert alerts={onlineAlerts} status={liveStatus} onOpen={openAlertedOrder} />
        <FinancialModulesPanel />
        <Calculator open={calcOpen} onOpenChange={setCalcOpen} onUse={applyCalculatorValue} />
        <CashierItemsDialog
          open={itemsMode === 'counter'}
          mode="counter"
          onOpenChange={open => { if (!open) setItemsMode(null); }}
          onDone={async created => {
            // Venda de balcão: já abre a cobrança da venda criada.
            await fetchData();
            selectOrder(created);
          }}
        />

        {/* CABEÇALHO OPERACIONAL DO CAIXA */}
        {/* Informações financeiras ocultas dos clientes */}

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-card px-4 py-3">

          <div className="space-y-1">
            <h2 className="font-heading text-lg font-semibold">
              Frente de Caixa
            </h2>

            <p className="text-xs text-muted-foreground">
              Atendimento, comandas e recebimentos
            </p>
          </div>

          <Badge
            variant="outline"
            className="border-green-500/40 text-green-600"
          >
            Caixa aberto
          </Badge>

        </div>

        {/* ÁREA PRINCIPAL DO CAIXA */}

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 sm:gap-6">

          {/* Lista de comandas abertas */}
          <div className="lg:col-span-2">
            <Card>
              <CardHeader className="pb-2 sm:pb-4">
                <div className="flex justify-between items-center gap-2 flex-wrap">

                  <CardTitle className="font-heading text-lg sm:text-xl">
                    Comandas Abertas
                  </CardTitle>

                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setCalcOpen(true)}
                    title="Atalho: F2"
                    data-testid="calculator-btn"
                  >
                    Calculadora (F2)
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setItemsMode('counter')}
                    disabled={!register}
                    title={register ? '' : 'Abra o caixa para vender no balcão'}
                    data-testid="counter-sale-btn"
                  >
                    <Plus className="h-4 w-4 mr-1" />
                    Venda de balcão
                  </Button>
                  <Button
                    size="sm"
                    variant="default"
                    onClick={openOnlineOrderDialog}
                    data-testid="new-online-order-btn"
                  >
                    <Plus className="h-4 w-4 mr-1" />
                    Novo Pedido Online
                  </Button>

                </div>
              </CardHeader>

              <CardContent className="space-y-3">
                <Input
                  placeholder="Buscar comanda, mesa ou pedido online..."
                  value={orderSearch}
                  onChange={(e) => setOrderSearch(e.target.value)}
                  data-testid="cashier-order-search"
                />

                {orders.length === 0 ? (
                  <p className="text-center text-muted-foreground py-8">
                    Nenhuma comanda aberta
                  </p>
                ) : filteredOrders.length === 0 ? (
                  <p className="text-center text-muted-foreground py-8">
                    Nenhuma comanda encontrada
                  </p>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 sm:gap-4">
                    {filteredOrders.map((order) => (
                      <Card
                        key={order.id}
                        className={cn(
                          'cursor-pointer card-hover touch-target',
                          selectedOrderId === order.id && 'ring-2 ring-primary'
                        )}
                        onClick={() => selectOrder(order)}
                        data-testid={`order-card-${order.id}`}
                      >
                        <CardContent className="p-3 sm:p-4">
                          <div className="flex justify-between items-start mb-2 gap-2">
                            <div className="min-w-0 space-y-1">
                              <OrderHeader order={order} size="sm" />
                              {isOnlineOrder(order) && <OnlineOrderBadge order={order} showCode={false} />}
                            </div>
                            <span className="text-xs text-muted-foreground shrink-0">
                              {formatDate(order.created_at)}
                            </span>
                          </div>

                          <div className="space-y-1 mb-2">
                            {(order.items || []).slice(0, 3).map((item) => (
                              <div
                                key={item.id}
                                className="flex justify-between gap-2 text-xs sm:text-sm"
                              >
                                <span className="truncate">
                                  {item.quantity}x {itemDisplayName(item)}
                                </span>
                                <span>
                                  {formatCurrency(item.unit_price * item.quantity)}
                                </span>
                              </div>
                            ))}
                            {(order.items || []).length > 3 && (
                              <p className="text-xs text-muted-foreground">
                                +{order.items.length - 3} itens...
                              </p>
                            )}
                          </div>

                          {Number(order.discount_total) > 0 && (
                            <p className="pt-2 border-t text-xs text-muted-foreground" data-testid="order-card-discount">
                              Subtotal {formatCurrency(order.subtotal)}
                              {' · '}Desconto −{formatCurrency(order.discount_total)}
                              {Number(order.delivery_fee_gross) > 0 && ` · Entrega +${formatCurrency(order.delivery_fee_gross)}`}
                              {Number(order.platform_service_fee) > 0 && ` · Taxa +${formatCurrency(order.platform_service_fee)}`}
                            </p>
                          )}
                          <div className="pt-2 border-t flex justify-between items-center">
                            <span className="font-medium text-sm">Total:</span>
                            <span className="text-base sm:text-lg font-bold text-primary">
                              {formatCurrency(order.total)}
                            </span>
                          </div>
                          {Number(order.paid_amount) > 0 && (
                            <p className="text-xs flex justify-between" data-testid={`order-card-paid-${order.id}`}>
                              <span className="text-green-700">Pago {formatCurrency(order.paid_amount)}</span>
                              <span className="font-bold text-red-700">
                                Falta {formatCurrency(orderSummary(order).remaining)}
                              </span>
                            </p>
                          )}
                        </CardContent>
                      </Card>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Painel de pagamento individual */}
          <div>
            {selectedOrder ? (
              <Card className="sticky top-20">
                <CardHeader className="pb-2">
                  <div className="flex justify-between items-center gap-2">
                    <CardTitle className="font-heading text-lg">
                      {orderTitle(selectedOrder)}
                    </CardTitle>
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={clearSelection}
                    >
                      <X className="h-4 w-4" />
                    </Button>
                  </div>
                </CardHeader>

                <CardContent className="space-y-3 sm:space-y-4">
                  <ScrollArea className="h-48 sm:h-64 border rounded p-2">
                    {(selectedOrder.items || []).map((item) => {
                      const isCancelled = item.status === 'cancelled';

                      return (
                        <div
                          key={item.id}
                          className={cn(
                            'flex justify-between items-center gap-2 text-xs sm:text-sm py-1',
                            isCancelled && 'opacity-60 line-through'
                          )}
                          data-testid={`cashier-item-row-${item.id}`}
                        >
                          <span className="flex-1 min-w-0">
                            <span className="block truncate">
                              {item.quantity}x {itemDisplayName(item)}
                            </span>
                            <ItemOptions item={item} className="text-[11px] text-muted-foreground" />
                            {item.notes && (
                              <span className="block text-[11px] text-muted-foreground">
                                Obs.: {item.notes}
                              </span>
                            )}
                            {item.unlinked && (
                              <span className="block text-[10px] font-bold text-fuchsia-700">
                                ITEM SEM LIGAÇÃO (ligue em Configurações › NostFood)
                              </span>
                            )}
                            {isCancelled && (
                              <Badge
                                variant="destructive"
                                className="text-[10px]"
                                data-testid={`item-cancelled-badge-${item.id}`}
                              >
                                CANCELADO
                              </Badge>
                            )}
                            <ItemBillingInfo item={item} />
                            {isSalonBilling(selectedOrder) && (
                              <ItemBillingActions
                                order={selectedOrder}
                                item={item}
                                disabled={closingOrder}
                                onCourtesy={setCourtesyItem}
                                onDiscount={setDiscountItem}
                                onChanged={refreshBilling}
                              />
                            )}
                          </span>

                          <span className="shrink-0">
                            {formatCurrency(item.unit_price * item.quantity)}
                          </span>

                          {!isCancelled && (
                            <Button
                              variant="ghost"
                              size="icon"
                              className="h-6 w-6 shrink-0 text-destructive hover:bg-destructive/10"
                              onClick={() => openCancelItem(item)}
                              title="Cancelar este item"
                              data-testid={`cancel-item-btn-${item.id}`}
                            >
                              <X className="h-3.5 w-3.5" />
                            </Button>
                          )}
                        </div>
                      );
                    })}
                  </ScrollArea>

                  {/* Totais */}
                  {hasPlatformBreakdown(selectedOrder) ? (
                    <PlatformTotals order={selectedOrder} />
                  ) : (
                    <BillingSummary order={selectedOrder} />
                  )}

                  <PartialPaymentsList order={selectedOrder} isAdmin={isAdmin} onChanged={refreshBilling} />
                  {isSalonBilling(selectedOrder) && !selectedOrder.is_closed && (
                    <TaxaServicoControle order={selectedOrder} onDone={refreshBilling} disabled={closingOrder} />
                  )}
                  {isSalonBilling(selectedOrder) && !selectedOrder.is_closed && (
                    <Button
                      variant="outline"
                      size="sm"
                      className="w-full"
                      disabled={closingOrder}
                      onClick={() => setItemsMode('add')}
                      data-testid="cashier-add-items-btn"
                    >
                      <Plus className="h-4 w-4 mr-2" />
                      Adicionar itens
                    </Button>
                  )}
                  {isSalonBilling(selectedOrder) && !selectedOrder.is_closed && (
                    <div className="grid grid-cols-2 gap-2">
                      <Button variant="outline" size="sm" disabled={closingOrder}
                        onClick={() => setMoveMode('merge')} data-testid="merge-order-btn">
                        Juntar comanda
                      </Button>
                      <Button variant="outline" size="sm" disabled={closingOrder || !selectedOrder.table_id}
                        onClick={() => setMoveMode('table')} data-testid="move-table-btn">
                        Transferir / juntar mesa
                      </Button>
                    </div>
                  )}
                  <MergeOrderDialog
                    open={moveMode === 'merge'}
                    onOpenChange={open => { if (!open) setMoveMode(null); }}
                    order={selectedOrder}
                    orders={orders}
                    onDone={async merged => { await fetchData(); selectOrder(merged); }}
                  />
                  <TableMoveDialog
                    open={moveMode === 'table'}
                    onOpenChange={open => { if (!open) setMoveMode(null); }}
                    table={tables.find(t => t.id === selectedOrder.table_id)}
                    tables={tables}
                    canMerge
                    onDone={() => refreshBilling()}
                  />
                  {isSalonBilling(selectedOrder) && !selectedOrder.is_closed && amountDue > 0 && (
                    <Button
                      variant="outline"
                      size="sm"
                      className="w-full border-green-600 text-green-700 hover:bg-green-600/10"
                      disabled={closingOrder || !register}
                      title={register ? '' : 'Abra o caixa para receber pagamentos'}
                      onClick={() => setPartialOpen(true)}
                      data-testid="partial-payment-btn"
                    >
                      Receber parte da conta
                    </Button>
                  )}
                  {isSalonBilling(selectedOrder) && !selectedOrder.is_closed && amountDue > 0 && (
                    <SplitBill
                      order={selectedOrder}
                      register={register}
                      onChanged={refreshBilling}
                      onUseLastPart={(amount) => {
                        setPayments([{ id: Date.now(), method: 'cash', amount }]);
                        toast.info('Última parte no pagamento: escolha a forma e feche a conta');
                      }}
                    />
                  )}
                  <CashierItemsDialog
                    open={itemsMode === 'add'}
                    mode="add"
                    order={selectedOrder}
                    onOpenChange={open => { if (!open) setItemsMode(null); }}
                    onDone={refreshBilling}
                  />
                  <PartialPaymentDialog
                    order={selectedOrder}
                    open={partialOpen}
                    onOpenChange={setPartialOpen}
                    onDone={refreshBilling}
                  />
                  <CourtesyDialog
                    order={selectedOrder}
                    item={courtesyItem}
                    onClose={() => setCourtesyItem(null)}
                    onDone={refreshBilling}
                  />
                  <DiscountDialog
                    order={selectedOrder}
                    item={discountItem}
                    isAdmin={isAdmin}
                    onClose={() => setDiscountItem(null)}
                    onDone={refreshBilling}
                  />

                  {selectedOrder.external_source === 'nostfood' && (
                    <div className="rounded border p-3 text-xs sm:text-sm space-y-1" data-testid="cashier-delivery-info">
                      <p className="font-bold">
                        Pedido {orderDisplayLabel(selectedOrder)}
                        {selectedOrder.customer_name ? ` · ${selectedOrder.customer_name}` : ''}
                      </p>
                      <CustomerPhone order={selectedOrder} />
                      {selectedOrder.address && <p>Endereço: {selectedOrder.address}</p>}
                      <p>
                        Pagamento: {selectedOrder.payment_method || 'não informado'} ·{' '}
                        <strong>
                          {isCollectOnDelivery(selectedOrder) ? 'COBRAR NA ENTREGA' : 'PAGO ONLINE (repasse)'}
                        </strong>
                      </p>
                    </div>
                  )}

                  {selectedOrder.external_source !== 'nostfood' && (selectedOrder.customer_phone || selectedOrder.origin === 'web') && (
                    <div className="rounded border p-3 text-xs sm:text-sm space-y-1" data-testid="cashier-site-customer">
                      {selectedOrder.customer_name && <p className="font-bold">{selectedOrder.customer_name}</p>}
                      <CustomerPhone order={selectedOrder} />
                      {siteOrderLines(selectedOrder).filter(line => !/^(Cliente|Telefone): /.test(line)).map(line => (
                        <p key={line} className={line.startsWith('TROCO') ? 'font-bold' : undefined}>{line}</p>
                      ))}
                    </div>
                  )}

                  <CopySiteOrderLink order={selectedOrder} />
                  <TrocoDelivery order={selectedOrder} register={register} onDone={refreshBilling} />

                  {isAdmin && owesCash(selectedOrder) && !selectedOrder.is_closed && (
                    <Button
                      variant="outline"
                      size="sm"
                      className="w-full border-destructive text-destructive hover:bg-destructive/10"
                      disabled={closingOrder}
                      onClick={async () => {
                        const reason = window.prompt(
                          `Pedido ${orderDisplayLabel(selectedOrder)}: o cliente não pagou?\n` +
                          'Informe o motivo (obrigatório). O pedido sai do caixa e não conta como venda.',
                          ''
                        );
                        if (!reason || !reason.trim()) return;
                        try {
                          await nostfoodAPI.notReceived(selectedOrder.id, reason.trim());
                          toast.success('Pedido marcado como não recebido');
                          clearSelection();
                          await fetchData();
                        } catch (e) {
                          const detail = e?.response?.data?.detail;
                          toast.error(typeof detail === 'string' ? detail : 'Erro ao marcar como não recebido');
                        }
                      }}
                      data-testid="not-received-btn"
                    >
                      Não recebido (cliente não pagou)
                    </Button>
                  )}

                  {!selectedOrder.is_closed && (
                    <Button
                      variant="outline"
                      size="sm"
                      className="w-full border-yellow-500 text-yellow-700 hover:bg-yellow-500/10"
                      onClick={() => setObservationOpen(true)}
                      data-testid="add-observation-btn"
                    >
                      📢 Adicionar observação (cozinha/bar)
                    </Button>
                  )}
                  {!selectedOrder.is_closed && (
                    <AddObservationDialog
                      order={selectedOrder}
                      open={observationOpen}
                      onOpenChange={setObservationOpen}
                      onSent={fetchData}
                    />
                  )}

                  {/* Dinheiro na entrega do site: o quadro "Dinheiro na entrega" (TrocoDelivery) cuida do pagamento. */}
                  {pagaEmDinheiroNaEntrega(selectedOrder) ? null : isPlatformSettled(selectedOrder) ? (
                    <div className="rounded border border-blue-500/30 bg-blue-500/5 p-3 text-sm">
                      <strong>Pagamento via plataforma</strong>
                      <p>Valor bruto: {formatCurrency(selectedOrder.total)}</p>
                      <p>Não registrar dinheiro, PIX ou cartão do caixa. Aguardando repasse.</p>
                    </div>
                  ) : (
                    <>
                  {/* Formas de pagamento */}
                  <div className="space-y-2">
                    <Label className="text-sm">Pagamento</Label>
                    {payments.map((payment, idx) => (
                      <PaymentRow
                        key={payment.id}
                        payment={payment}
                        index={idx}
                        onUpdate={updatePayment}
                        onRemove={removePayment}
                        canRemove={payments.length > 1}
                      />
                    ))}
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={addPayment}
                      className="w-full"
                      disabled={closingOrder}
                    >
                      <Plus className="h-4 w-4 mr-2" />
                      Dividir
                    </Button>
                  </div>

                  <div className="flex justify-between font-bold text-sm">
                    <span>{Number(selectedOrder.paid_amount) > 0 ? 'Pagamentos (falta pagar):' : 'Total Pagamentos:'}</span>
                    <span
                      className={cn(
                        getTotalPayments + 0.001 >= amountDue
                          ? 'text-green-600'
                          : 'text-red-600'
                      )}
                    >
                      {formatCurrency(getTotalPayments)}
                    </span>
                  </div>

                  {payments.some(p => p.method === 'cash' && Number(p.amount) > 0) && (() => {
                    const cashDue = payments.filter(p => p.method === 'cash').reduce((t, p) => t + Number(p.amount || 0), 0);
                    const change = changeFor(cashReceived, cashDue);
                    return (
                      <div className="flex items-center gap-2 text-sm" data-testid="cash-received">
                        <span className="shrink-0">Recebido em dinheiro</span>
                        <Input
                          type="number"
                          step="0.01"
                          min="0"
                          value={cashReceived}
                          onChange={(e) => setCashReceived(e.target.value)}
                          data-testid="cash-received-input"
                        />
                        {change !== null && (
                          <strong className="shrink-0" data-testid="cash-received-change">Troco: {formatCurrency(change)}</strong>
                        )}
                      </div>
                    );
                  })()}
                  {getTotalPayments > amountDue + 0.001 && (
                    <div className="flex justify-between text-base sm:text-lg bg-muted p-2 rounded">
                      <span>Troco:</span>
                      <span className="font-bold">
                        {formatCurrency(
                          getTotalPayments - amountDue
                        )}
                      </span>
                    </div>
                  )}
                    </>
                  )}
                  {/* Impressão térmica da pré-conta */}
                  <div className="space-y-2 rounded-lg border p-3">
                    <Label className="text-sm font-medium">
                      Impressão da pré-conta
                    </Label>

                    <div className="flex flex-col sm:flex-row gap-2">
                      <Select
                        value={paperWidth}
                        onValueChange={(value) => {
                          setPaperWidth(value);
                          localStorage.setItem(
                            'gestorresto_receipt_width',
                            value
                          );
                        }}
                      >
                        <SelectTrigger className="w-full sm:w-28">
                          <SelectValue placeholder="Bobina" />
                        </SelectTrigger>

                        <SelectContent>
                          <SelectItem value="58">58 mm</SelectItem>
                          <SelectItem value="80">80 mm</SelectItem>
                        </SelectContent>
                      </Select>
                      <Button
                        type="button"
                        variant="outline"
                        className="flex-1"
                        disabled={closingOrder}
                        onClick={() => printPreBill(selectedOrder, paperWidth)}
                        data-testid="print-prebill-btn"
                      >
                        <Receipt className="h-4 w-4 mr-2" />
                        Imprimir pré-conta
                      </Button>
                    </div>
                  </div>

                  {!pagaEmDinheiroNaEntrega(selectedOrder) && (
                  <Button
                    className="w-full font-heading uppercase tracking-widest text-sm"
                    onClick={handleCloseOrder}
                    disabled={
                      closingOrder ||
                      (!isPlatformSettled(selectedOrder) &&
                        getTotalPayments + 0.001 < amountDue)
                    }
                    data-testid="close-order-btn"
                  >
                    <Receipt className="h-4 w-4 mr-2" />
                    {closingOrder
                      ? 'Finalizando...'
                      : isPlatformSettled(selectedOrder)
                        ? 'Finalizar Pedido Online — Aguardando Repasse'
                        : isCollectOnDelivery(selectedOrder)
                          ? 'Receber na Entrega e Fechar'
                          : 'Fechar Comanda'}
                  </Button>
                  )}

                  {/* Cortesia / Permuta */}
                  {!selectedOrder.is_comp ? (
                    <Button
                      variant="outline"
                      className="w-full text-xs border-purple-500/40 text-purple-600 hover:bg-purple-500/10"
                      onClick={async () => {
                        const reason = window.prompt(
                          'Motivo da cortesia/permuta:',
                          ''
                        );
                        if (!reason || !reason.trim()) return;

                        try {
                          const r = await fetch(
                            `${process.env.REACT_APP_BACKEND_URL}/api/orders/${selectedOrder.id}/comp`,
                            {
                              method: 'PATCH',
                              headers: {
                                'Content-Type': 'application/json',
                                Authorization: `Bearer ${localStorage.getItem('token')}`,
                              },
                              body: JSON.stringify({
                                is_comp: true,
                                comp_reason: reason.trim(),
                              }),
                            }
                          );

                          if (!r.ok) {
                            throw new Error(
                              (await r.json()).detail || 'Erro'
                            );
                          }

                          toast.success('Pedido marcado como cortesia');
                          await fetchData();
                        } catch (e) {
                          toast.error(e.message);
                        }
                      }}
                      data-testid="mark-comp-btn"
                    >
                      🎁 Marcar como Cortesia/Permuta
                    </Button>
                  ) : (
                    <div
                      className="p-2 rounded border border-purple-500/40 bg-purple-500/10 text-xs"
                      data-testid="comp-info"
                    >
                      <span className="font-bold text-purple-700">
                        🎁 CORTESIA
                      </span>
                      {selectedOrder.comp_reason && (
                        <span className="ml-2 text-muted-foreground">
                          — {selectedOrder.comp_reason}
                        </span>
                      )}
                    </div>
                  )}

                  {/* Cancelamento da comanda */}
                  <Button
                    variant="outline"
                    className="w-full text-xs border-destructive/40 text-destructive hover:bg-destructive/10"
                    onClick={async () => {
                      const reason = window.prompt(
                        'Motivo do cancelamento:',
                        ''
                      );
                      if (!reason || !reason.trim()) return;

                      const email = window.prompt(
                        'E-mail do administrador:',
                        ''
                      );
                      if (!email) return;

                      const password = window.prompt(
                        'Senha do administrador:',
                        ''
                      );
                      if (!password) return;

                      try {
                        const r = await fetch(
                          `${process.env.REACT_APP_BACKEND_URL}/api/orders/${selectedOrder.id}/cancel`,
                          {
                            method: 'PATCH',
                            headers: {
                              'Content-Type': 'application/json',
                              Authorization: `Bearer ${localStorage.getItem('token')}`,
                            },
                            body: JSON.stringify({
                              reason: reason.trim(),
                              admin_email: email.trim(),
                              admin_password: password,
                            }),
                          }
                        );

                        if (!r.ok) {
                          throw new Error(
                            (await r.json()).detail || 'Erro'
                          );
                        }

                        const res = await r.json();
                        toast.success(
                          `Comanda cancelada (autorizado por ${res.cancelled_by})`
                        );
                        clearSelection();
                        await fetchData();
                      } catch (e) {
                        toast.error(e.message);
                      }
                    }}
                    data-testid="cancel-order-btn"
                  >
                    ❌ Cancelar Comanda (exige admin)
                  </Button>
                </CardContent>
              </Card>
            ) : (
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="font-heading text-lg">
                    Operações
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <p className="text-sm text-muted-foreground text-center">
                    Selecione uma comanda
                  </p>

                  <div className="space-y-3 pt-4 border-t">
                    <Label className="text-sm">
                      Sangria / Reforço
                    </Label>
                    <Input
                      type="number"
                      placeholder="Valor"
                      value={movementAmount}
                      onChange={(e) => setMovementAmount(e.target.value)}
                    />
                    <Input
                      placeholder="Motivo"
                      value={movementReason}
                      onChange={(e) => setMovementReason(e.target.value)}
                    />

                    <div className="grid grid-cols-2 gap-2">
                      <Button
                        variant="outline"
                        onClick={handleWithdrawal}
                        className="text-red-600 text-xs sm:text-sm"
                      >
                        <Minus className="h-4 w-4 mr-1" />
                        Sangria
                      </Button>
                      <Button
                        variant="outline"
                        onClick={handleDeposit}
                        className="text-green-600 text-xs sm:text-sm"
                      >
                        <Plus className="h-4 w-4 mr-1" />
                        Reforço
                      </Button>
                    </div>

                                      {/* Prévia do Fechamento */}
                    <Button
                      variant="outline"
                      className="w-full text-sm"
                      onClick={handleCashPreview}
                      disabled={previewLoading || closeFlowBusy}
                      data-testid="preview-register-btn"
                    >
                      <Receipt className="h-4 w-4 mr-2" />
                      {previewLoading
                        ? 'Preparando prévia...'
                        : 'Prévia do Fechamento'}
                    </Button>

                    <Button
                      variant="outline"
                      className="w-full text-sm"
                      onClick={handleReprintLastClose}
                      data-testid="reprint-last-register-btn"
                    >
                      <Receipt className="h-4 w-4 mr-2" />
                      Reimprimir último fechamento
                    </Button>

                    {/* NostFood: a cobrar na entrega ainda pendentes (bloqueiam o fechamento) */}
                    {orders.filter(owesCash).length > 0 && (
                      <div className="rounded border border-amber-500 bg-amber-500/10 p-3 text-xs sm:text-sm space-y-1"
                        data-testid="pending-to-collect">
                        <p className="font-bold">A cobrar na entrega (pendentes)</p>
                        {orders.filter(owesCash).map(o => (
                          <button
                            key={o.id}
                            type="button"
                            className="w-full flex justify-between gap-2 text-left hover:underline"
                            onClick={() => selectOrder(o)}
                          >
                            <span className="truncate">
                              {orderTitle(o)} · {o.customer_name || 'cliente'} · {o.payment_method}
                            </span>
                            <span className="font-bold shrink-0">{formatCurrency(o.total)}</span>
                          </button>
                        ))}
                        <p className="text-muted-foreground">
                          O caixa só fecha depois de receber ou marcar “Não recebido”.
                        </p>
                      </div>
                    )}

                    {/* Fechamento definitivo do caixa */}
                    <Button
                      variant="destructive"
                      className="w-full text-sm"
                      onClick={handleCloseRegister}
                      disabled={previewLoading || closeFlowBusy}
                      data-testid="close-register-btn"
                    >
                      Fechar Caixa
                    </Button>
                  </div>
                </CardContent>
              </Card>
            )}
            <Card>
              <CardContent className="pt-4">
                <HistoricoCaixa atualizar={historicoVersao} />
              </CardContent>
            </Card>
          </div>
        </div>
      </div>

      {/* Confirmar a impressão ANTES de encerrar efetivamente o caixa */}
      <Dialog
        open={Boolean(preparedClosing)}
        onOpenChange={(open) => {
          if (!open && !closeFlowBusy) {
            setPreparedClosing(null);
            setPrintConfirmed(false);
          }
        }}
      >
        <DialogContent className="max-w-md" data-testid="confirm-close-register-dialog">
          <DialogHeader>
            <DialogTitle>Confirmar fechamento do caixa</DialogTitle>
            <DialogDescription>
              A prévia foi enviada à impressão. O caixa AINDA está aberto.
              Confira o papel e os valores antes de encerrar.
            </DialogDescription>
          </DialogHeader>
          {preparedClosing && (
            <div className="space-y-3 text-sm">
              <p><strong>Vendas presenciais:</strong> {formatCurrency(preparedClosing.total_sales)}</p>
              {Number(preparedClosing.employee_receipts?.total || 0) > 0 && (
                <p><strong>Recebimentos de funcionários (fora das vendas):</strong>{' '}
                  Dinheiro {formatCurrency(preparedClosing.employee_receipts.cash)} ·
                  Pix {formatCurrency(preparedClosing.employee_receipts.pix)} ·
                  Cartão {formatCurrency(preparedClosing.employee_receipts.card)}
                </p>
              )}
              <DezRetirados resumo={preparedClosing.service_fee_removed} />
              <TrocosPendentes resumo={preparedClosing.delivery_change_pending} />
              <ContagemGaveta esperado={preparedClosing.expected_cash} contado={contado} onContado={setContado}
                justificativa={justificativa} onJustificativa={setJustificativa} disabled={closeFlowBusy} />
              <p><strong>Comandas presenciais abertas:</strong> {preparedClosing.open_orders}</p>
              <label className="flex items-start gap-2 cursor-pointer rounded border p-3">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={printConfirmed}
                  onChange={(event) => setPrintConfirmed(event.target.checked)}
                  disabled={closeFlowBusy}
                  data-testid="print-confirmed-checkbox"
                />
                <span>Confirmei que o comprovante foi impresso e conferi os valores.</span>
              </label>
              <p className="text-xs text-muted-foreground">
                Se a impressão falhou, cancele. Nenhum fechamento será realizado.
              </p>
            </div>
          )}
          <DialogFooter className="gap-2">
            <Button variant="outline" disabled={closeFlowBusy}
              onClick={() => { setPreparedClosing(null); setPrintConfirmed(false); }}>
              Cancelar (manter caixa aberto)
            </Button>
            <Button
              variant="destructive"
              onClick={confirmCloseRegister}
              disabled={!printConfirmed || closeFlowBusy
                || !conferirContagem(preparedClosing?.expected_cash, contado, justificativa).pronto}
              data-testid="confirm-register-close-btn"
            >
              {closeFlowBusy ? 'Encerrando...' : 'Confirmar e encerrar caixa'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Dialog: Novo Pedido Online */}
      <Dialog open={onlineDialogOpen} onOpenChange={setOnlineDialogOpen}>
        <DialogContent
          className="max-w-lg"
          data-testid="online-order-dialog"
        >
          <DialogHeader>
            <DialogTitle>Novo Pedido Online</DialogTitle>
            <DialogDescription>
              Registre manualmente um pedido recebido em iFood,
              99Food ou outra plataforma. Não aplica taxa de serviço de 10%.
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <Label>Plataforma</Label>
                <Select
                  value={onlinePlatform}
                  onValueChange={setOnlinePlatform}
                >
                  <SelectTrigger data-testid="online-platform-select">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="ifood">iFood</SelectItem>
                    <SelectItem value="99food">99Food</SelectItem>
                    <SelectItem value="other">Outra</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label>Tipo</Label>
                <Select
                  value={onlineDeliveryType}
                  onValueChange={setOnlineDeliveryType}
                >
                  <SelectTrigger data-testid="online-delivery-select">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="delivery">Delivery</SelectItem>
                    <SelectItem value="pickup">Retirada</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className="space-y-1">
              <Label>Número do pedido externo</Label>
              <Input
                value={onlineExternalNumber}
                onChange={(e) =>
                  setOnlineExternalNumber(e.target.value)
                }
                placeholder="Ex.: 5678 ou #18"
                data-testid="online-external-number"
              />
            </div>

            <div className="space-y-1">
              <div className="flex justify-between items-center">
                <Label>Itens do pedido</Label>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={addOnlineItem}
                  data-testid="online-add-item-btn"
                >
                  <Plus className="h-3 w-3 mr-1" />
                  Item
                </Button>
              </div>

              <div className="space-y-2 max-h-64 overflow-y-auto">
                {onlineItems.map((it, idx) => (
                  <div
                    key={idx}
                    className="flex gap-2 items-start border rounded p-2"
                    data-testid={`online-item-row-${idx}`}
                  >
                    <div className="flex-1 space-y-1">
                      <Select
                        value={it.product_id}
                        onValueChange={(v) =>
                          updateOnlineItem(idx, 'product_id', v)
                        }
                      >
                        <SelectTrigger
                          data-testid={`online-item-product-${idx}`}
                        >
                          <SelectValue placeholder="Selecione o produto" />
                        </SelectTrigger>
                        <SelectContent className="max-h-60">
                          {onlineProducts.map((p) => (
                            <SelectItem key={p.id} value={p.id}>
                              {p.name} — {formatCurrency(p.price)}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>

                      <Input
                        placeholder="Observação (opcional)"
                        value={it.notes || ''}
                        onChange={(e) =>
                          updateOnlineItem(idx, 'notes', e.target.value)
                        }
                        data-testid={`online-item-notes-${idx}`}
                      />
                    </div>

                    <Input
                      type="number"
                      min={1}
                      className="w-16"
                      value={it.quantity}
                      onChange={(e) =>
                        updateOnlineItem(idx, 'quantity', e.target.value)
                      }
                      data-testid={`online-item-qty-${idx}`}
                    />

                    {onlineItems.length > 1 && (
                      <Button
                        size="icon"
                        variant="ghost"
                        onClick={() => removeOnlineItem(idx)}
                        data-testid={`online-item-remove-${idx}`}
                      >
                        <X className="h-4 w-4" />
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            </div>

            <div className="flex justify-between items-center pt-2 border-t">
              <span className="text-sm text-muted-foreground">
                Total (sem taxa)
              </span>
              <span
                className="font-bold text-lg"
                data-testid="online-order-total"
              >
                {formatCurrency(onlineTotal)}
              </span>
            </div>
          </div>

          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setOnlineDialogOpen(false)}
              disabled={onlineSubmitting}
              data-testid="online-cancel-btn"
            >
              Voltar
            </Button>
            <Button
              onClick={submitOnlineOrder}
              disabled={onlineSubmitting}
              data-testid="online-submit-btn"
            >
              {onlineSubmitting ? 'Enviando...' : 'Criar pedido'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Dialog: Cancelamento individual de item */}
      <Dialog
        open={!!cancelItemState}
        onOpenChange={(open) => {
          if (!open) closeCancelItem();
        }}
      >
        <DialogContent
          className="max-w-md"
          data-testid="cancel-item-dialog"
        >
          <DialogHeader>
            <DialogTitle>Cancelar item</DialogTitle>
            <DialogDescription>
              {cancelItemState?.item && (
                <>
                  <strong>
                    {cancelItemState.item.product_name}
                  </strong>
                  {' '}— atualmente{' '}
                  {cancelItemState.item.quantity}x{' '}
                  {formatCurrency(cancelItemState.item.unit_price)}.
                </>
              )}
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-3">
            <div className="space-y-1">
              <Label>Quantidade a cancelar</Label>
              <Input
                type="number"
                min={1}
                max={cancelItemState?.item?.quantity || 1}
                value={cancelQty}
                onChange={(e) => setCancelQty(e.target.value)}
                data-testid="cancel-item-qty"
              />

              {cancelItemState?.item && (
                <p className="text-[11px] text-muted-foreground">
                  Máx.: {cancelItemState.item.quantity}.
                  {' '}Restarão{' '}
                  {Math.max(
                    0,
                    (cancelItemState.item.quantity || 0) -
                    (parseInt(cancelQty, 10) || 0)
                  )}x ativos.
                </p>
              )}
            </div>

            <div className="space-y-1">
              <Label>Motivo do cancelamento</Label>
              <Input
                value={cancelReason}
                onChange={(e) => setCancelReason(e.target.value)}
                placeholder="Ex.: cliente desistiu"
                data-testid="cancel-item-reason"
              />
            </div>

            {cancelItemState?.item?.stock_deducted && (
              <div className="space-y-1 rounded border border-amber-500/40 bg-amber-500/10 p-2">
                <Label className="text-amber-800">
                  Estoque já foi baixado — Devolver ao estoque?
                </Label>

                <div className="flex gap-4 text-sm">
                  <label className="flex items-center gap-1 cursor-pointer">
                    <input
                      type="radio"
                      name="restore"
                      checked={cancelRestore === 'yes'}
                      onChange={() => setCancelRestore('yes')}
                      data-testid="cancel-item-restore-yes"
                    />
                    Sim
                  </label>

                  <label className="flex items-center gap-1 cursor-pointer">
                    <input
                      type="radio"
                      name="restore"
                      checked={cancelRestore === 'no'}
                      onChange={() => setCancelRestore('no')}
                      data-testid="cancel-item-restore-no"
                    />
                    Não
                  </label>
                </div>
              </div>
            )}

            <div className="pt-2 border-t space-y-2">
              <Label className="text-xs uppercase tracking-wide text-muted-foreground">
                Autorização do administrador
              </Label>

              <Input
                type="email"
                placeholder="E-mail do admin"
                value={cancelAdminEmail}
                onChange={(e) =>
                  setCancelAdminEmail(e.target.value)
                }
                autoComplete="off"
                data-testid="cancel-item-admin-email"
              />

              <Input
                type="password"
                placeholder="Senha do admin"
                value={cancelAdminPassword}
                onChange={(e) =>
                  setCancelAdminPassword(e.target.value)
                }
                autoComplete="new-password"
                data-testid="cancel-item-admin-password"
              />
            </div>
          </div>

          <DialogFooter>
            <Button
              variant="outline"
              onClick={closeCancelItem}
              disabled={cancelSubmitting}
              data-testid="cancel-item-cancel-btn"
            >
              Voltar
            </Button>

            <Button
              variant="destructive"
              onClick={submitCancelItem}
              disabled={cancelSubmitting}
              data-testid="cancel-item-confirm-btn"
            >
              {cancelSubmitting
                ? 'Cancelando...'
                : 'Confirmar cancelamento'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Layout>
  );
}
 
