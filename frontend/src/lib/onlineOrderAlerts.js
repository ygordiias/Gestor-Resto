// Aviso de pedido online novo no Caixa.
//
// A lista de pedidos abertos é a verdade: o evento do Socket.IO só manda buscá-la na hora. Assim, o
// que chegou com a conexão caída também avisa quando a lista é buscada de novo.
// Os ids já vistos ficam na aba (sessionStorage): recarregar a página ou passar por outra tela não
// perde o aviso nem repete o que já teve "Ciente".
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useKdsSound } from './kdsSound';

const KEY = 'gestorresto_caixa_pedidos_vistos';
export const REPEAT_MS = 20000;

// Do site ou de plataforma. Pedido online digitado no próprio caixa não avisa: quem digitou já sabe.
export const isIncomingOnlineOrder = (o) =>
  o.source === 'online' && (o.origin === 'web' || !!o.external_source)
  && !o.is_test && !o.is_closed && o.status !== 'cancelled';

const readSeen = () => {
  try {
    const ids = JSON.parse(sessionStorage.getItem(KEY));
    return Array.isArray(ids) ? ids : null;
  } catch (_) {
    return null;
  }
};

/**
 * orders: pedidos abertos, ou null enquanto a primeira busca não terminou.
 * Devolve { fresh, dismiss(ids), sound }.
 */
export function useOnlineOrderAlerts(orders) {
  const sound = useKdsSound();
  const [seen, setSeen] = useState(readSeen);
  const incoming = useMemo(() => (orders ? orders.filter(isIncomingOnlineOrder) : null), [orders]);

  const save = useCallback((ids) => {
    setSeen(ids);
    try {
      sessionStorage.setItem(KEY, JSON.stringify(ids));
    } catch (_) { /* sem armazenamento: vale só nesta tela */ }
  }, []);

  // Primeira carga da aba: o que já estava aberto não é novidade.
  useEffect(() => {
    if (incoming && seen === null) save(incoming.map((o) => o.id));
  }, [incoming, seen, save]);

  const fresh = useMemo(
    () => (incoming && seen ? incoming.filter((o) => !seen.includes(o.id)) : []),
    [incoming, seen]
  );

  const dismiss = useCallback((ids) => {
    const open = new Set((incoming || []).map((o) => o.id)); // não guarda pedido já fechado
    save([...new Set([...(seen || []).filter((id) => open.has(id)), ...ids])]);
  }, [incoming, seen, save]);

  // Toca quando chega e repete até alguém dar "Ciente" ou abrir o pedido.
  const play = useRef(sound.play);
  play.current = sound.play;
  const freshKey = fresh.map((o) => o.id).join('|');
  useEffect(() => {
    if (!freshKey) return undefined;
    play.current('newOrder');
    const id = setInterval(() => play.current('newOrder'), REPEAT_MS);
    return () => clearInterval(id);
  }, [freshKey]);

  return { fresh, dismiss, sound };
}
