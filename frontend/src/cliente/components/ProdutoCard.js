// Card do cardápio: nome, 2 a 3 linhas de descrição, preço e foto grande. Tocar abre a folha do
// produto. memo: rolar ou buscar não redesenha todos.
import React, { memo } from 'react';
import { money } from '../escolhas';
import Foto from './Foto';

export function Preco({ product }) {
  const promo = product.original_price > product.price;
  return (
    <span className="loja-preco">
      {promo && <><span className="loja-so-leitor">De</span><s>{money(product.original_price)}</s><span className="loja-so-leitor">por</span></>}
      <strong>{money(product.price)}</strong>
    </span>
  );
}

function ProdutoCard({ product, onOpen }) {
  const promo = product.original_price > product.price;
  const texto = product.description || (product.accompaniment ? `Acompanha ${product.accompaniment}` : '');
  return (
    <button type="button" className="loja-card" onClick={() => onOpen(product)} data-testid={`product-${product.id}`}>
      <span className="loja-card-info">
        {promo && <span className="loja-promo" data-testid={`promo-${product.id}`}>PROMO</span>}
        <span className="loja-card-nome">{product.name}</span>
        {texto && <span className="loja-card-texto">{texto}</span>}
        <Preco product={product} />
      </span>
      <span className="loja-card-quadro">
        <Foto url={product.image_url} className="loja-card-foto" logo={56} testId={`sem-foto-${product.id}`} />
        <span className="loja-card-mais" aria-hidden="true">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round"><path d="M12 5v14M5 12h14" /></svg>
        </span>
      </span>
    </button>
  );
}
export default memo(ProdutoCard);
