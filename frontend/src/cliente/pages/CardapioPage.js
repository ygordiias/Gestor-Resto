import React, { useState, useEffect } from 'react';
import ProdutoCard from '../components/ProdutoCard';
import CategoriaNav from '../components/CategoriaNav';
import CarrinhoFlutuante from '../components/CarrinhoFlutuante';
import FooterTecnoDias from '../components/FooterTecnoDias';
import StoreStatusBanner from '../components/StoreStatusBanner';
import ProdutoSheet from '../components/ProdutoSheet';
import { hasChoices } from '../escolhas';
import LojaCabecalho from '../components/LojaCabecalho';
import { useLojaConfig } from '../LojaConfig';
import { filtrarProdutos } from '../busca';
import Destaques from '../components/Destaques';
import SaudacaoCliente from '../components/SaudacaoCliente';
import AtalhoPontos from '../components/AtalhoPontos';

const API = process.env.REACT_APP_BACKEND_URL;

export default function CardapioPage({ cart, cartCount, addToCart }) {
  const [products, setProducts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [selectedCat, setSelectedCat] = useState(null);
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

  const filtered = filtrarProdutos(products, { categoria: selectedCat, busca: search });

  return (
    <div className="loja-pagina">
      <LojaCabecalho />
      <div className="loja-atalhos"><AtalhoPontos /></div>
      <SaudacaoCliente />

      <StoreStatusBanner config={config} />

      <Destaques produtos={products} onPedir={setOpen} />

      <div className="px-4 py-3">
        <label className="loja-busca mb-3">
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

        <CategoriaNav categories={categories} selected={selectedCat} onSelect={setSelectedCat} />
      </div>

      <main className="px-4 pb-24">
        {loading ? (
          <div className="text-center py-12" style={{ color: 'var(--emaus-text-muted)' }}>
            Carregando cardápio…
          </div>
        ) : filtered.length === 0 ? (
          <div className="text-center py-12" style={{ color: 'var(--emaus-text-muted)' }}>
            Nenhum produto encontrado
          </div>
        ) : (
          <div className="loja-grade-produtos">
            {filtered.map(p => (
              <ProdutoCard key={p.id} product={p} onOpen={setOpen}
                onAdd={(product) => (hasChoices(product) ? setOpen(product) : addToCart(product))} />
            ))}
          </div>
        )}
      </main>

      {open && <ProdutoSheet product={open} onClose={() => setOpen(null)} onAdd={addToCart} />}

      <CarrinhoFlutuante count={cartCount} />
      <FooterTecnoDias />
    </div>
  );
}
