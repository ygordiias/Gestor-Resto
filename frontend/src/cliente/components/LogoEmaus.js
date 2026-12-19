// Logo do EMAÚS usado no topo e no lugar da foto de produto sem imagem.
// Provisório (monograma "E"): quando chegar o arquivo oficial, troque só este componente.
import React from 'react';

export default function LogoEmaus({ tamanho = 40, className = '' }) {
  return (
    <svg className={`loja-logo ${className}`} width={tamanho} height={tamanho} viewBox="0 0 48 48"
      role="img" aria-label="Logo EMAÚS" data-testid="logo-emaus">
      <rect width="48" height="48" rx="14" style={{ fill: 'var(--loja-destaque, #C2410C)' }} />
      <text x="24" y="33" textAnchor="middle" fill="#FFFFFF" fontSize="26" fontWeight="800"
        style={{ fontFamily: 'var(--loja-fonte-titulo, system-ui, sans-serif)' }}>E</text>
    </svg>
  );
}
