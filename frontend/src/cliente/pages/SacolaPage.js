// Sacola: itens, cortesia, cupom e pontos, seus dados, entrega ou retirada, pagamento, totais e
// "Confirmar pedido · R$". Quem calcula e confere tudo é o servidor, no envio do pedido.
import React, { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import StoreStatusBanner, { storeIsClosed } from '../components/StoreStatusBanner';
import ProdutoSheet from '../components/ProdutoSheet';
import FooterTecnoDias from '../components/FooterTecnoDias';
import Foto from '../components/Foto';
import EnderecoCampos from '../components/EnderecoCampos';
import { Bilhete, Estrela } from '../components/Icones';
import { useLojaConfig } from '../LojaConfig';
import { useFidelidade, validarCupom } from '../FidelidadeProvider';
import { descontoDoCupom, faltaParaCupom, juntinho, pontosDoPedido } from '../fidelidade';
import { descontoDoCombo, money, nomeDoCombo } from '../escolhas';
import { loja } from '../rotas';
import {
  BAIRRO_FORA, BANDEIRAS, corpoDoPedido, cortesias, faltaParaMinimo, formasDeReceber, MAXIMO_POR_ITEM, PAGAMENTOS_NA_HORA, parseTroco, PIX_ONLINE, problema, ruaENumero,
} from '../sacola';
import { formatarTelefone, problemaTelefone } from '../../lib/telefone';
import { apagarDados, esquecerDados, ESQUECER_TEXTO, lerDados, salvarDados } from '../dadosCliente';
import { enderecoDaConta, enderecoSalvo } from '../enderecoSalvo';
import { guardarPedido } from '../pedidosDoAparelho';
import { liberarSom } from '../../lib/kdsSound';

const API = process.env.REACT_APP_BACKEND_URL;

function IconeLocal() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21z" /><circle cx="12" cy="9.5" r="2.5" />
    </svg>
  );
}

// O servidor diz se este telefone ainda pode usar o cupom, antes de enviar. Sem resposta (rede, limite
// de tentativas), segue: o pedido confere de novo.
function useRecusaDoCupom(cupom, subtotal, telefone) {
  const [recusa, setRecusa] = useState({ chave: '', motivo: '' });
  const telefoneOk = problemaTelefone(telefone) ? '' : telefone;
  const chave = cupom && !faltaParaCupom(cupom, subtotal) ? [cupom.codigo, subtotal, telefoneOk].join('|') : '';
  useEffect(() => {
    if (!chave) return undefined;
    let vivo = true;
    const t = setTimeout(() => {
      validarCupom({ codigo: cupom.codigo, subtotal, ...(telefoneOk ? { telefone: telefoneOk } : {}) })
        .then(() => vivo && setRecusa({ chave, motivo: '' }))
        .catch(e => vivo && setRecusa({ chave, motivo: e.status === 400 ? e.message : '' }));
    }, 500);
    return () => { vivo = false; clearTimeout(t); };
  }, [chave]); // eslint-disable-line react-hooks/exhaustive-deps
  return chave && recusa.chave === chave ? recusa.motivo : '';
}

const nada = () => {};
const SEM_ENDERECO = { address: '', number: '', cep: '', complement: '', delivery_zone_id: '' };

function OpcaoPagamento({ forma, atual, onEscolher }) {
  return (
    <label className="loja-opcao">
      <input type="radio" name="pagamento" checked={atual === forma.key} onChange={() => onEscolher(forma.key)}
        data-testid={`pay-${forma.key}`} />
      {forma.label}
    </label>
  );
}

export default function SacolaPage({
  cart, cartTotal, removeLine, replaceLine, clearCart, changeQuantity = nada, tipoInicial = null, onTipo = nada, rascunho = null,
}) {
  const navigate = useNavigate();
  const config = useLojaConfig();
  const zones = config?.delivery_zones || [];
  const { entrega: entregaDisponivel, retirada: retiradaDisponivel } = formasDeReceber(config);
  const semFormas = !entregaDisponivel && !retiradaDisponivel;
  const fid = useFidelidade();
  // Próximo pedido: vem preenchido com o que ficou salvo neste aparelho (tudo editável).
  const [salvo, setSalvo] = useState(() => lerDados());
  const [form, setForm] = useState(() => ({
    customer_name: '', customer_phone: '', delivery_type: 'retirada',
    address: '', number: '', cep: '', complement: '', delivery_zone_id: '', payment_method: '', voucher_brand: '', change_for: '',
    mexeu: {}, // o que a pessoa já digitou: os dados da conta não passam por cima
    ...(salvo || {}),
    ...enderecoSalvo(salvo),
    ...(salvo?.customer_phone ? { customer_phone: formatarTelefone(salvo.customer_phone) } : {}),
    ...(rascunho?.current || {}),
  }));
  useEffect(() => { if (rascunho) rascunho.current = form; }, [form, rascunho]);
  // Erro do telefone embaixo do campo: só depois de sair dele ou de tentar enviar.
  const [conferirTelefone, setConferirTelefone] = useState(false);
  const campoTelefone = useRef(null);
  const [lembrar, setLembrar] = useState(true);
  const [mudarEndereco, setMudarEndereco] = useState(false);
  const [ultimo, setUltimo] = useState(() => enderecoSalvo(salvo)); // do aparelho ou da conta
  const [editando, setEditando] = useState(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const escolheuTipo = useRef(false);
  // Pedido enviado: a sacola esvazia, mas o cliente vai para a confirmação, não para o cardápio.
  const sent = useRef(false);

  const set = (key, val) => { setError(''); setForm(prev => ({ ...prev, [key]: val, mexeu: { ...prev.mexeu, [key]: true } })); };
  const mudarEnderecoPara = (campos) => {
    setError('');
    setForm(prev => ({ ...prev, ...campos, mexeu: { ...prev.mexeu, address: true } }));
  };

  // Padrão do design: Entrega, quando a loja entrega; senão, retirada no balcão.
  useEffect(() => {
    if (!escolheuTipo.current && config) {
      const preferido = (tipoInicial || salvo?.delivery_type) === 'retirada' ? 'retirada' : 'delivery';
      setForm(prev => ({ ...prev, delivery_type: entregaDisponivel ? preferido : 'retirada' }));
    }
  }, [config, entregaDisponivel, salvo, tipoInicial]);

  const trocarTipo = (tipo) => {
    escolheuTipo.current = true;
    onTipo(tipo);
    setError('');
    setForm(prev => ({ ...prev, delivery_type: tipo,
      delivery_zone_id: prev.delivery_zone_id === BAIRRO_FORA ? '' : prev.delivery_zone_id }));
  };
  // Só o que a loja faz agora vale, mesmo que a tela tenha ficado aberta de um dia para o outro.
  const tipo = entregaDisponivel && retiradaDisponivel ? form.delivery_type : entregaDisponivel ? 'delivery' : 'retirada';
  const entrega = tipo === 'delivery';
  const zone = zones.find(z => z.id === form.delivery_zone_id);
  const taxa = entrega && zone ? zone.fee : 0;
  // Cupom e troca de pontos: prévia com a mesma conta do servidor, em centavos por item.
  const { cupom, recompensa, conta } = fid;
  // Logado nos pontos: nome, telefone e último endereço vêm da conta. O telefone fica travado nela.
  const telefoneDaConta = conta?.telefone ? formatarTelefone(conta.telefone) : '';
  useEffect(() => {
    if (!telefoneDaConta) return;
    const mesmaPessoa = salvo?.customer_phone && formatarTelefone(salvo.customer_phone) === telefoneDaConta;
    const endereco = (mesmaPessoa && enderecoSalvo(salvo)) || enderecoDaConta(conta.ultimo_endereco);
    setUltimo(endereco);
    setForm(prev => ({ ...prev, customer_phone: telefoneDaConta,
      ...(conta.nome && !prev.mexeu.customer_name ? { customer_name: conta.nome } : {}),
      ...(prev.mexeu.address || prev.mexeu.complement ? {} : { ...SEM_ENDERECO, ...endereco }) }));
  }, [telefoneDaConta]); // eslint-disable-line react-hooks/exhaustive-deps
  const naoSouEu = () => {
    fid.sair();
    // Os dados do aparelho só somem se são da mesma pessoa que está saindo.
    const deOutro = salvo?.customer_phone && formatarTelefone(salvo.customer_phone) !== telefoneDaConta ? salvo : null;
    if (!deOutro) { apagarDados(); setSalvo(null); }
    setUltimo(enderecoSalvo(deOutro));
    setConferirTelefone(false);
    setForm(prev => ({ ...prev, mexeu: {}, ...SEM_ENDERECO, ...enderecoSalvo(deOutro), customer_name: deOutro?.customer_name || '',
      customer_phone: deOutro ? formatarTelefone(deOutro.customer_phone) : '' }));
  };
  const recusaCupom = useRecusaDoCupom(cupom, cartTotal, form.customer_phone);
  const faltaCupom = cupom ? faltaParaCupom(cupom, cartTotal) : 0;
  const desconto = cupom && !faltaCupom && !recusaCupom ? descontoDoCupom(cart, cupom.percentual) : 0;
  const troca = recompensa ? Number(recompensa.dinheiro || 0) : 0;
  const produtos = Math.round((cartTotal - desconto + troca) * 100) / 100;
  const total = Math.round((produtos + taxa) * 100) / 100;
  const bairroFora = entrega && form.delivery_zone_id === BAIRRO_FORA;
  const faltaMinimo = entrega ? faltaParaMinimo(config, produtos) : 0;
  const pagaCom = form.payment_method === 'cash' ? parseTroco(form.change_for) : null;
  const trocoMaximo = entrega ? config?.delivery_max_change || 0 : 0;
  const fechada = storeIsClosed(config);
  const erroTelefone = conferirTelefone ? problemaTelefone(form.customer_phone) : null;
  // Endereço salvo e bairro ainda atendido: cartão com "Usar outro"; senão, os campos.
  const cartaoEndereco = entrega && !mudarEndereco && !!ultimo?.number && !!zone
    && ['address', 'number', 'delivery_zone_id'].every(k => form[k] === ultimo[k]);

  const esquecer = () => {
    esquecerDados();
    setSalvo(null);
    setLembrar(false);
    setUltimo(null);
    setMudarEndereco(true);
    setConferirTelefone(false);
    setForm(prev => ({ ...prev, mexeu: {}, ...SEM_ENDERECO, customer_name: '', customer_phone: '' }));
  };

  const confirmar = async (e) => {
    e.preventDefault();
    if (semFormas) return;
    const pedido = { ...form, delivery_type: tipo };
    const erro = problema(pedido, { zone, total, subtotal: produtos, config });
    if (erro) {
      setError(erro);
      if (problemaTelefone(form.customer_phone)) { setConferirTelefone(true); campoTelefone.current?.focus(); }
      return;
    }
    liberarSom(); // dentro do toque: assim o aviso de "pronto" pode tocar na página do pedido
    setSending(true);
    setError('');
    try {
      const res = await fetch(`${API}/api/public/pedido`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...(fid.token ? { 'X-Loja-Token': fid.token } : {}) },
        body: JSON.stringify(corpoDoPedido(pedido, cart, { cupom: desconto > 0 ? cupom : null, recompensa })),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Não foi possível enviar o pedido. Tente de novo.');
      sent.current = true;
      if (lembrar) salvarDados(pedido); else apagarDados();
      if (rascunho) rascunho.current = null;
      fid.setCupom(null);
      fid.setRecompensa(null);
      guardarPedido({ token: data.tracking_token, codigo: data.order_code });
      clearCart();
      navigate(loja(`/acompanhar/${data.tracking_token}`), {
        state: { novo: true, cliente: { customer_name: pedido.customer_name, customer_phone: pedido.customer_phone } },
      });
    } catch (err) {
      setError(err.message);
      if (recompensa) fid.recarregarConta(); // saldo mudou ou a sessão venceu
    } finally {
      setSending(false);
    }
  };

  if (cart.length === 0) {
    if (sent.current) return null;
    return (
      <main className="loja-sacola" data-testid="sacola-vazia">
        <h1 className="loja-titulo loja-sacola-titulo">Sacola</h1>
        <div className="loja-vazio">
          <svg width="72" height="72" viewBox="0 0 24 24" fill="none" stroke="var(--loja-destaque)" strokeWidth="1.6"
            strokeLinejoin="round" aria-hidden="true"><path d="M5 8h14l1 13H4zM8.5 8a3.5 3.5 0 017 0" /></svg>
          <p>{recompensa ? `Sua troca (${recompensa.nome}) está separada. Escolha pelo menos um item pago para levar junto.` : 'Sua sacola está vazia.'}</p>
          <button type="button" className="loja-botao" onClick={() => navigate(loja('/cardapio'))} data-testid="ver-cardapio">Ver o cardápio</button>
        </div>
      </main>
    );
  }

  return (
    <>
    <form onSubmit={confirmar} className="loja-sacola" noValidate>
      <h1 className="loja-titulo loja-sacola-titulo">Sacola</h1>
      <StoreStatusBanner config={config} />

      <section className="loja-sacola-itens" aria-label="Itens da sacola">
        {cart.map(item => (
          <div key={item.key} className="loja-sacola-item" data-testid={`cart-item-${item.product_id}`}>
            <Foto url={item.image_url} className="loja-sacola-foto" logo={40} />
            <div className="loja-sacola-item-info">
              <div className="loja-sacola-item-nome"><span className="loja-so-leitor">{item.quantity}×</span>{item.name}</div>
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
              <div className="loja-sacola-item-pe">
                <span className="loja-sacola-item-preco">{money(item.price * item.quantity)}</span>
                <span className="loja-qtd loja-qtd-caixa">
                  <button type="button" onClick={() => changeQuantity(item.key, -1)} data-testid={`menos-${item.product_id}`}
                    aria-label={item.quantity === 1 ? `Remover ${item.name}` : `Diminuir ${item.name}`}>−</button>
                  <span aria-live="polite">{item.quantity}</span>
                  <button type="button" onClick={() => changeQuantity(item.key, 1)} disabled={item.quantity >= MAXIMO_POR_ITEM}
                    aria-label={`Aumentar ${item.name}`} data-testid={`mais-${item.product_id}`}>+</button>
                </span>
              </div>
              {item.combo && (
                <div className="loja-sacola-combo" data-testid={`combo-na-sacola-${item.product_id}`}>
                  <span>
                    {item.quantity > 1 ? `${item.quantity}× ` : ''}{nomeDoCombo(item.name, item.combo)}
                    {descontoDoCombo(item.combo) > 0 && (
                      <span className="loja-ajuda">Desconto do combo: −{juntinho(money(descontoDoCombo(item.combo) * item.quantity))}</span>
                    )}
                    <button type="button" className="loja-link loja-link-suave" data-testid={`tirar-combo-${item.product_id}`}
                      onClick={() => replaceLine(item.key, item.product, { selected: item.choices, notes: item.notes, quantity: item.quantity })}>
                      Tirar a bebida</button>
                  </span>
                  <span className="loja-sacola-item-preco">{money(item.combo.price * item.quantity)}</span>
                </div>
              )}
            </div>
          </div>
        ))}

        {recompensa && (
          <div className="loja-sacola-item" data-testid="troca-na-sacola">
            <Foto url={recompensa.image_url} className="loja-sacola-foto" logo={40} />
            <div className="loja-sacola-item-info">
              <div className="loja-sacola-item-nome">{recompensa.nome}</div>
              <div className="loja-sacola-item-opcoes">Troca: {recompensa.pontos} pontos</div>
              <div className="loja-sacola-item-pe">
                <span className="loja-sacola-item-preco">{troca > 0 ? money(troca) : 'Grátis'}</span>
                <button type="button" className="loja-link loja-link-suave" onClick={() => fid.setRecompensa(null)}
                  data-testid="tirar-troca">Remover</button>
              </div>
            </div>
          </div>
        )}

        {cortesias(cart).map(c => (
          <div key={c.nome} className="loja-sacola-cortesia" data-testid="cortesia">
            <div><strong>{c.quantidade > 1 ? `${c.quantidade}× ` : ''}{c.nome}</strong> · cortesia do pedido direto</div>
            <div className="loja-sacola-gratis">Grátis</div>
          </div>
        ))}

        <button type="button" className="loja-link loja-sacola-mais" onClick={() => navigate(loja('/cardapio'))}
          data-testid="add-more">+ Adicionar mais itens</button>

        {fid.cupons_ativo && (
          <button type="button" className="loja-sacola-cupom" onClick={() => navigate(loja('/cupons'))} data-testid="sacola-cupom">
            <Bilhete />
            <span>
              <strong>{cupom ? `Cupom ${cupom.codigo}` : 'Tem cupom?'}</strong>
              <span>{!cupom ? 'Escolha um para este pedido'
                : faltaCupom > 0 ? `Faltam ${money(faltaCupom)} para valer`
                  : recusaCupom || (desconto > 0 ? `Você economiza ${money(desconto)}` : 'Não vale para itens em promoção')}</span>
            </span>
            <em>{cupom ? 'Mudar' : 'Ver'}</em>
          </button>
        )}
        {cupom && (
          <button type="button" className="loja-link loja-link-suave loja-esquecer" onClick={() => fid.setCupom(null)}
            data-testid="tirar-cupom">Tirar o cupom</button>
        )}
        {fid.pontos_ativo && (
          <button type="button" className="loja-sacola-pontos" onClick={() => navigate(loja('/pontos'))} data-testid="pontos-sacola">
            <Estrela />
            <span>
              <strong>{recompensa ? `${recompensa.pontos} pontos usados` : 'Use seus pontos'}</strong>
              <span>{conta ? `Saldo: ${conta.saldo - (recompensa?.pontos || 0)} pontos` : 'Entre na sua conta para trocar'}</span>
            </span>
            <em>{conta ? 'Trocar' : 'Entrar'}</em>
          </button>
        )}
      </section>

      <section className="loja-sacola-secao">
        <h2 className="loja-h2">Seus dados</h2>
        <label className="loja-campo">WhatsApp / telefone
          <input ref={campoTelefone} className="loja-input" type="tel" inputMode="tel" autoComplete="tel" required
            placeholder="(16) 99999-9999" value={form.customer_phone} aria-invalid={!!erroTelefone}
            aria-describedby={erroTelefone ? 'telefone-erro telefone-ajuda' : 'telefone-ajuda'}
            readOnly={!!telefoneDaConta} onChange={e => set('customer_phone', formatarTelefone(e.target.value))}
            onBlur={() => { if (form.customer_phone) setConferirTelefone(true); }} data-testid="input-phone" />
        </label>
        {erroTelefone && <p id="telefone-erro" className="loja-erro" data-testid="phone-error">{erroTelefone}</p>}
        {telefoneDaConta && (
          <p className="loja-ajuda" data-testid="telefone-da-conta">Telefone da sua conta de pontos.{' '}
            <button type="button" className="loja-link" onClick={naoSouEu} data-testid="nao-sou-eu">Não é você? Sair</button></p>
        )}
        <p id="telefone-ajuda" className="loja-ajuda">{fid.pontos_ativo || fid.cupons_ativo
          ? 'Usamos só para falar sobre este pedido e para seus cupons e pontos.'
          : 'Usamos só para falar sobre este pedido.'}</p>
        <label className="loja-campo">Nome
          <input className="loja-input" autoComplete="name" placeholder="Seu nome"
            value={form.customer_name} onChange={e => set('customer_name', e.target.value)} data-testid="input-name" />
        </label>
        <label className="loja-lembrar">
          <input type="checkbox" checked={lembrar} onChange={e => setLembrar(e.target.checked)} data-testid="lembrar" />
          <span>Lembrar meus dados neste aparelho
            <span className="loja-ajuda">Nome, telefone e endereço {telefoneDaConta ? 'vêm preenchidos no próximo pedido.' : 'ficam só aqui, para o próximo pedido vir preenchido.'}</span>
          </span>
        </label>
        {salvo && (
          <button type="button" className="loja-link loja-link-suave loja-esquecer" onClick={esquecer}
            data-testid="esquecer">{ESQUECER_TEXTO}</button>
        )}
      </section>

      <section className="loja-sacola-secao">
        <h2 className="loja-h2">{semFormas ? 'Entrega e retirada' : !entregaDisponivel ? 'Retirada no balcão' : retiradaDisponivel ? 'Como você quer receber?' : 'Entrega'}</h2>
        {entregaDisponivel && !retiradaDisponivel && <p className="loja-ajuda" data-testid="so-entrega">Agora estamos só com entrega, sem retirada no balcão.</p>}
        {entregaDisponivel && retiradaDisponivel && (
          <div className="loja-tipo" role="radiogroup" aria-label="Como você quer receber?">
            {[['delivery', 'Entrega'], ['retirada', 'Retirada']].map(([id, nome]) => (
              <label key={id} className={tipo === id ? 'marcada' : ''}>
                <input type="radio" name="tipo" checked={tipo === id} onChange={() => trocarTipo(id)}
                  data-testid={`delivery-${id}`} />
                {nome}
              </label>
            ))}
          </div>
        )}
        {semFormas ? (
          <div className="loja-sacola-aviso" role="status" data-testid="sem-formas">
            <p><strong>Agora não estamos com entrega nem com retirada.</strong> Sua sacola continua aqui: tente de novo mais tarde.</p>
          </div>
        ) : cartaoEndereco ? (
          <div className="loja-sacola-cartao" data-testid="endereco-salvo">
            <IconeLocal />
            <div>
              <div className="loja-ajuda">Entregar no mesmo endereço?</div>
              <div className="loja-sacola-cartao-titulo">{ruaENumero(form)}</div>
              <div className="loja-ajuda">{zone.name} · entrega {money(zone.fee)}</div>
            </div>
            <button type="button" className="loja-link" data-testid="alterar-endereco"
              onClick={() => { setMudarEndereco(true); mudarEnderecoPara(SEM_ENDERECO); }}>Usar outro</button>
          </div>
        ) : entrega ? (
          <>
            <EnderecoCampos form={form} zones={zones} onMudar={mudarEnderecoPara} retiradaDisponivel={retiradaDisponivel}
              onRetirar={() => trocarTipo('retirada')} />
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

      {!semFormas && <fieldset className="loja-sacola-secao loja-sacola-pagamento">
        <legend className="loja-h2">Como você quer pagar?</legend>
        {config?.online_pix_enabled && (
          <>
            <h3 className="loja-pagar-quando">Pagar agora, online</h3>
            <OpcaoPagamento forma={PIX_ONLINE} atual={form.payment_method} onEscolher={k => set('payment_method', k)} />
          </>
        )}
        <h3 className="loja-pagar-quando" data-testid="pagar-na-hora">{entrega ? 'Pagar na entrega' : 'Pagar na retirada'}</h3>
        {PAGAMENTOS_NA_HORA.map(m => (
          <React.Fragment key={m.key}>
            <OpcaoPagamento forma={!entrega && m.labelRetirada ? { ...m, label: m.labelRetirada } : m} atual={form.payment_method} onEscolher={k => set('payment_method', k)} />
            {m.key === 'voucher' && form.payment_method === 'voucher' && (
              <div className="loja-bandeiras" role="radiogroup" aria-label="Qual é a bandeira do voucher?" data-testid="bandeiras">
                <p>Qual é a bandeira?</p>
                {BANDEIRAS.map(b => (
                  <label key={b.key} className="loja-opcao">
                    <input type="radio" name="bandeira" checked={form.voucher_brand === b.key}
                      onChange={() => set('voucher_brand', b.key)} data-testid={`bandeira-${b.key}`} />
                    {b.label}
                  </label>
                ))}
              </div>
            )}
          </React.Fragment>
        ))}
        {['pix', 'credit', 'debit', 'voucher'].includes(form.payment_method) && (
          <p className="loja-ajuda" data-testid="ajuda-maquininha">
            {entrega ? 'O motoboy leva a maquininha.' : 'Você paga na maquininha, no balcão.'} Não pedimos dados de cartão no site.
          </p>
        )}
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
      </fieldset>}

      <section className="loja-sacola-totais" aria-label="Resumo">
        <div><span>Itens</span><span>{money(cartTotal + troca)}</span></div>
        {desconto > 0 && (
          <div className="loja-sacola-desconto"><span>Cupom {cupom.codigo}</span><span data-testid="desconto">− {money(desconto)}</span></div>
        )}
        {entrega && (
          <div><span>Taxa de entrega{zone ? ` (${zone.name})` : ''}</span>
            <span>{zone ? money(taxa) : bairroFora ? 'não atendido' : 'escolha o bairro'}</span></div>
        )}
        <div className="loja-sacola-linha" />
        <div className="loja-sacola-total"><span>Total</span><span data-testid="total">{money(total)}</span></div>
        {fid.pontos_ativo && (
          <strong data-testid="rende">Este pedido rende {pontosDoPedido(produtos, fid.pontos_por_real)} pontos{conta ? '' : ' para quem tem conta'}</strong>
        )}
        {(desconto > 0 || recompensa) && (
          <p className="loja-ajuda" data-testid="aviso-valor">O valor final é o que aparece no pedido confirmado.
            {recompensa && conta && ` A troca vale com o telefone da conta (${conta.telefone_mascarado}).`}</p>
        )}
      </section>

      <div className="loja-sacola-enviar">
        {error && <p className="loja-erro" role="alert" data-testid="order-error">{error}</p>}
        <button type="submit" className="loja-botao-principal" disabled={sending || fechada || semFormas} data-testid="submit-order">
          {sending ? 'Enviando…' : fechada ? 'Loja fechada agora' : semFormas ? 'Sem entrega nem retirada agora' : `Confirmar pedido · ${money(total)}`}
        </button>
      </div>
      <FooterTecnoDias />
    </form>

      {editando && (
        <ProdutoSheet product={editando.product} onClose={() => setEditando(null)}
          inicial={{ selected: editando.choices, notes: editando.notes, quantity: editando.quantity, combo: editando.combo }}
          onAdd={(product, opts) => replaceLine(editando.key, product, opts)} />
      )}
    </>
  );
}
