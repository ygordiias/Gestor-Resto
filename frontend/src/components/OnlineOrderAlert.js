import React from 'react';
import { BellRing } from 'lucide-react';
import { Button } from './ui/button';
import { OrderHeader } from './OrderHeader';
import { ConnectionIndicator } from './ConnectionIndicator';
import { SoundButton } from './KdsNotices';
import { formatCurrency } from '../lib/utils';

const resumo = (order) => {
  const itens = (order.items || []).filter((i) => i.status !== 'cancelled')
    .reduce((n, i) => n + (Number(i.quantity) || 0), 0);
  return [
    order.delivery_type === 'delivery' ? 'Entrega' : 'Retirada',
    `${itens} ${itens === 1 ? 'item' : 'itens'}`,
    formatCurrency(order.total),
  ].join(' · ');
};

/** Faixa do Caixa: situação da conexão, do som e os pedidos online que acabaram de chegar.
 *  Sem `onOpen` (caixa ainda fechado), o aviso só tem "Ciente". */
export default function OnlineOrderAlert({ alerts, status, onOpen }) {
  const { fresh, dismiss, sound } = alerts;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <ConnectionIndicator status={status} />
        <SoundButton sound={sound} />
      </div>
      {fresh.length > 0 && (
        <section
          role="alert"
          data-testid="online-order-alert"
          className="rounded-lg border-2 border-yellow-500 bg-yellow-300 p-3 text-slate-950 sm:p-4"
        >
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <p className="flex items-center gap-2 text-lg font-bold">
              <BellRing className="h-6 w-6 shrink-0" />
              {fresh.length === 1 ? 'Chegou pedido online' : `Chegaram ${fresh.length} pedidos online`}
            </p>
            {fresh.length > 1 && (
              <Button size="sm" variant="secondary" onClick={() => dismiss(fresh.map((o) => o.id))}>
                Ciente de todos
              </Button>
            )}
          </div>
          <ul className="space-y-2">
            {fresh.map((order) => (
              <li
                key={order.id}
                data-testid={`online-order-alert-${order.id}`}
                className="flex flex-wrap items-center justify-between gap-3 rounded-md bg-slate-900 p-3 text-white"
              >
                <div className="min-w-0 space-y-1">
                  <OrderHeader order={order} size="sm" />
                  <p className="text-sm">{resumo(order)}</p>
                </div>
                <div className="flex gap-2">
                  {onOpen && (
                    <Button className="min-h-11" onClick={() => { dismiss([order.id]); onOpen(order); }}>
                      Ver pedido
                    </Button>
                  )}
                  <Button className="min-h-11" variant="secondary" onClick={() => dismiss([order.id])}>
                    Ciente
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
