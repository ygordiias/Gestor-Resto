// Topo do cardápio: pedidos feitos neste aparelho, com o número e o andamento.
import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { fetchPedido, statusLabel } from '../pedidoPublico';
import { lerPedidos, marcarFim, tirarPedido } from '../pedidosDoAparelho';
import { aoMudar, esquecerDados, ESQUECER_TEXTO, lerDados } from '../dadosCliente';
import { loja } from '../rotas';

export const ATUALIZA_MS = 30000;
const TERMINOU = ['delivered', 'cancelled'];

export default function PedidoEmAndamento() {
  const navigate = useNavigate();
  const [pedidos, setPedidos] = useState(() => lerPedidos());
  const [status, setStatus] = useState({});

  useEffect(() => aoMudar(() => setPedidos(lerPedidos())), []);

  useEffect(() => {
    let vivo = true;
    const atualizar = async () => {
      if (document.hidden) return;
      await Promise.all(lerPedidos().map(async ({ token }) => {
        try {
          const { order, notFound } = await fetchPedido(token);
          if (!vivo) return;
          if (notFound) { tirarPedido(token); return; }
          if (TERMINOU.includes(order.status)) marcarFim(token, Date.parse(order.finished_at) || Date.now());
          setStatus(s => ({ ...s, [token]: order.status }));
        } catch (_) { /* sem rede: mantém o último andamento */ }
      }));
      if (vivo) setPedidos(lerPedidos());
    };
    if (!lerPedidos().length) return undefined;
    atualizar();
    const id = setInterval(atualizar, ATUALIZA_MS);
    document.addEventListener('visibilitychange', atualizar);
    return () => { vivo = false; clearInterval(id); document.removeEventListener('visibilitychange', atualizar); };
  }, []);

  if (!pedidos.length) return null;
  const aberto = pedidos.some(p => !p.fim);
  return (
    <section className="loja-andamento" aria-label="Seus pedidos" data-testid="pedido-em-andamento">
      <h2 className="loja-andamento-titulo">{aberto ? 'Seu pedido em andamento' : 'Seu último pedido'}</h2>
      {pedidos.map(p => (
        <button key={p.token} type="button" className="loja-andamento-linha"
          onClick={() => navigate(loja(`/acompanhar/${p.token}`))} data-testid={`andamento-${p.codigo}`}>
          <strong>{p.codigo || 'Pedido'}</strong>
          <span className={`loja-andamento-status ${status[p.token] || ''}`} aria-live="polite">
            {status[p.token] ? statusLabel(status[p.token]) : 'Ver andamento'}
          </span>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
            strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>
        </button>
      ))}
      {!lerDados() && (
        <button type="button" className="loja-link loja-link-suave" onClick={esquecerDados}
          data-testid="esquecer-pedidos">{ESQUECER_TEXTO}</button>
      )}
    </section>
  );
}
