// Barra de categorias com foto: rola para o lado e acompanha a seção visível.
import React, { useEffect, useRef } from 'react';
import Foto from './Foto';

export const menosMovimento = () =>
  typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

export default function CategoriaNav({ categories, selected, onSelect }) {
  const barra = useRef(null);
  useEffect(() => {
    const nav = barra.current;
    const chip = nav?.querySelector('[aria-current="true"]');
    if (!chip || !nav.scrollTo) return;
    nav.scrollTo({ left: chip.offsetLeft - (nav.clientWidth - chip.offsetWidth) / 2, behavior: menosMovimento() ? 'auto' : 'smooth' });
  }, [selected]);
  if (!categories.length) return null;
  return (
    <nav ref={barra} className="loja-categorias" aria-label="Categorias" data-testid="category-nav">
      {categories.map(cat => (
        <button key={cat.id} type="button" className="loja-categoria" aria-current={selected === cat.id ? 'true' : undefined}
          onClick={() => onSelect(cat.id)} data-testid={`cat-${cat.id}`}>
          <Foto url={cat.foto} className="loja-categoria-foto" logo={40} />{cat.name}
        </button>
      ))}
    </nav>
  );
}
