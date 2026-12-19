// Carrossel de destaques do topo do cardápio (design Main/Desktop).
// Produtos com "Destaque no site" ligado no Cardápio do Gestor; sem nenhum, não aparece.
// Passa sozinho a cada 6 s (para ao tocar, ao passar o mouse e com "reduzir movimento").
import React, { useEffect, useRef, useState } from 'react';
import { money } from '../escolhas';
import LogoEmaus from './LogoEmaus';

export const INTERVALO_MS = 6000;
export const destaquesDe = (produtos) => (produtos || []).filter(p => p.featured === true);

const reduzMovimento = () =>
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

function Seta({ dir }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={dir === 'esq' ? 'M15 5l-7 7 7 7' : 'M9 5l7 7-7 7'} />
    </svg>
  );
}

export default function Destaques({ produtos, onPedir }) {
  const lista = destaquesDe(produtos);
  const [atual, setAtual] = useState(0);
  const [parado, setParado] = useState(false);
  const toque = useRef(null);
  const total = lista.length;
  const i = total ? atual % total : 0;

  useEffect(() => {
    if (total < 2 || parado || reduzMovimento()) return undefined;
    const id = setInterval(() => setAtual(a => (a + 1) % total), INTERVALO_MS);
    return () => clearInterval(id);
  }, [total, parado]);

  if (!total) return null;
  const ir = (n) => { setParado(true); setAtual((n + total) % total); };
  const p = lista[i];

  return (
    <section className="loja-destaques" aria-roledescription="carrossel" aria-label="Destaques"
      data-testid="destaques" onMouseEnter={() => setParado(true)} onFocus={() => setParado(true)}
      onTouchStart={(e) => { setParado(true); toque.current = e.touches[0].clientX; }}
      onTouchEnd={(e) => {
        const dx = e.changedTouches[0].clientX - (toque.current ?? 0);
        if (Math.abs(dx) > 40) ir(i + (dx < 0 ? 1 : -1));
        toque.current = null;
      }}>
      <div className="loja-destaque" role="group" aria-roledescription="slide"
        aria-label={`${i + 1} de ${total}: ${p.name}`} data-testid={`destaque-${p.id}`}>
        <div className="loja-destaque-foto">
          {p.image_url ? <img src={p.image_url} alt="" /> : <LogoEmaus tamanho={72} />}
        </div>
        <div className="loja-destaque-info">
          <div className="loja-destaque-texto">
            <span className="loja-destaque-selo" data-testid="destaque-selo">{p.featured_label || 'DESTAQUE'}</span>
            <span className="loja-destaque-titulo">{p.name}</span>
            <span className="loja-destaque-sub">
              {money(p.price)}{p.accompaniment ? ` · acompanha ${p.accompaniment}` : ''}
            </span>
          </div>
          <button type="button" className="loja-destaque-pedir" onClick={() => onPedir(p)}
            aria-label={`Pedir ${p.name}`} data-testid="destaque-pedir">Pedir</button>
        </div>
        {total > 1 && (
          <>
            <button type="button" className="loja-destaque-seta esq" onClick={() => ir(i - 1)}
              aria-label="Destaque anterior"><Seta dir="esq" /></button>
            <button type="button" className="loja-destaque-seta dir" onClick={() => ir(i + 1)}
              aria-label="Próximo destaque"><Seta dir="dir" /></button>
          </>
        )}
      </div>
      {total > 1 && (
        <div className="loja-destaque-pontos">
          {lista.map((d, n) => (
            <button key={d.id} type="button" onClick={() => ir(n)} aria-label={`Ver destaque ${n + 1} de ${total}`}
              aria-current={n === i ? 'true' : undefined} data-testid={`destaque-ponto-${n}`}>
              <span className={n === i ? 'ativo' : ''} />
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
