import React, { useState, useCallback } from 'react';
import { Routes, Route, useNavigate } from 'react-router-dom';
import CardapioPage from './pages/CardapioPage';
import CarrinhoPage from './pages/CarrinhoPage';
import CheckoutPage from './pages/CheckoutPage';
import ConfirmacaoPage from './pages/ConfirmacaoPage';
import AcompanharPage from './pages/AcompanharPage';
import { lineKey, selectedOptions, unitPrice } from './escolhas';
import { LojaConfigProvider } from './LojaConfig';
import './emaus-theme.css';

export default function ClienteApp() {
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
        option_names: [
          ...selectedOptions(product.option_groups, selected).map(o => o.name),
          ...(product.accompaniment ? [`Acompanha ${product.accompaniment}`] : []),
        ],
      }];
    });
  }, []);

  const updateQuantity = useCallback((key, delta) => {
    setCart(prev =>
      prev
        .map(i => (i.key === key ? { ...i, quantity: i.quantity + delta } : i))
        .filter(i => i.quantity > 0)
    );
  }, []);

  const clearCart = useCallback(() => setCart([]), []);
  const cartCount = cart.reduce((sum, i) => sum + i.quantity, 0);
  const cartTotal = cart.reduce((sum, i) => sum + i.price * i.quantity, 0);

  return (
    <LojaConfigProvider>
    <div className="loja-app emaus-app">
      <Routes>
        <Route
          path="/"
          element={
            <CardapioPage
              cart={cart}
              cartCount={cartCount}
              addToCart={addToCart}
            />
          }
        />
        <Route
          path="/carrinho"
          element={<div className="loja-coluna">
            <CarrinhoPage
              cart={cart}
              cartTotal={cartTotal}
              updateQuantity={updateQuantity}
              clearCart={clearCart}
            />
          </div>}
        />
        <Route
          path="/checkout"
          element={<div className="loja-coluna">
            <CheckoutPage
              cart={cart}
              cartTotal={cartTotal}
              clearCart={clearCart}
            />
          </div>}
        />
        <Route path="/confirmacao/:codigo" element={<div className="loja-coluna"><ConfirmacaoPage /></div>} />
        <Route path="/acompanhar/:codigo" element={<div className="loja-coluna"><AcompanharPage /></div>} />
      </Routes>
    </div>
    </LojaConfigProvider>
  );
}
