// Tempo real das telas fixas (Cozinha, Bar, Churrasqueira).
//
// O Socket.IO entrega os pedidos na hora, mas o que chega com a conexão caída
// não é reenviado. Por isso a tela busca a lista completa de novo:
//   - a cada (re)conexão do socket;
//   - ao voltar de hibernação ou da aba em segundo plano (visibilitychange);
//   - ao voltar a rede (online);
//   - a cada 15 s, como reserva.
// Se uma busca falha (a função devolve false), a tela conta como sem conexão,
// mesmo com o socket ligado, e tenta de novo a cada 5 s até voltar.
// As telas descartam respostas atrasadas (fetchVersion) e o som de pedido novo
// compara os ids já vistos, então buscar de novo não duplica pedido nem som.
import { useEffect, useRef, useState } from 'react';
import socketService from './socket';

export const KDS_POLL_MS = 15000;
export const KDS_RETRY_MS = 5000;

export function useKdsLive(refreshers, { intervalMs = KDS_POLL_MS } = {}) {
  const [status, setStatus] = useState(() => socketService.status());
  const [falhaDesde, setFalhaDesde] = useState(null);
  const ref = useRef(refreshers);
  ref.current = refreshers;

  useEffect(() => {
    let ativo = true;
    let retry = null;
    const refreshAll = () => {
      clearTimeout(retry);
      const buscas = (ref.current || []).filter((fn) => typeof fn === 'function')
        .map((fn) => Promise.resolve().then(fn).catch(() => undefined));
      Promise.all(buscas).then((resultados) => {
        if (!ativo) return;
        if (resultados.includes(false)) {
          setFalhaDesde((desde) => desde ?? Date.now());
          clearTimeout(retry);
          retry = setTimeout(refreshAll, KDS_RETRY_MS);
        } else if (resultados.includes(true)) {
          setFalhaDesde(null);
        }
      });
    };
    const onVisible = () => {
      if (document.visibilityState !== 'visible') return;
      socketService.ensureConnected();
      refreshAll();
    };
    const onOnline = () => {
      socketService.ensureConnected();
      refreshAll();
    };

    setStatus(socketService.status());
    const offStatus = socketService.onStatusChange(setStatus);
    const offConnect = socketService.onConnect(refreshAll);
    const timer = setInterval(refreshAll, intervalMs);
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('online', onOnline);

    return () => {
      ativo = false;
      clearTimeout(retry);
      offStatus();
      offConnect();
      clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('online', onOnline);
    };
  }, [intervalMs]);

  useWakeLock();
  if (falhaDesde === null || !status.connected) return status;
  return { connected: false, offlineSince: falhaDesde };
}

// Mantém a tela do kiosk acesa enquanto a página estiver visível. O navegador
// solta a trava quando a aba some, então ela é pedida de novo ao voltar.
// Sem suporte (ou sem HTTPS), não faz nada.
export function useWakeLock() {
  useEffect(() => {
    if (typeof navigator === 'undefined' || !navigator.wakeLock?.request) return undefined;
    let lock = null;
    let cancelled = false;

    const request = async () => {
      if (cancelled || document.visibilityState !== 'visible' || (lock && !lock.released)) return;
      try {
        lock = await navigator.wakeLock.request('screen');
      } catch (_) {
        lock = null; // recusado (bateria fraca, sem permissão): segue sem a trava
      }
    };
    const onVisible = () => { request(); };

    request();
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      cancelled = true;
      document.removeEventListener('visibilitychange', onVisible);
      if (lock && !lock.released) lock.release().catch(() => {});
    };
  }, []);
}
