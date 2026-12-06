import React, { useEffect, useState } from 'react';
import { Wifi, WifiOff } from 'lucide-react';

// Sem conexão há mais que isto: o aviso passa de amarelo para vermelho.
export const OFFLINE_RED_MS = 30000;

// "Conectado" (verde) ou "Sem conexão — tentando reconectar" (amarelo, e
// vermelho depois de 30 s). `status` vem de useKdsLive.
export function ConnectionIndicator({ status, dark = false }) {
  const [now, setNow] = useState(Date.now());
  const connected = !!status?.connected;

  useEffect(() => {
    if (connected) return undefined;
    const id = setInterval(() => setNow(Date.now()), 5000);
    return () => clearInterval(id);
  }, [connected]);

  const base = 'inline-flex items-center gap-2 rounded-lg px-4 py-2 font-bold text-sm border-2 min-h-11';
  if (connected) {
    return (
      <span
        className={`${base} ${dark ? 'border-green-400 text-green-300' : 'border-green-600 text-green-700'}`}
        data-testid="kds-connection"
        data-state="online"
      >
        <Wifi className="h-5 w-5" /> Conectado
      </span>
    );
  }
  const red = status?.offlineSince != null && now - status.offlineSince >= OFFLINE_RED_MS;
  return (
    <span
      className={`${base} ${red
        ? 'bg-red-600 text-white border-red-800 animate-pulse'
        : 'bg-yellow-300 text-slate-950 border-yellow-500'}`}
      role="status"
      data-testid="kds-connection"
      data-state={red ? 'offline-long' : 'offline'}
    >
      <WifiOff className="h-5 w-5" /> Sem conexão — tentando reconectar
    </span>
  );
}

export default ConnectionIndicator;
