// Aviso "Fechado agora · abre sexta às 19:00" (texto, nunca só cor).
// Some quando a loja está aberta ou sem horário configurado.
import React from 'react';
import { Clock } from 'lucide-react';

export const storeIsClosed = (config) => config?.store_status?.is_open === false;

export default function StoreStatusBanner({ config }) {
  if (!storeIsClosed(config)) return null;
  return (
    <div role="status" className="mx-4 my-3 rounded-lg p-3 text-sm font-semibold flex items-center gap-2"
      style={{ background: '#3b2a11', color: '#fbbf24' }} data-testid="store-closed">
      <Clock size={18} aria-hidden="true" />
      <span>{config.store_status.label}. Não estamos recebendo pedidos agora.</span>
    </div>
  );
}
