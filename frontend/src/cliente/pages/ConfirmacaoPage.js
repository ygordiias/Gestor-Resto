import React, { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { CheckCircle, MessageCircle, Search } from 'lucide-react';
import FooterTecnoDias from '../components/FooterTecnoDias';
import { fetchPedido, PEDIDO_NAO_ENCONTRADO, statusLabel } from '../pedidoPublico';
import { siteWhatsAppMessage, trackingLinkFromToken } from '../../lib/siteOrderLink';
import { money } from '../escolhas';
import { loja } from '../rotas';
import LinkDoPedido from '../components/LinkDoPedido';

const API = process.env.REACT_APP_BACKEND_URL;

export default function ConfirmacaoPage() {
  const { codigo } = useParams();
  const navigate = useNavigate();
  const [order, setOrder] = useState(null);
  const [config, setConfig] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      fetchPedido(codigo),
      fetch(`${API}/api/public/config`).then(r => r.json()),
    ])
      .then(([result, configData]) => {
        setOrder(result.order || null);
        setConfig(configData);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [codigo]);

  // Com o link de acompanhar: a loja recebe o link na conversa e pode reenviar se o cliente perder.
  const buildWhatsAppMsg = () => encodeURIComponent(siteWhatsAppMessage(order, trackingLinkFromToken(codigo)));

  // Número da loja só das Configurações (Restaurante › "WhatsApp da loja"); nada fixo no código.
  const whatsappNumber = config?.whatsapp || '';
  useEffect(() => {
    if (config && !config.whatsapp) {
      console.warn('[confirmação] WhatsApp da loja não configurado: o botão do WhatsApp não aparece.');
    }
  }, [config]);

  if (loading) {
    return (
      <div className="emaus-app flex items-center justify-center min-h-screen">
        <p style={{ color: 'var(--emaus-text-muted)' }}>Carregando...</p>
      </div>
    );
  }

  if (!order) {
    return (
      <div className="emaus-app flex flex-col items-center justify-center min-h-screen gap-4 px-4">
        <p style={{ color: 'var(--emaus-text-muted)' }} data-testid="order-not-found">{PEDIDO_NAO_ENCONTRADO}</p>
        <button className="emaus-btn emaus-btn-outline" onClick={() => navigate(loja())}>
          Voltar ao cardápio
        </button>
      </div>
    );
  }

  return (
    <>
      <div className="px-4 py-8 text-center emaus-fade-in">
        <div className="inline-flex items-center justify-center w-20 h-20 rounded-full mb-4"
          style={{ background: 'rgba(74, 222, 128, 0.15)' }}>
          <CheckCircle size={44} style={{ color: 'var(--emaus-success)' }} />
        </div>
        <h1 className="emaus-title text-2xl font-bold mb-1">Pedido Confirmado!</h1>
        <p className="text-4xl font-bold my-3" style={{ color: 'var(--emaus-gold)' }}
          data-testid="order-code">
          {order.order_code}
        </p>
        <p className="text-sm" style={{ color: 'var(--emaus-text-muted)' }}>
          Acompanhe pelo link abaixo ou pelo topo do cardápio, neste aparelho
        </p>
      </div>

      <div className="px-4 space-y-3">
        {/* Resumo */}
        <div className="rounded-xl p-4"
          style={{ background: 'var(--emaus-bg-card)', border: '1px solid var(--emaus-border)' }}>
          {order.items.map((i, idx) => (
            <div key={idx} className="flex justify-between gap-3 text-sm mb-1">
              <span style={{ color: 'var(--emaus-text-muted)' }}>
                {i.quantity}x {i.name}
                {i.options?.length > 0 && <span className="block text-xs">{i.options.join(' · ')}</span>}
              </span>
              <span style={{ color: 'var(--emaus-cream)' }}>{statusLabel(i.status)}</span>
            </div>
          ))}
          <div className="flex justify-between mt-2 pt-2 font-bold"
            style={{ borderTop: '1px solid var(--emaus-border)' }}>
            <span style={{ color: 'var(--emaus-gold)' }}>Total</span>
            <span style={{ color: 'var(--emaus-gold)' }}>{money(order.total)}</span>
          </div>
        </div>

        <LinkDoPedido link={trackingLinkFromToken(codigo)} />

        {/* Botão WhatsApp (só com o número da loja configurado) */}
        {whatsappNumber && (
        <a
          href={`https://wa.me/${whatsappNumber}?text=${buildWhatsAppMsg()}`}
          target="_blank"
          rel="noopener noreferrer"
          className="emaus-btn emaus-btn-whatsapp w-full text-base"
          data-testid="whatsapp-btn"
        >
          <MessageCircle size={20} /> Enviar para WhatsApp
        </a>
        )}

        {/* Acompanhar */}
        <button
          className="emaus-btn emaus-btn-outline w-full"
          onClick={() => navigate(loja(`/acompanhar/${codigo}`))}
          data-testid="track-btn"
        >
          <Search size={18} /> Acompanhar pedido
        </button>

        {/* Novo pedido */}
        <button
          className="emaus-btn emaus-btn-outline w-full"
          onClick={() => navigate(loja())}
        >
          Fazer novo pedido
        </button>
      </div>

      <FooterTecnoDias />
    </>
  );
}
