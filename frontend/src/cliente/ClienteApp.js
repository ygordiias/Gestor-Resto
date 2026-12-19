import React, { useState, useCallback, useEffect } from 'react';
import { Routes, Route, Navigate, useLocation } from 'react-router-dom';
import CardapioPage from './pages/CardapioPage';
import SacolaPage from './pages/SacolaPage';
import PontosPage from './pages/PontosPage';
import ConfirmacaoPage from './pages/ConfirmacaoPage';
import AcompanharPage from './pages/AcompanharPage';
import { lineKey, nomeComQuantidade, selectedOptions, unitPrice } from './escolhas';
import { LojaConfigProvider } from './LojaConfig';
import { loja } from './rotas';
import './emaus-theme.css';
import './loja-cardapio.css';
import { useDocumentoDaLoja } from './documentoDaLoja';

// Trocar de tela começa do topo (a sacola não abre no meio da página).
function AoTopo() {
  const { pathname } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  return null;
}

export default function ClienteApp() {
  useDocumentoDaLoja();
  const [cart, setCart] = useState([]);

  // Uma linha por combinação de produto + escolhas + observação (escolhas.lineKey).
  const addToCart = useCallback((product, { selected = {}, notes = '', quantity = 1 } = {}) => {
    const key = lineKey(product.id, selected, notes);
    setCart(prev => {
      if (prev.some(i => i.key === key)) {
        return prev.map(i => (i.key === key ? { ...i, quantity: i.quantity + quantity } : i));
      }
      return [...prev, {
        key,
        product_id: product.id,
        name: product.name,
        price: unitPrice(product, selected),
        quantity,
        image_url: product.image_url,
        choices: selected,
        notes,
        option_names: selectedOptions(product.option_groups, selected).map(nomeComQuantidade),
        accompaniment: product.accompaniment || null,
        product, // para "Editar" na sacola reabrir as escolhas
      }];
    });
  }, []);

  const removeLine = useCallback((key) => setCart(prev => prev.filter(i => i.key !== key)), []);

  // "Editar" na sacola: tira a linha antiga e põe a nova (que pode juntar com outra igual).
  const replaceLine = useCallback((key, product, opts) => {
    setCart(prev => prev.filter(i => i.key !== key));
    addToCart(product, opts);
  }, [addToCart]);


  const clearCart = useCallback(() => setCart([]), []);
  const cartCount = cart.reduce((sum, i) => sum + i.quantity, 0);
  const cartTotal = cart.reduce((sum, i) => sum + i.price * i.quantity, 0);

  return (
    <LojaConfigProvider>
    <div className="loja-app emaus-app">
      <AoTopo />
      <Routes>
        <Route
          path="/"
          element={
            <CardapioPage
              cartCount={cartCount}
              cartTotal={cartTotal}
              addToCart={addToCart}
            />
          }
        />
        <Route
          path="/carrinho"
          element={<div className="loja-coluna">
            <SacolaPage
              cart={cart}
              cartTotal={cartTotal}
              removeLine={removeLine}
              replaceLine={replaceLine}
              clearCart={clearCart}
            />
          </div>}
        />
        {/* A finalização agora fica na própria sacola (design). Links antigos continuam valendo. */}
        <Route path="/checkout" element={<Navigate to={loja('/carrinho')} replace />} />
        <Route path="/pontos" element={<div className="loja-coluna"><PontosPage /></div>} />
        <Route path="/confirmacao/:codigo" element={<div className="loja-coluna"><ConfirmacaoPage /></div>} />
        <Route path="/acompanhar/:codigo" element={<div className="loja-coluna"><AcompanharPage /></div>} />
      </Routes>
    </div>
    </LojaConfigProvider>
  );
}
