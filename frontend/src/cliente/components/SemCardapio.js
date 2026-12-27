// O cardápio não carregou (sem rede ou servidor fora): explica e deixa tentar de novo.
import React from 'react';

export default function SemCardapio({ onTentar }) {
  return (
    <div className="loja-vazio" role="alert" data-testid="sem-cardapio">
      <h2 className="loja-titulo">Não conseguimos abrir o cardápio</h2>
      <p>Confira a sua internet e tente de novo.</p>
      <button type="button" className="loja-botao" onClick={onTentar} data-testid="tentar-de-novo">Tentar de novo</button>
    </div>
  );
}
