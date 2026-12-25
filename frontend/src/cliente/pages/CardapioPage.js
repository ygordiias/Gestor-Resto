import React, { useState, useEffect, useMemo, useCallback } from 'react';
import ProdutoCard from '../components/ProdutoCard';
import CategoriaNav from '../components/CategoriaNav';
import CarrinhoFlutuante from '../components/CarrinhoFlutuante';
import FooterTecnoDias from '../components/FooterTecnoDias';
import StoreStatusBanner from '../components/StoreStatusBanner';
import ProdutoSheet from '../components/ProdutoSheet';
import PedidoEmAndamento from '../components/PedidoEmAndamento';
import { idDaSecao, montarSecoes, useSecaoVisivel } from '../secoes';
import LojaCabecalho from '../components/LojaCabecalho';
import { useLojaConfig } from '../LojaConfig';
import { filtrarProdutos } from '../busca';
import Destaques from '../components/Destaques';
import SaudacaoCliente from '../components/SaudacaoCliente';
import AtalhoPontos from '../components/AtalhoPontos';

const API = process.env.REACT_APP_BACKEND_URL;

export default function CardapioPage({ cartCount, cartTotal, addToCart }) {
  const [products, setProducts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const config = useLojaConfig();
  const [open, setOpen] = useState(null);

  useEffect(() => {
    fetch(`${API}/api/public/cardapio`)
      .then(r => r.json())
      .then(data => {
        setProducts(data.products || []);
        setCategories(data.categories || []);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const secoes = useMemo(
    () => montarSecoes(filtrarProdutos(products, { categoria: null, busca: search }), categories),
    [products, categories, search]);
  const { ativa, irPara } = useSecaoVisivel(secoes.map(s => s.id));
  const abrir = useCallback((produto) => setOpen(produto), []);

  return (
    <div className="loja-pagina">
      <LojaCabecalho />
      <div className="loja-atalhos"><AtalhoPontos /></div>
      <SaudacaoCliente />
      <PedidoEmAndamento />

      <StoreStatusBanner config={config} />

      <Destaques produtos={products} carregando={loading} onPedir={setOpen} />
      <p className="loja-ilustrativa" data-testid="aviso-imagens">Imagens meramente ilustrativas.</p>

      <div className="px-4 py-3">
        <label className="loja-busca">
          <span className="loja-so-leitor">Buscar no cardápio</span>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
            strokeLinecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" /></svg>
          <input
            type="search"
            placeholder="Buscar no cardápio…"
            value={search}
            onChange={e => setSearch(e.target.value)}
            data-testid="search-input"
          />
        </label>
      </div>

      <CategoriaNav categories={secoes} selected={ativa} onSelect={irPara} />

      <main className="loja-cardapio-lista">
        {loading ? (
          <div className="loja-vazio">Carregando cardápio…</div>
        ) : secoes.length === 0 ? (
          <div className="loja-vazio">Nenhum produto encontrado</div>
        ) : secoes.map(s => (
          <section key={s.id} id={idDaSecao(s.id)} className="loja-secao" aria-label={s.name} data-testid={`secao-${s.id}`}>
            <h2>{s.name}</h2>
            <div className="loja-secao-cards">
              {s.produtos.map(p => <ProdutoCard key={p.id} product={p} onOpen={abrir} />)}
            </div>
          </section>
        ))}
      </main>

      {open && <ProdutoSheet product={open} onClose={() => setOpen(null)} onAdd={addToCart} />}

      <CarrinhoFlutuante count={cartCount} total={cartTotal} />
      <FooterTecnoDias />
    </div>
  );
}
