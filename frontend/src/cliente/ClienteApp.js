import React, { useState, useCallback, useEffect, useLayoutEffect, useRef } from 'react';
import { Routes, Route, Navigate, useLocation, useParams } from 'react-router-dom';
import InicioPage from './pages/InicioPage';
import CardapioPage from './pages/CardapioPage';
import CuponsPage from './pages/CuponsPage';
import SacolaPage from './pages/SacolaPage';
import PontosPage from './pages/PontosPage';
import AcompanharPage from './pages/AcompanharPage';
import Abas, { abaDoCaminho } from './components/Abas';
import CarrinhoFlutuante from './components/CarrinhoFlutuante';
import ProdutoSheet from './components/ProdutoSheet';
import { Certo } from './components/Icones';
import { lineKey, nomeComQuantidade, precoComCombo, selectedOptions, unitPrice } from './escolhas';
import { LojaConfigProvider } from './LojaConfig';
import { CardapioProvider } from './Cardapio';
import { FidelidadeProvider } from './FidelidadeProvider';
import { MAXIMO_POR_ITEM } from './sacola';
import { lerDados } from './dadosCliente';
import { loja } from './rotas';
import './emaus-theme.css';
import './loja-cardapio.css';
import './loja-app.css';
import { useDocumentoDaLoja } from './documentoDaLoja';

const AVISO_MS = 2200;

// A confirmação virou a própria página de acompanhar. Links antigos continuam valendo.
function ConfirmacaoAntiga() {
  const { codigo } = useParams();
  return <Navigate to={loja(`/acompanhar/${codigo}`)} replace />;
}

export default function ClienteApp() {
  useDocumentoDaLoja();
  const { pathname, state } = useLocation();
  const [cart, setCart] = useState([]);
  const [aberto, setAberto] = useState(null); // produto da folha
  const [tipo, setTipo] = useState(() => (lerDados()?.delivery_type === 'retirada' ? 'retirada' : 'delivery'));
  const [aviso, setAviso] = useState('');
  const relogio = useRef(null);
  const rascunho = useRef(null); // o que já foi digitado na sacola, enquanto a página está aberta

  // Trocar de tela começa do topo (a sacola não abre no meio da página).
  // Antes dos efeitos da tela nova, que pode rolar até uma categoria.
  useLayoutEffect(() => { window.scrollTo(0, 0); setAviso(''); }, [pathname]);
  useEffect(() => () => clearTimeout(relogio.current), []);
  const avisar = useCallback((texto) => {
    clearTimeout(relogio.current);
    setAviso(texto);
    relogio.current = setTimeout(() => setAviso(''), AVISO_MS);
  }, []);

  // Uma linha por combinação de produto + escolhas + observação (escolhas.lineKey).
  const addToCart = useCallback((product, { selected = {}, notes = '', quantity = 1, combo = null } = {}) => {
    const key = lineKey(product.id, selected, notes, combo);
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
        combo, // bebida do "Transformar em combo" ou null
        option_names: selectedOptions(product.option_groups, selected).map(nomeComQuantidade),
        accompaniment: product.accompaniment || null,
        product, // para "Editar" na sacola reabrir as escolhas
      }];
    });
  }, []);
  const adicionar = useCallback((product, opts) => { addToCart(product, opts); avisar(`${product.name} na sacola`); }, [addToCart, avisar]);

  const removeLine = useCallback((key) => setCart(prev => prev.filter(i => i.key !== key)), []);
  const changeQuantity = useCallback((key, delta) => setCart(prev => prev
    .map(i => (i.key === key ? { ...i, quantity: Math.min(MAXIMO_POR_ITEM, i.quantity + delta) } : i))
    .filter(i => i.quantity > 0)), []);

  // "Editar" na sacola: tira a linha antiga e põe a nova (que pode juntar com outra igual).
  const replaceLine = useCallback((key, product, opts) => {
    setCart(prev => prev.filter(i => i.key !== key));
    addToCart(product, opts);
  }, [addToCart]);

  const clearCart = useCallback(() => setCart([]), []);
  const cartCount = cart.reduce((sum, i) => sum + i.quantity, 0);
  const cartTotal = cart.reduce((sum, i) => sum + precoComCombo(i.price, i.combo) * i.quantity, 0);
  const aba = abaDoCaminho(pathname);
  const comBarra = cartCount > 0 && aba !== null && aba !== 'sacola';

  return (
    <LojaConfigProvider>
    <CardapioProvider>
    <FidelidadeProvider>
    <div className={`loja-app emaus-app${comBarra ? ' com-sacola' : ''}`}>
      <div className="loja-tela" key={pathname}>
      <Routes>
        <Route path="/" element={<InicioPage onAbrir={setAberto} tipo={tipo} onTipo={setTipo} />} />
        <Route path="/cardapio" element={<CardapioPage onAbrir={setAberto} secaoInicial={state?.secao || null} />} />
        <Route path="/cupons" element={<CuponsPage onAviso={avisar} />} />
        <Route path="/pontos" element={<PontosPage onAviso={avisar} />} />
        <Route
          path="/carrinho"
          element={<div className="loja-coluna">
            <SacolaPage
              cart={cart}
              cartTotal={cartTotal}
              removeLine={removeLine}
              changeQuantity={changeQuantity}
              replaceLine={replaceLine}
              clearCart={clearCart}
              tipoInicial={tipo}
              onTipo={setTipo}
              rascunho={rascunho}
            />
          </div>}
        />
        {/* A finalização agora fica na própria sacola (design). Links antigos continuam valendo. */}
        <Route path="/checkout" element={<Navigate to={loja('/carrinho')} replace />} />
        <Route path="/confirmacao/:codigo" element={<ConfirmacaoAntiga />} />
        <Route path="/acompanhar/:codigo" element={<div className="loja-coluna"><AcompanharPage /></div>} />
        <Route path="*" element={<Navigate to={loja()} replace />} />
      </Routes>
      </div>
      <div role="status" className="loja-aviso-rapido">{aviso && <div data-testid="aviso-rapido"><Certo t={20} />{aviso}</div>}</div>
      {comBarra && <CarrinhoFlutuante count={cartCount} total={cartTotal} />}
      <Abas atual={aba} quantidade={cartCount} />
      {aberto && <ProdutoSheet product={aberto} onClose={() => setAberto(null)} onAdd={adicionar} />}
    </div>
    </FidelidadeProvider>
    </CardapioProvider>
    </LojaConfigProvider>
  );
}
