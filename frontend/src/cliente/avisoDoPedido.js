// Aviso no aparelho do cliente quando o pedido muda para uma etapa que pede atenção.
import { useCallback, useEffect, useRef, useState } from 'react';

export const REPETE_MS = 5000;
export const VEZES = 6;
const AVISA = ['ready', 'out_for_delivery', 'cancelled'];

// iPhone não tem vibração no navegador: fica só o som e o aviso na tela.
const vibrar = () => { try { navigator.vibrate?.([400, 150, 400, 150, 600]); } catch (_) { /* sem suporte */ } };

/** Som + vibração quando a etapa muda com a página aberta; repete até o cliente tocar em "OK, vi". */
export function useAvisoDoPedido(status, tocar) {
  const anterior = useRef(null);
  const [avisando, setAvisando] = useState(null);
  const som = useRef(tocar);
  som.current = tocar;

  useEffect(() => {
    if (!status) return;
    const antes = anterior.current;
    anterior.current = status;
    if (antes === null || antes === status) return; // a primeira leitura não avisa
    setAvisando(AVISA.includes(status) ? status : null);
  }, [status]);

  useEffect(() => {
    if (!avisando) return undefined;
    let vezes = 0;
    const avisar = () => { vezes += 1; vibrar(); som.current(avisando === 'cancelled' ? 'cancelled' : 'orderReady'); };
    avisar();
    const id = setInterval(() => { if (vezes >= VEZES) clearInterval(id); else avisar(); }, REPETE_MS);
    return () => clearInterval(id);
  }, [avisando]);

  return { avisando, ciente: useCallback(() => setAvisando(null), []) };
}
