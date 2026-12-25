// Vitrine de destaques do Início.
// Produtos com "Destaque no site" ligado no Cardápio do Gestor; sem nenhum, não aparece.
// Passa sozinha a cada 6 s. Pausa com o dedo, o mouse ou o foco em cima; para de vez quando a pessoa
// escolhe um destaque (ponto, seta ou arrastar) e com "reduzir movimento". O visual fica em loja-cardapio.css.
import React, { useEffect, useRef, useState } from 'react';
import { money } from '../escolhas';
import LogoEmaus from './LogoEmaus';

export const INTERVALO_MS = 6000;
const ARRASTO_MINIMO = 40;
export const destaquesDe = (produtos) => (produtos || []).filter(p => p.featured === true);

// Cada formato de foto tem um enquadramento próprio no CSS, para o lanche aparecer inteiro.
export function formatoDaFoto(largura, altura) {
  const r = largura / altura;
  if (r > 1.15) return 'deitada';
  return r < 0.9 ? 'em-pe' : 'quadrada';
}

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

function Foto({ url, prioridade }) {
  const [estado, setEstado] = useState(''); // '' carregando · formato da foto · 'erro'
  if (!url || estado === 'erro') {
    return <div className="loja-vitrine-logo"><LogoEmaus tamanho={72} /></div>;
  }
  return (
    <div className={`loja-vitrine-foto ${estado}`}>
      <img className="loja-vitrine-fundo" src={url} alt="" />
      <div className="loja-vitrine-quadro">
        <img src={url} alt="" draggable="false" decoding="async" fetchPriority={prioridade}
          onLoad={e => setEstado(formatoDaFoto(e.currentTarget.naturalWidth || 1, e.currentTarget.naturalHeight || 1))}
          onError={() => setEstado('erro')} />
      </div>
    </div>
  );
}

// "Sansão - A Força Bruta": o nome grande e o resto como frase curta.
export function nomeEFrase(nome) {
  const [titulo, ...resto] = (nome || '').split(' - ');
  return { titulo, frase: resto.join(' - ') };
}

function Slide({ p, ativo, classe, rotulo, onPedir }) {
  const { titulo, frase } = nomeEFrase(p.name);
  const linha = frase || (p.accompaniment ? `acompanha ${p.accompaniment}` : '');
  return (
    <div className={`loja-vitrine-slide ${classe}`} role="group" aria-roledescription="slide" aria-label={rotulo}
      aria-hidden={ativo ? undefined : 'true'} inert={!ativo} data-testid={ativo ? `destaque-${p.id}` : undefined}>
      <Foto key={p.image_url || ''} url={p.image_url} prioridade={ativo ? 'high' : 'low'} />
      <div className="loja-vitrine-info">
        <span className="loja-vitrine-selo" data-testid={ativo ? 'destaque-selo' : undefined}>
          {p.featured_label || 'DESTAQUE'}
        </span>
        <span className="loja-vitrine-titulo">{titulo}</span>
        {linha && <span className="loja-vitrine-sub">{linha}</span>}
        <div className="loja-vitrine-compra">
          <span className="loja-vitrine-preco">{money(p.price)}</span>
          <button type="button" className="loja-vitrine-pedir" onClick={() => onPedir(p)}
            aria-label={`Pedir ${p.name}`} data-testid={ativo ? 'destaque-pedir' : undefined}>Pedir</button>
        </div>
      </div>
    </div>
  );
}

export default function Destaques({ produtos, onPedir, carregando = false }) {
  const lista = destaquesDe(produtos);
  const total = lista.length;
  const [troca, setTroca] = useState({ atual: 0, anterior: null, sentido: 1 });
  const [escolheu, setEscolheu] = useState(false);
  const [segurando, setSegurando] = useState(false);
  const [lado, setLado] = useState(0); // vizinho que aparece ao arrastar: -1 anterior, 1 próximo
  const palco = useRef(null);
  const toque = useRef(null);
  const i = total ? troca.atual % total : 0;
  const andando = total > 1 && !escolheu && !segurando && !reduzMovimento();

  const mudar = (destino, sentido, partida = 0) => {
    const n = (destino + total) % total;
    if (n === i) return;
    palco.current?.style.setProperty('--partida', `${partida}px`);
    setTroca({ atual: n, anterior: i, sentido });
  };

  useEffect(() => {
    if (!andando) return undefined;
    const id = setTimeout(() => mudar(i + 1, 1), INTERVALO_MS);
    return () => clearTimeout(id);
  }, [andando, i, total]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!total) {
    return carregando
      ? <div className="loja-destaques" aria-hidden="true" data-testid="destaques-carregando"><div className="loja-vitrine" /></div>
      : null;
  }

  const ir = (n, sentido, partida) => { setEscolheu(true); mudar(n, sentido, partida); };
  const arrastar = (dx) => palco.current?.style.setProperty('--arrasto', `${dx}px`);

  const aoTocar = (e) => {
    setSegurando(true);
    if (total > 1) toque.current = { x: e.touches[0].clientX, y: e.touches[0].clientY, dx: 0, eixo: null };
  };
  const aoMover = (e) => {
    const t = toque.current;
    if (!t) return;
    const dx = e.touches[0].clientX - t.x;
    const dy = e.touches[0].clientY - t.y;
    if (!t.eixo && Math.hypot(dx, dy) > 8) t.eixo = Math.abs(dx) > Math.abs(dy) ? 'x' : 'y';
    if (t.eixo !== 'x') return; // rolando a página
    t.dx = dx;
    arrastar(dx);
    setLado(dx < 0 ? 1 : -1);
  };
  const aoSoltar = (e) => {
    const t = toque.current;
    toque.current = null;
    setSegurando(false);
    setLado(0);
    arrastar(0);
    if (t?.eixo === 'x' && e.type === 'touchend' && Math.abs(t.dx) > ARRASTO_MINIMO) {
      const s = t.dx < 0 ? 1 : -1;
      ir(i + s, s, t.dx);
    }
  };

  const proximo = (i + 1) % total;
  const vizinho = lado ? (i + lado + total) % total : null;
  const classeDe = (n) => {
    if (n === i) return `atual${lado ? ' arrastando' : ''}${troca.anterior !== null ? ' entrando' : ''}`;
    if (n === vizinho) return `vizinho ${lado > 0 ? 'depois' : 'antes'}`;
    return n === troca.anterior ? 'saindo' : 'proximo';
  };

  return (
    <section className="loja-destaques" aria-roledescription="carrossel" aria-label="Destaques" data-testid="destaques"
      onMouseEnter={() => setSegurando(true)} onMouseLeave={() => setSegurando(false)}
      onFocus={() => setSegurando(true)} onBlur={() => setSegurando(false)}
      onTouchStart={aoTocar} onTouchMove={aoMover} onTouchEnd={aoSoltar} onTouchCancel={aoSoltar}>
      <div className={`loja-vitrine${total > 1 ? ' varios' : ''}${segurando ? ' pausada' : ''}`} ref={palco}
        style={{ '--sentido': troca.sentido, '--intervalo': `${INTERVALO_MS}ms` }}>
        {/* Só ficam na tela o atual, o que está saindo e o próximo (já baixando a foto). */}
        {lista.map((p, n) => ([i, proximo, troca.anterior, vizinho].includes(n) ? (
          <Slide key={p.id} p={p} ativo={n === i} classe={classeDe(n)} rotulo={`${n + 1} de ${total}: ${p.name}`}
            onPedir={onPedir} />
        ) : null))}
        {total > 1 && (
          <div className="loja-vitrine-controles">
            <div className="loja-vitrine-pontos">
              {lista.map((d, n) => (
                <button key={d.id} type="button" onClick={() => ir(n, n > i ? 1 : -1)}
                  aria-label={`Ver destaque ${n + 1} de ${total}`}
                  aria-current={n === i ? 'true' : undefined} data-testid={`destaque-ponto-${n}`}>
                  <span><i className={n === i && andando ? 'andando' : ''} /></span>
                </button>
              ))}
            </div>
            <button type="button" className="loja-vitrine-seta" onClick={() => ir(i - 1, -1)}
              aria-label="Destaque anterior"><Seta dir="esq" /></button>
            <button type="button" className="loja-vitrine-seta" onClick={() => ir(i + 1, 1)}
              aria-label="Próximo destaque"><Seta dir="dir" /></button>
          </div>
        )}
      </div>
    </section>
  );
}
