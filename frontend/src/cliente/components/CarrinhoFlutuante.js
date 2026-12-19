// Barra "Ver sacola" presa embaixo (design Main).
import React from 'react';
import { useNavigate } from 'react-router-dom';
import { loja } from '../rotas';
import { money } from '../escolhas';

export default function CarrinhoFlutuante({ count, total }) {
  const navigate = useNavigate();
  if (count === 0) return null;
  return (
    <button type="button" className="loja-ver-sacola" onClick={() => navigate(loja('/carrinho'))} data-testid="cart-float-btn">
      <span className="loja-ver-sacola-esq">
        <span className="loja-ver-sacola-qtd" data-testid="cart-badge">{count}</span>Ver sacola
      </span>
      <span>{money(total)}</span>
    </button>
  );
}
