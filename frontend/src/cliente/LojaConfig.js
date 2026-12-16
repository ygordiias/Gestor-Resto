// Configuração pública da loja (nome, WhatsApp, bairros, horário), lida uma vez para o site todo.
import React, { createContext, useContext, useEffect, useState } from 'react';

const API = process.env.REACT_APP_BACKEND_URL;
const Ctx = createContext(null);

export function nomeDaLoja(config) {
  return (config?.restaurant_name || '').trim();
}

export function LojaConfigProvider({ children }) {
  const [config, setConfig] = useState(null);
  useEffect(() => {
    let vivo = true;
    fetch(`${API}/api/public/config`).then(r => r.json()).then(c => { if (vivo) setConfig(c); }).catch(() => {});
    return () => { vivo = false; };
  }, []);
  useEffect(() => {
    const nome = nomeDaLoja(config);
    document.title = nome ? `${nome} · Cardápio` : 'Cardápio';
  }, [config]);
  return <Ctx.Provider value={config}>{children}</Ctx.Provider>;
}

export const useLojaConfig = () => useContext(Ctx);
