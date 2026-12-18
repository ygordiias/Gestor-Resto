import React from 'react';
import { Plus } from 'lucide-react';
import { money } from '../escolhas';
import LogoEmaus from './LogoEmaus';

// Tocar no cartão abre a folha do produto (escolhas e observação).
// O "+" adiciona direto quando o produto não tem escolhas.
export default function ProdutoCard({ product, onAdd, onOpen }) {
  const choices = (product.option_groups || []).length > 0;
  return (
    <div className="emaus-product-card emaus-fade-in" data-testid={`product-${product.id}`}>
      <button type="button" className="block w-full text-left" onClick={() => onOpen(product)}
        aria-label={`Ver ${product.name}`} data-testid={`open-${product.id}`}>
        {product.image_url ? (
          <img src={product.image_url} alt={product.name} className="emaus-product-img" loading="lazy" />
        ) : (
          <div className="emaus-product-img loja-sem-foto" data-testid={`sem-foto-${product.id}`}>
            <LogoEmaus tamanho={56} />
          </div>
        )}
        <div className="px-3 pt-3 pb-2">
          <h3 className="font-semibold text-sm" style={{ color: 'var(--emaus-cream)' }}>{product.name}</h3>
          {product.description && (
            <p className="text-xs mt-0.5" style={{ color: 'var(--emaus-text-muted)' }}>{product.description}</p>
          )}
          {product.accompaniment && (
            <p className="text-[11px] mt-0.5 font-semibold" style={{ color: 'var(--emaus-gold-light)' }}
              data-testid={`accompaniment-${product.id}`}>
              Acompanha {product.accompaniment}
            </p>
          )}
          {choices && (
            <p className="text-[11px] mt-0.5" style={{ color: 'var(--emaus-gold-light)' }}>Tem opções para escolher</p>
          )}
        </div>
      </button>
      <div className="px-3 pb-3 flex items-center justify-between">
        <span className="font-bold" style={{ color: 'var(--emaus-gold)' }}>{money(product.price)}</span>
        <button
          className="emaus-btn-primary"
          style={{ padding: '0.4rem 0.65rem', borderRadius: '8px', fontSize: '0.8rem' }}
          onClick={() => onAdd(product)}
          aria-label={choices ? `Escolher opções de ${product.name}` : `Adicionar ${product.name}`}
          data-testid={`add-${product.id}`}
        >
          <Plus size={16} />
        </button>
      </div>
    </div>
  );
}
