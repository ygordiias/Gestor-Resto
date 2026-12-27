// Barra "Ver sacola" acima das abas (aparece com algo na sacola).
import React from 'react';
import { useNavigate } from 'react-router-dom';
import { loja } from '../rotas';
import { money } from '../escolhas';

export default function CarrinhoFlutuante({ count, total }) {
  const navigate = useNavigate();
  if (count === 0) return null;
  return (
    <div className="loja-ver-sacola-faixa">
      <button type="button" className="loja-ver-sacola" onClick={() => navigate(loja('/carrinho'))} data-testid="cart-float-btn">
        <span><span data-testid="cart-badge">{count}</span> {count === 1 ? 'item' : 'itens'}</span>
        <span>Ver sacola · {money(total)}</span>
      </button>
    </div>
  );
}
