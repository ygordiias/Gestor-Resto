// Cardápio: busca e categorias presas no topo, que acompanham a rolagem, e todos os produtos com preço.
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import ProdutoCard from '../components/ProdutoCard';
import CategoriaNav from '../components/CategoriaNav';
import FooterTecnoDias from '../components/FooterTecnoDias';
import StoreStatusBanner from '../components/StoreStatusBanner';
import SemCardapio from '../components/SemCardapio';
import { fotoDaCategoria, idDaSecao, montarSecoes, useSecaoVisivel } from '../secoes';
import { useCardapio } from '../Cardapio';
import { useLojaConfig } from '../LojaConfig';
import { filtrarProdutos } from '../busca';

const nada = () => {};

export default function CardapioPage({ onAbrir = nada, secaoInicial = null }) {
  const { products, categories, loading, erro, recarregar } = useCardapio();
  const [search, setSearch] = useState('');
  const config = useLojaConfig();
  const topo = useRef(null);
  const [alturaTopo, setAlturaTopo] = useState(200);

  const fotos = useMemo(() => new Map(montarSecoes(products, categories).map(s => [s.id, fotoDaCategoria(s.produtos)])), [products, categories]);
  const secoes = useMemo(
    () => montarSecoes(filtrarProdutos(products, { categoria: null, busca: search }), categories).map(s => ({ ...s, foto: fotos.get(s.id) })),
    [products, categories, search, fotos]);
  const { ativa, irPara } = useSecaoVisivel(secoes.map(s => s.id), alturaTopo);
  const abrir = useCallback((produto) => onAbrir(produto), [onAbrir]);

  // A seção para logo abaixo do que fica preso no topo (a altura muda com a largura da tela e o tamanho da letra).
  useLayoutEffect(() => {
    const medir = () => {
      const el = topo.current;
      if (!el?.offsetHeight) return;
      const altura = el.offsetHeight + (parseFloat(window.getComputedStyle(el).top) || 0);
      el.parentElement.style.setProperty('--topo-cardapio', `${altura}px`); // já vale para a rolagem do atalho
      setAlturaTopo(altura);
    };
    medir();
    window.addEventListener('resize', medir);
    return () => window.removeEventListener('resize', medir);
  }, [loading]);

  // Veio de um atalho do Início: abre já na categoria.
  const temSecoes = secoes.length > 0;
  const foi = useRef(false);
  useEffect(() => {
    if (!secaoInicial || !temSecoes || foi.current) return;
    foi.current = true;
    irPara(secaoInicial, true);
  }, [secaoInicial, temSecoes, irPara]);

  return (
    <div className="loja-pagina">
      <div ref={topo} className="loja-cardapio-topo">
        <h1 className="loja-titulo">Cardápio</h1>
        <label className="loja-busca">
          <span className="loja-so-leitor">Buscar no cardápio</span>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4"
            strokeLinecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" /></svg>
          <input type="search" placeholder="Buscar lanche, porção ou bebida" value={search}
            onChange={e => setSearch(e.target.value)} data-testid="search-input" />
        </label>
        <CategoriaNav categories={secoes} selected={ativa} onSelect={irPara} />
      </div>
      <StoreStatusBanner config={config} />

      <main className="loja-cardapio-lista">
        {loading ? (
          <div className="loja-vazio" role="status">Carregando cardápio…</div>
        ) : erro ? (
          <SemCardapio onTentar={recarregar} />
        ) : secoes.length === 0 ? (
          <div className="loja-vazio" role="status">Nenhum produto encontrado</div>
        ) : secoes.map(s => (
          <section key={s.id} id={idDaSecao(s.id)} className="loja-secao" aria-label={s.name} data-testid={`secao-${s.id}`}>
            <h2>{s.name}</h2>
            <div className="loja-secao-cards">
              {s.produtos.map(p => <ProdutoCard key={p.id} product={p} onOpen={abrir} />)}
            </div>
          </section>
        ))}
      </main>
      {!loading && !erro && <p className="loja-ilustrativa" data-testid="aviso-imagens">Imagens meramente ilustrativas</p>}
      <FooterTecnoDias />
    </div>
  );
}
