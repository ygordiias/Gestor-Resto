// Atalho para "Seus pontos" (design: botão com estrela no topo e linha no resumo da sacola).
// Só o visual: mostra "Em breve", nunca um saldo.
import React from 'react';
import { useNavigate } from 'react-router-dom';
import { loja } from '../rotas';

export function Estrela() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinejoin="round" aria-hidden="true">
      <path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z" />
    </svg>
  );
}

export default function AtalhoPontos({ variante = 'topo' }) {
  const navigate = useNavigate();
  const ir = () => navigate(loja('/pontos'));
  if (variante === 'sacola') {
    return (
      <button type="button" className="loja-pontos-linha" onClick={ir} data-testid="pontos-sacola">
        <Estrela />Pontos nos pedidos diretos · em breve
      </button>
    );
  }
  return (
    <button type="button" className="loja-pontos-pilula" onClick={ir} data-testid="pontos-topo"
      aria-label="Seus pontos: em breve">
      <Estrela />Pontos <span className="loja-pontos-pilula-breve">Em breve</span>
    </button>
  );
}
