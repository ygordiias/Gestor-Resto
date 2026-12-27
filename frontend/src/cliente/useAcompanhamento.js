// Andamento do pedido em tempo real. O servidor avisa "mudou" (Socket.IO, sem dados) e a tela busca o
// pedido pela rota pública. A consulta a cada 15 s é a reserva: vale mesmo com o aviso funcionando.
import { useCallback, useEffect, useRef, useState } from 'react';
import { io } from 'socket.io-client';
import { fetchPedido } from './pedidoPublico';

export const CONSULTA_MS = 15000;
const TERMINOU = ['delivered', 'cancelled'];

export function useAcompanhamento(codigo) {
  const [order, setOrder] = useState(null);
  const [loading, setLoading] = useState(true);
  const [semRede, setSemRede] = useState(false);
  const pedidoAtual = useRef(0);

  const buscar = useCallback(async () => {
    const vez = ++pedidoAtual.current; // resposta atrasada não apaga a mais nova
    try {
      const { order: novo } = await fetchPedido(codigo);
      if (vez !== pedidoAtual.current) return;
      setOrder(novo || null);
      setSemRede(false);
    } catch (_) {
      if (vez === pedidoAtual.current) setSemRede(true); // mantém o último andamento mostrado
    } finally {
      if (vez === pedidoAtual.current) setLoading(false);
    }
  }, [codigo]);

  useEffect(() => {
    buscar();
    const aoVoltar = () => { if (!document.hidden) buscar(); };
    document.addEventListener('visibilitychange', aoVoltar);
    window.addEventListener('online', aoVoltar);
    return () => {
      pedidoAtual.current = -1e9; // desmontou: ignora o que ainda chegar
      document.removeEventListener('visibilitychange', aoVoltar);
      window.removeEventListener('online', aoVoltar);
    };
  }, [buscar]);

  const acabou = TERMINOU.includes(order?.status);
  const existe = !!order;
  useEffect(() => {
    if (acabou) return undefined;
    const id = setInterval(buscar, CONSULTA_MS);
    return () => clearInterval(id);
  }, [acabou, buscar]);

  useEffect(() => {
    if (!existe || acabou) return undefined;
    const socket = io(`${process.env.REACT_APP_BACKEND_URL}/acompanhar`, {
      auth: { codigo }, transports: ['websocket', 'polling'], reconnectionDelayMax: 10000,
    });
    socket.on('mudou', buscar);
    socket.on('connect', buscar); // o que mudou antes de ligar (ou com a conexão caída) não é reenviado
    return () => socket.disconnect();
  }, [codigo, existe, acabou, buscar]);

  return { order, loading, semRede, buscar };
}
