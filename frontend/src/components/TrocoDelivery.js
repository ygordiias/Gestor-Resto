// Delivery do site pago em dinheiro: "Saiu para entrega" tira o troco da gaveta e
// "Motoboy voltou" recebe o dinheiro e fecha o pedido (o servidor valida: troco_delivery.py).
import React, { useState } from 'react';
import { Button } from './ui/button';
import { ordersAPI } from '../lib/api';
import { formatCurrency } from '../lib/utils';
import { apiError, formatTime } from '../lib/billing';
import { toast } from 'sonner';

const c = (v) => Math.round(Number(v || 0) * 100);

export function pagaEmDinheiroNaEntrega(order) {
  return Boolean(order) && order.source === 'online' && order.origin === 'web' && !order.external_source
    && order.delivery_type === 'delivery' && order.payment_method === 'cash';
}

// {troco, recebido} em R$: troco = "troco para" − total; recebido = "troco para" ou o total exato.
export function contasDoTroco(order) {
  const total = c(order?.total);
  const para = order?.change_for ? c(order.change_for) : 0;
  return { troco: Math.max(0, para - total) / 100, recebido: (para > total ? para : total) / 100 };
}

export function TrocoDelivery({ order, register, onDone }) {
  const [ocupado, setOcupado] = useState(false);
  if (!pagaEmDinheiroNaEntrega(order) || order.is_closed || order.status === 'cancelled') return null;
  const dc = order.delivery_cash;
  const { troco, recebido } = contasDoTroco(order);
  const rodar = async (fn, ok) => {
    setOcupado(true);
    try {
      await fn();
      toast.success(ok);
      await onDone?.();
    } catch (e) {
      toast.error(apiError(e, 'Não foi possível registrar'));
      if (e?.response?.status === 409) await onDone?.(); // já fechado por outro caixa: atualiza a tela
    } finally {
      setOcupado(false);
    }
  };
  return (
    <div className="rounded border p-3 space-y-2 text-xs sm:text-sm" data-testid="troco-delivery">
      <p className="font-bold">Dinheiro na entrega</p>
      <p>Total {formatCurrency(order.total)}
        {order.change_for ? ` · troco para ${formatCurrency(order.change_for)}` : ' · sem troco'}
      </p>
      {!dc && (
        <>
          <p data-testid="troco-levar">Levar de troco: <strong>{formatCurrency(troco)}</strong></p>
          <Button className="w-full" disabled={ocupado || !register} data-testid="troco-saiu"
            title={register ? '' : 'Abra o caixa para entregar o troco'}
            onClick={() => rodar(() => ordersAPI.deliveryDispatch(order.id),
              troco > 0 ? `Troco de ${formatCurrency(troco)} saiu da gaveta` : 'Saída para entrega registrada')}>
            {troco > 0 ? `Saiu para entrega · tirar ${formatCurrency(troco)} da gaveta` : 'Saiu para entrega'}
          </Button>
        </>
      )}
      {dc?.status === 'out' && (
        <>
          <p className="text-amber-600" data-testid="troco-na-rua">
            Saiu às {formatTime(dc.out_at)} com {formatCurrency(dc.change_amount)} de troco ({dc.out_by_name}).
            Pendente até o motoboy voltar.
          </p>
          <Button className="w-full" disabled={ocupado || !register} data-testid="troco-voltou"
            onClick={() => rodar(() => ordersAPI.deliveryReturn(order.id),
              `${formatCurrency(recebido)} recebidos · pedido fechado`)}>
            Motoboy voltou · receber {formatCurrency(recebido)}
          </Button>
          <p className="text-muted-foreground">
            A entrega não deu certo? Cancele a comanda: o troco volta para a gaveta.
          </p>
        </>
      )}
    </div>
  );
}

// Fechamento do caixa: trocos que saíram e o motoboy ainda não trouxe o dinheiro.
export function TrocosPendentes({ resumo }) {
  if (!resumo || !resumo.count) return null;
  return (
    <div className="rounded border border-amber-600/50 p-2 space-y-1" data-testid="trocos-pendentes">
      <p><strong>Troco de delivery pendente:</strong> {resumo.count} · {formatCurrency(resumo.total)} fora da gaveta</p>
      <ul className="text-xs space-y-1">
        {resumo.items.map((i) => (
          <li key={i.order_id}>{i.label}{i.customer ? ` · ${i.customer}` : ''} · troco {formatCurrency(i.change)} · saiu às {formatTime(i.out_at)}</li>
        ))}
      </ul>
    </div>
  );
}
