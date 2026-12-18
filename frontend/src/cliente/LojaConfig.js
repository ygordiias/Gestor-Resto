// Configuração pública da loja (nome, WhatsApp, bairros, horário), lida uma vez para o site todo.
import React, { createContext, useContext, useEffect, useState } from 'react';
import { proximaVirada } from './horario';

const API = process.env.REACT_APP_BACKEND_URL;
const Ctx = createContext(null);
export const RELER_MS = 5 * 60 * 1000; // relê a configuração de 5 em 5 min e logo depois de abrir/fechar

export function nomeDaLoja(config) {
  return (config?.restaurant_name || '').trim();
}

export function LojaConfigProvider({ children }) {
  const [config, setConfig] = useState(null);
  const [leitura, setLeitura] = useState(0);
  useEffect(() => {
    let vivo = true;
    fetch(`${API}/api/public/config`).then(r => r.json()).then(c => { if (vivo) setConfig(c); })
      // Sem rede: mantém a última configuração, mas renova o objeto para o selo ser recalculado.
      .catch(() => { if (vivo) setConfig(c => (c ? { ...c } : c)); });
    return () => { vivo = false; };
  }, [leitura]);
  useEffect(() => {
    if (!config) return undefined;
    const virada = proximaVirada(config);
    const espera = virada === null ? RELER_MS : Math.min(RELER_MS, virada + 1500);
    const t = setTimeout(() => setLeitura(n => n + 1), espera);
    return () => clearTimeout(t);
  }, [config]);
  useEffect(() => {
    const nome = nomeDaLoja(config);
    document.title = nome ? `${nome} · Cardápio` : 'Cardápio';
  }, [config]);
  return <Ctx.Provider value={config}>{children}</Ctx.Provider>;
}

export const useLojaConfig = () => useContext(Ctx);
