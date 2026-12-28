// Cardápio público (produtos e categorias), lido uma vez e usado pelo Início e pelo Cardápio.
import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';

const API = process.env.REACT_APP_BACKEND_URL;
const VAZIO = { products: [], categories: [], combo: null, loading: false, erro: false, recarregar: () => {} };
const Ctx = createContext(VAZIO);

export function CardapioProvider({ children }) {
  const [dados, setDados] = useState({ products: [], categories: [], combo: null, loading: true, erro: false });
  const [leitura, setLeitura] = useState(0);
  useEffect(() => {
    let vivo = true;
    fetch(`${API}/api/public/cardapio`)
      .then(r => { if (r.ok === false) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then(d => { if (vivo) setDados({ products: d.products || [], categories: d.categories || [], combo: d.combo || null, loading: false, erro: false }); })
      .catch(() => { if (vivo) setDados({ products: [], categories: [], combo: null, loading: false, erro: true }); });
    return () => { vivo = false; };
  }, [leitura]);
  const valor = useMemo(() => ({
    ...dados,
    recarregar: () => { setDados(d => ({ ...d, loading: true, erro: false })); setLeitura(n => n + 1); },
  }), [dados]);
  return <Ctx.Provider value={valor}>{children}</Ctx.Provider>;
}

export const useCardapio = () => useContext(Ctx);
