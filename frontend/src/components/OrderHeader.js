import React from 'react';
import { orderIdentity } from '../lib/orderIdentity';

// Cabeçalho do pedido nos cards (Cozinha, Bar, Churrasqueira, Caixa e, depois,
// Expedição). O número aparece sempre, em destaque, no topo; o nome do cliente
// vem embaixo e nunca substitui o número. Regras em lib/orderIdentity.js.
const SIZES = {
  lg: { primary: 'text-2xl sm:text-3xl', secondary: 'text-sm', place: 'text-base sm:text-lg' },
  md: { primary: 'text-xl', secondary: 'text-xs', place: 'text-sm' },
  sm: { primary: 'text-base', secondary: 'text-xs', place: 'text-xs' },
};

// codigoGrande (Caixa): no pedido do site, o EM-0011 que o cliente fala é o grande e o Nº vem embaixo.
export function OrderHeader({ order, size = 'lg', showPlace = true, showCustomer = true, codigoGrande = false, className = '' }) {
  const base = orderIdentity(order);
  const trocar = codigoGrande && base.siteCode;
  const id = trocar ? { ...base, primary: base.siteCode, gestor: base.primary, siteCode: null } : base;
  const s = SIZES[size] || SIZES.lg;
  return (
    <div className={`min-w-0 space-y-0.5 ${className}`} data-testid="order-header">
      <p className={`${trocar ? 'text-2xl' : s.primary} font-black leading-tight break-words`} data-testid="order-header-number">
        {id.primary}
      </p>
      {id.fullNumber && (
        <p className={`${s.secondary} font-semibold opacity-90 break-all`} data-testid="order-header-full-number">
          {id.fullNumber}
        </p>
      )}
      {id.gestor && (
        <p className={`${s.secondary} font-bold`} data-testid="order-header-gestor">
          {id.gestor}
        </p>
      )}
      {showPlace && !id.platform && (
        <p className={`${s.place} font-bold`} data-testid="order-header-place">
          {id.place}
          {id.siteCode && <span className={`${s.secondary} font-semibold opacity-90`}> · {id.siteCode}</span>}
          {id.reference && <span className={`${s.secondary} font-semibold opacity-90`}> · Ref. {id.reference}</span>}
        </p>
      )}
      {showCustomer && id.customer && (
        <p className={`${s.secondary} font-semibold`} data-testid="order-header-customer">
          {id.customer}
        </p>
      )}
    </div>
  );
}

export default OrderHeader;
