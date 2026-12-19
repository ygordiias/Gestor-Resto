// Card do cardápio (design Main no celular, Desktop no computador): foto, nome, 2 linhas de
// descrição e preço. Tocar abre a folha do produto. memo: rolar ou buscar não redesenha os ~150.
import React, { memo } from 'react';
import { money } from '../escolhas';
import LogoEmaus from './LogoEmaus';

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
      {product.image_url ? (
        <img src={product.image_url} alt="" className="loja-card-foto" width="96" height="96" loading="lazy" decoding="async" />
      ) : (
        <span className="loja-card-foto loja-sem-foto" data-testid={`sem-foto-${product.id}`}><LogoEmaus tamanho={48} /></span>
      )}
    </button>
  );
}
export default memo(ProdutoCard);
