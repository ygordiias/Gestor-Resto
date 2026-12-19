import React from 'react';
import { batchLines } from '../lib/kitchenBatches';

/** Hora do envio deste lote (e a do app, em pedido de plataforma), no cartão do KDS. */
export default function BatchLines({ batch, now }) {
  return batchLines(batch, now).map(line => <p key={line} className="text-xs opacity-90" data-testid="kds-batch-line">{line}</p>);
}
