// Sacola (design Sacola.dc.html): itens, cortesia, seus dados, entrega ou retirada,
// pagamento, totais e "Confirmar pedido · R$" fixo embaixo. Substitui carrinho + finalização.
import React, { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import LojaTopo from '../components/LojaTopo';
import StoreStatusBanner, { storeIsClosed } from '../components/StoreStatusBanner';
import ProdutoSheet from '../components/ProdutoSheet';
import FooterTecnoDias from '../components/FooterTecnoDias';
import AtalhoPontos from '../components/AtalhoPontos';
import { useLojaConfig } from '../LojaConfig';
import { money } from '../escolhas';
import { loja } from '../rotas';
import { AVISO_BAIRRO_FORA, BAIRRO_FORA, corpoDoPedido, cortesias, faltaParaMinimo, parseTroco, problema } from '../sacola';
import { formatarTelefone, problemaTelefone } from '../../lib/telefone';
import { apagarDados, esquecerDados, ESQUECER_TEXTO, lerDados, salvarDados } from '../dadosCliente';
import { guardarPedido } from '../pedidosDoAparelho';

const API = process.env.REACT_APP_BACKEND_URL;

const PAGAMENTOS = [
  { key: 'pix', label: 'Pix' },
  { key: 'card', label: 'Cartão (crédito ou débito)' },
  { key: 'cash', label: 'Dinheiro' },
];

function IconeLocal() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21z" /><circle cx="12" cy="9.5" r="2.5" />
    </svg>
  );
}

export default function SacolaPage({ cart, cartTotal, removeLine, replaceLine, clearCart }) {
  const navigate = useNavigate();
  const config = useLojaConfig();
  const zones = config?.delivery_zones || [];
  const entregaDisponivel = !!config?.delivery_enabled && zones.length > 0;
  // Próximo pedido: vem preenchido com o que ficou salvo neste aparelho (tudo editável).
  const [salvo, setSalvo] = useState(() => lerDados());
  const [form, setForm] = useState(() => ({
    customer_name: '', customer_phone: '', delivery_type: 'retirada',
    address: '', complement: '', delivery_zone_id: '', payment_method: 'pix', change_for: '',
    ...(salvo || {}),
    ...(salvo?.customer_phone ? { customer_phone: formatarTelefone(salvo.customer_phone) } : {}),
  }));
  // Erro do telefone embaixo do campo: só depois de sair dele ou de tentar enviar.
  const [conferirTelefone, setConferirTelefone] = useState(false);
  const campoTelefone = useRef(null);
  const [lembrar, setLembrar] = useState(true);
  const [mudarEndereco, setMudarEndereco] = useState(false);
  const [editando, setEditando] = useState(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const escolheuTipo = useRef(false);
  // Pedido enviado: a sacola esvazia, mas o cliente vai para a confirmação, não para o cardápio.
  const sent = useRef(false);

  const set = (key, val) => { setError(''); setForm(prev => ({ ...prev, [key]: val })); };

  // Padrão do design: Entrega, quando a loja entrega; senão, retirada no balcão.
  useEffect(() => {
    if (!escolheuTipo.current && config) {
      const preferido = salvo?.delivery_type === 'retirada' ? 'retirada' : 'delivery';
      setForm(prev => ({ ...prev, delivery_type: entregaDisponivel ? preferido : 'retirada' }));
    }
  }, [config, entregaDisponivel, salvo]);

  useEffect(() => {
    if (cart.length === 0 && !sent.current) navigate(loja());
  }, [cart, navigate]);

  const trocarTipo = (tipo) => { 
    escolheuTipo.current = true;
    setError('');
    setForm(prev => ({ ...prev, delivery_type: tipo,
      delivery_zone_id: prev.delivery_zone_id === BAIRRO_FORA ? '' : prev.delivery_zone_id }));
  };
  const entrega = form.delivery_type === 'delivery';
  const zone = zones.find(z => z.id === form.delivery_zone_id);
  const taxa = entrega && zone ? zone.fee : 0;
  const total = cartTotal + taxa;
  const bairroFora = entrega && form.delivery_zone_id === BAIRRO_FORA;
  const faltaMinimo = entrega ? faltaParaMinimo(config, cartTotal) : 0;
  const pagaCom = form.payment_method === 'cash' ? parseTroco(form.change_for) : null;
  const trocoMaximo = entrega ? config?.delivery_max_change || 0 : 0;
  const fechada = storeIsClosed(config);
  const erroTelefone = conferirTelefone ? problemaTelefone(form.customer_phone) : null;
  // Endereço salvo e bairro ainda atendido: cartão com "Alterar" (design); senão, os campos.
  const cartaoEndereco = entrega && !mudarEndereco && !!salvo?.address && !!zone
    && form.address === salvo.address && form.delivery_zone_id === salvo.delivery_zone_id;

  const esquecer = () => {
    esquecerDados();
    setSalvo(null);
    setLembrar(false);
    setMudarEndereco(true);
    setConferirTelefone(false);
    setForm(prev => ({ ...prev, customer_name: '', customer_phone: '', address: '', complement: '', delivery_zone_id: '' }));
  };

  const confirmar = async (e) => {
    e.preventDefault();
    const erro = problema(form, { zone, total, subtotal: cartTotal, config });
    if (erro) {
      setError(erro);
      if (problemaTelefone(form.customer_phone)) { setConferirTelefone(true); campoTelefone.current?.focus(); }
      return;
    }
    setSending(true);
    setError('');
    try {
      const res = await fetch(`${API}/api/public/pedido`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(corpoDoPedido(form, cart)),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Não foi possível enviar o pedido. Tente de novo.');
      sent.current = true;
      if (lembrar) salvarDados(form); else apagarDados();
      guardarPedido({ token: data.tracking_token, codigo: data.order_code });
      clearCart();
      navigate(loja(`/confirmacao/${data.tracking_token}`));
    } catch (err) {
      setError(err.message);
    } finally {
      setSending(false);
    }
  };

  if (cart.length === 0) return null;

  return (
    <>
    <form onSubmit={confirmar} className="loja-sacola" noValidate>
      <LojaTopo titulo="Sua sacola" onVoltar={() => navigate(loja())} />
      <StoreStatusBanner config={config} />

      <section className="loja-sacola-itens" aria-label="Itens da sacola">
        {cart.map(item => (
          <div key={item.key} className="loja-sacola-item" data-testid={`cart-item-${item.product_id}`}>
            <div className="loja-sacola-qtd" aria-label={`${item.quantity} unidade(s)`}>{item.quantity}×</div>
            <div className="loja-sacola-item-info">
              <div className="loja-sacola-item-nome">{item.name}</div>
              {item.option_names?.length > 0 && (
                <div className="loja-sacola-item-opcoes">{item.option_names.join(' · ')}</div>
              )}
              {item.notes && <div className="loja-sacola-item-obs">Obs.: {item.notes}</div>}
              <div className="loja-sacola-item-acoes">
                {item.product && (
                  <button type="button" className="loja-link" onClick={() => setEditando(item)}
                    data-testid={`edit-${item.product_id}`}>Editar</button>
                )}
                <button type="button" className="loja-link loja-link-suave" onClick={() => removeLine(item.key)}
                  data-testid={`remove-${item.product_id}`}>Remover</button>
              </div>
            </div>
            <div className="loja-sacola-item-preco">{money(item.price * item.quantity)}</div>
          </div>
        ))}

        {cortesias(cart).map(c => (
          <div key={c.nome} className="loja-sacola-cortesia" data-testid="cortesia">
            <div><strong>{c.quantidade > 1 ? `${c.quantidade}× ` : ''}{c.nome}</strong> · cortesia do pedido direto</div>
            <div className="loja-sacola-gratis">Grátis</div>
          </div>
        ))}

        <button type="button" className="loja-link loja-sacola-mais" onClick={() => navigate(loja())}
          data-testid="add-more">+ Adicionar mais itens</button>
      </section>

      <section className="loja-sacola-secao">
        <h2 className="loja-h2">Seus dados</h2>
        <label className="loja-campo">WhatsApp / telefone
          <input ref={campoTelefone} className="loja-input" type="tel" inputMode="tel" autoComplete="tel" required
            placeholder="(16) 99999-9999" value={form.customer_phone} aria-invalid={!!erroTelefone}
            aria-describedby={erroTelefone ? 'telefone-erro telefone-ajuda' : 'telefone-ajuda'}
            onChange={e => set('customer_phone', formatarTelefone(e.target.value))}
            onBlur={() => { if (form.customer_phone) setConferirTelefone(true); }} data-testid="input-phone" />
        </label>
        {erroTelefone && <p id="telefone-erro" className="loja-erro" data-testid="phone-error">{erroTelefone}</p>}
        <p id="telefone-ajuda" className="loja-ajuda">Usamos só para falar sobre este pedido.</p>
        <label className="loja-campo">Nome
          <input className="loja-input" autoComplete="name" placeholder="Seu nome"
            value={form.customer_name} onChange={e => set('customer_name', e.target.value)} data-testid="input-name" />
        </label>
        <label className="loja-lembrar">
          <input type="checkbox" checked={lembrar} onChange={e => setLembrar(e.target.checked)} data-testid="lembrar" />
          <span>Lembrar meus dados neste aparelho
            <span className="loja-ajuda">Nome, telefone e endereço ficam só aqui, para o próximo pedido vir preenchido.</span>
          </span>
        </label>
        {salvo && (
          <button type="button" className="loja-link loja-link-suave loja-esquecer" onClick={esquecer}
            data-testid="esquecer">{ESQUECER_TEXTO}</button>
        )}
      </section>

      <section className="loja-sacola-secao">
        <h2 className="loja-h2">{entregaDisponivel ? 'Como você quer receber?' : 'Retirada no balcão'}</h2>
        {entregaDisponivel && (
          <div className="loja-tipo" role="radiogroup" aria-label="Como você quer receber?">
            {[['delivery', 'Entrega'], ['retirada', 'Retirada']].map(([tipo, nome]) => (
              <label key={tipo} className={form.delivery_type === tipo ? 'marcada' : ''}>
                <input type="radio" name="tipo" checked={form.delivery_type === tipo} onChange={() => trocarTipo(tipo)}
                  data-testid={`delivery-${tipo}`} />
                {nome}
              </label>
            ))}
          </div>
        )}
        {cartaoEndereco ? (
          <div className="loja-sacola-cartao" data-testid="endereco-salvo">
            <IconeLocal />
            <div>
              <div className="loja-sacola-cartao-titulo">{form.address}</div>
              <div className="loja-ajuda">{zone.name}</div>
            </div>
            <button type="button" className="loja-link" onClick={() => setMudarEndereco(true)}
              data-testid="alterar-endereco">Alterar</button>
          </div>
        ) : entrega ? (
          <>
            <label className="loja-campo">Rua e número
              <input className="loja-input" autoComplete="street-address" placeholder="Ex.: Rua das Flores, 120"
                value={form.address} onChange={e => set('address', e.target.value)} data-testid="input-address" />
            </label>
            <label className="loja-campo">Bairro
              <select className="loja-input" value={form.delivery_zone_id}
                onChange={e => set('delivery_zone_id', e.target.value)} data-testid="input-zone">
                <option value="">Escolha o bairro</option>
                {zones.map(z => <option key={z.id} value={z.id}>{z.name} · entrega {money(z.fee)}</option>)}
                <option value={BAIRRO_FORA}>Meu bairro não está na lista</option>
              </select>
            </label>
            {bairroFora && (
              <div className="loja-sacola-aviso" role="status" data-testid="bairro-fora">
                <p><strong>{AVISO_BAIRRO_FORA}.</strong> Você pode retirar o pedido no balcão.</p>
                <button type="button" className="loja-link" onClick={() => trocarTipo('retirada')}
                  data-testid="bairro-fora-retirada">Retirar no balcão</button>
              </div>
            )}
          </>
        ) : (
          <div className="loja-sacola-cartao" data-testid="pickup-info">
            <IconeLocal />
            <div>
              <div className="loja-sacola-cartao-titulo">Retire no balcão</div>
              <div className="loja-ajuda">{config?.address || 'Endereço da loja'}</div>
              {config && !config.delivery_enabled && (
                <div className="loja-ajuda" data-testid="pickup-only">Por enquanto, só retirada no balcão.</div>
              )}
            </div>
          </div>
        )}
        {entrega && zone?.eta_minutes && (
          <p className="loja-ajuda" data-testid="tempo-entrega">Tempo estimado para {zone.name}: cerca de {zone.eta_minutes} min</p>
        )}
        {faltaMinimo > 0 && !bairroFora && (
          <div className="loja-sacola-aviso" role="status" data-testid="falta-minimo">
            <p>Pedido mínimo para entrega: {money(config.delivery_min_order)}, sem a taxa.{' '}
              <strong>Faltam {money(faltaMinimo)}.</strong></p>
          </div>
        )}
        {entrega && (
          <label className="loja-campo">Complemento ou ponto de referência
            <input className="loja-input" placeholder="Ex.: apto 12, portão azul"
              value={form.complement} onChange={e => set('complement', e.target.value)} data-testid="input-complement" />
          </label>
        )}
      </section>

      <fieldset className="loja-sacola-secao loja-sacola-pagamento">
        <legend className="loja-h2">{entrega ? 'Pagamento na entrega' : 'Pagamento na retirada'}</legend>
        {PAGAMENTOS.map(m => (
          <label key={m.key} className="loja-opcao">
            <input type="radio" name="pagamento" checked={form.payment_method === m.key}
              onChange={() => set('payment_method', m.key)} data-testid={`pay-${m.key}`} />
            {m.label}
          </label>
        ))}
        {form.payment_method === 'cash' && (
          <label className="loja-campo">Troco para quanto? (só para dinheiro)
            <input className="loja-input" inputMode="decimal" placeholder="R$ 0,00"
              value={form.change_for} onChange={e => set('change_for', e.target.value)} data-testid="input-change" />
            <span className="loja-ajuda" data-testid="ajuda-troco">
              {pagaCom > total ? `Seu troco: ${money(pagaCom - total)}.` : 'Deixe vazio se não precisar de troco.'}
              {trocoMaximo > 0 && ` Levamos troco de até ${money(trocoMaximo)}.`}
            </span>
          </label>
        )}
      </fieldset>

      <section className="loja-sacola-totais" aria-label="Resumo">
        <div><span>Subtotal</span><span>{money(cartTotal)}</span></div>
        {entrega && (
          <div><span>Taxa de entrega{zone ? ` (${zone.name})` : ''}</span>
            <span>{zone ? money(taxa) : bairroFora ? 'não atendido' : 'escolha o bairro'}</span></div>
        )}
        <div className="loja-sacola-linha" />
        <div className="loja-sacola-total"><span>Total</span><span data-testid="total">{money(total)}</span></div>
        <AtalhoPontos variante="sacola" />
      </section>

      <FooterTecnoDias />

      <div className="loja-barra-fixa loja-sacola-barra">
        {error && <p className="loja-erro" role="alert" data-testid="order-error">{error}</p>}
        <button type="submit" className="loja-botao-principal" disabled={sending || fechada} data-testid="submit-order">
          {sending ? 'Enviando…' : fechada ? 'Loja fechada agora' : `Confirmar pedido · ${money(total)}`}
        </button>
      </div>
    </form>

      {editando && (
        <ProdutoSheet product={editando.product} onClose={() => setEditando(null)}
          inicial={{ selected: editando.choices, notes: editando.notes, quantity: editando.quantity }}
          onAdd={(product, opts) => replaceLine(editando.key, product, opts)} />
      )}
    </>
  );
}
