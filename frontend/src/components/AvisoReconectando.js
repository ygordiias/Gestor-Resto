import React, { useEffect, useState } from 'react';
import { WifiOff } from 'lucide-react';

export const ESPERA_AVISO_MS = 3000; // troca de rede e abertura da tela não piscam o aviso

const hora = (ms) => new Date(ms).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });

// Faixa grande no topo das telas de pedidos quando a conexão cai. A tela segue
// aberta com os últimos pedidos e tenta sozinha. `status` vem de useKdsLive.
export function AvisoReconectando({ status }) {
  const desde = status?.connected ? null : status?.offlineSince ?? null;
  const [mostrar, setMostrar] = useState(false);

  useEffect(() => {
    if (desde === null) {
      setMostrar(false);
      return undefined;
    }
    const falta = desde + ESPERA_AVISO_MS - Date.now();
    if (falta <= 0) {
      setMostrar(true);
      return undefined;
    }
    const id = setTimeout(() => setMostrar(true), falta);
    return () => clearTimeout(id);
  }, [desde]);

  if (!mostrar || desde === null) return null;
  return (
    <div
      role="alert"
      data-testid="kds-reconectando"
      className="sticky top-0 z-40 rounded-xl border-4 border-slate-950 bg-yellow-300 p-4 text-center text-slate-950 shadow-2xl"
    >
      <p className="flex items-center justify-center gap-4 text-4xl font-black sm:text-6xl">
        <WifiOff className="h-10 w-10 shrink-0 sm:h-14 sm:w-14" /> Reconectando...
      </p>
      <p className="mt-2 text-lg font-bold sm:text-2xl">
        Sem conexão desde {hora(desde)}. Pedidos novos não chegam agora. A tela volta sozinha.
      </p>
    </div>
  );
}

export default AvisoReconectando;
