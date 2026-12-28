// Página do pedido: o cliente cai aqui depois de pedir e fica até receber. Mostra só o pedido do link.
import React, { useEffect } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { Bell, MessageCircle, RefreshCw, Volume2 } from 'lucide-react';
import FooterTecnoDias from '../components/FooterTecnoDias';
import LinkDoPedido from '../components/LinkDoPedido';
import LojaTopo from '../components/LojaTopo';
import { CriarContaPontos } from '../components/ContaPontos';
import { Certo } from '../components/Icones';
import { etapasDoPedido, PEDIDO_NAO_ENCONTRADO, statusLabel, statusTexto } from '../pedidoPublico';
import { useAcompanhamento } from '../useAcompanhamento';
import { useAvisoDoPedido } from '../avisoDoPedido';
import { useLojaConfig } from '../LojaConfig';
import { siteWhatsAppMessage, trackingLinkFromToken } from '../../lib/siteOrderLink';
import { useKdsSound } from '../../lib/kdsSound';
import { money } from '../escolhas';
import { loja } from '../rotas';

export default function AcompanharPage() {
  const { codigo } = useParams();
  const { state } = useLocation();
  const navigate = useNavigate();
  const config = useLojaConfig();
  const { order, loading, semRede, buscar } = useAcompanhamento(codigo);
  const som = useKdsSound();
  const { avisando, ciente } = useAvisoDoPedido(order?.status, som.play);

  // Título da aba: dá para ver que ficou pronto mesmo em outra aba.
  const titulo = order ? `${statusLabel(order.status)} · Pedido ${order.order_code}` : '';
  useEffect(() => {
    if (!titulo) return undefined;
    const antes = document.title;
    document.title = titulo;
    return () => { document.title = antes; };
  }, [titulo]);

  if (loading) {
    return <main className="loja-vazio"><p role="status">Carregando…</p></main>;
  }
  if (!order) {
    return (
      <main className="loja-vazio">
        <p data-testid="order-not-found">{semRede ? 'Sem conexão. Confira a internet e tente de novo.' : PEDIDO_NAO_ENCONTRADO}</p>
        {semRede && <button type="button" className="loja-botao" onClick={buscar}>Tentar de novo</button>}
        <button type="button" className="loja-botao loja-botao-escuro" onClick={() => navigate(loja())}>Voltar ao cardápio</button>
      </main>
    );
  }

  const link = trackingLinkFromToken(codigo);
  const { status } = order;
  const terminou = ['delivered', 'cancelled'].includes(status);
  const passos = etapasDoPedido(order);
  const atual = passos.findIndex(p => p.id === status);
  const whatsapp = config?.whatsapp || '';

  return (
    <main className="loja-acomp">
      <LojaTopo titulo={`Pedido ${order.order_code}`} onVoltar={() => navigate(loja())} testId="back-home">
        <button type="button" className="loja-voltar" onClick={buscar} aria-label="Atualizar" data-testid="refresh-btn">
          <RefreshCw size={18} aria-hidden="true" />
        </button>
      </LojaTopo>

      <section className={`loja-acomp-agora ${status}`} role="status" aria-live="assertive" data-testid="andamento-agora">
        {state?.novo && status === 'pending' && <p className="loja-acomp-paz">Paz! Pedido recebido.</p>}
        <h2 className="loja-titulo" data-testid="andamento-titulo">{statusLabel(status)}</h2>
        <p>{statusTexto(order)}</p>
        {avisando && (
          <button type="button" className="loja-botao loja-botao-escuro" onClick={ciente} data-testid="ciente">
            <Bell size={18} aria-hidden="true" /> OK, vi
          </button>
        )}
      </section>

      {semRede && (
        <p className="loja-sacola-aviso loja-acomp-margem" role="alert" data-testid="sem-rede">
          Sem conexão: este é o último andamento que recebemos. Vamos tentar de novo sozinhos.
        </p>
      )}

      {!terminou && (
        <div className="loja-acomp-dica">
          {som.blocked
            ? <button type="button" className="loja-botao" onClick={som.enable} data-testid="ativar-som">
                <Volume2 size={18} aria-hidden="true" /> Ativar o som do aviso
              </button>
            : null}
          <p className="loja-ajuda">Deixe esta página aberta, com a tela acesa: ela atualiza sozinha e avisa quando mudar.</p>
        </div>
      )}

      {status !== 'cancelled' && (
        <ol className="loja-acomp-etapas" aria-label="Etapas do pedido" data-testid="etapas">
          {passos.map((p, i) => {
            const feito = i < atual || status === 'delivered';
            const agora = i === atual && !feito;
            return (
              <li key={p.id} className={feito ? 'feito' : agora ? 'agora' : ''} aria-current={agora ? 'step' : undefined}
                data-testid={`etapa-${p.id}`}>
                <span className="loja-acomp-marca">{feito ? <Certo t={16} /> : i + 1}</span>
                <span>{p.nome}</span>
                <em>{feito ? 'feito' : agora ? 'agora' : ''}</em>
              </li>
            );
          })}
        </ol>
      )}

      <section className="loja-acomp-cartao" aria-label="Resumo do pedido">
        <h2 className="loja-h2">Seu pedido</h2>
        {order.items.map((item, idx) => (
          <div key={idx} className="loja-acomp-linha">
            <span>{item.quantity}× {item.name}
              {item.options?.length > 0 && <span className="loja-ajuda loja-acomp-opcoes">{item.options.join(' · ')}</span>}
            </span>
            {item.status === 'cancelled' && <strong>Cancelado</strong>}
          </div>
        ))}
        <div className="loja-acomp-linha loja-acomp-total"><span>Total</span><span data-testid="total">{money(order.total)}</span></div>
        {order.payment && (
          <div className="loja-acomp-linha"><span>Pagamento</span><strong className="loja-acomp-pagamento" data-testid="pagamento">{order.payment}</strong></div>
        )}
      </section>

      <div className="loja-acomp-acoes">
        <CriarContaPontos trackingToken={codigo} cliente={state?.cliente} />
        <LinkDoPedido link={link} />
        {whatsapp && (
          <a href={`https://wa.me/${whatsapp}?text=${encodeURIComponent(siteWhatsAppMessage(order, link))}`} target="_blank"
            rel="noopener noreferrer" className="loja-botao loja-acomp-whats" data-testid="whatsapp-btn">
            <MessageCircle size={20} aria-hidden="true" /> Falar com a loja no WhatsApp
          </a>
        )}
        <button type="button" className="loja-link" onClick={() => navigate(loja())}>Fazer novo pedido</button>
      </div>
      <FooterTecnoDias />
    </main>
  );
}
