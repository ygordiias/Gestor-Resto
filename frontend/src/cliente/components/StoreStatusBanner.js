// Aviso "Fechado agora · abre sexta às 19:00" (texto, nunca só cor).
// Some quando a loja está aberta ou sem horário configurado.
import React from 'react';
import { Clock } from 'lucide-react';
import { situacao } from '../horario';

export const storeIsClosed = (config, agora = Date.now()) => situacao(config, agora)?.aberto === false;

export default function StoreStatusBanner({ config }) {
  const st = situacao(config);
  if (!st || st.aberto) return null;
  return (
    <div role="status" className="loja-aviso-fechado" data-testid="store-closed">
      <Clock size={18} aria-hidden="true" />
      <span>{st.label}. Não estamos recebendo pedidos agora.</span>
    </div>
  );
}
