import React from 'react';
import { MessageCircle } from 'lucide-react';
import { formatarTelefone, telefoneValido, whatsappDoCliente } from '../lib/telefone';

/** Telefone do cliente no caixa, com botão do WhatsApp. O servidor só manda o telefone para
 *  caixa e admin; pedido antigo sem telefone não mostra nada. */
export default function CustomerPhone({ order }) {
  if (!order?.customer_phone) return null;
  const link = whatsappDoCliente(order);
  return (
    <div className="flex flex-wrap items-center justify-between gap-2" data-testid="customer-phone">
      <span>Telefone: <strong>{telefoneValido(order.customer_phone)
        ? formatarTelefone(order.customer_phone) : order.customer_phone}</strong></span>
      {link && (
        <a href={link} target="_blank" rel="noopener noreferrer" data-testid="customer-whatsapp"
          className="inline-flex h-9 items-center gap-2 rounded-md bg-emerald-600 px-3 text-sm font-medium text-white hover:bg-emerald-700">
          <MessageCircle className="h-4 w-4" aria-hidden="true" /> Abrir WhatsApp
        </a>
      )}
    </div>
  );
}
