// Início: destaques, atalhos por categoria com foto, pontos, itens do cardápio com preço e cupom.
import React, { useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import LojaCabecalho from '../components/LojaCabecalho';
import StoreStatusBanner from '../components/StoreStatusBanner';
import PedidoEmAndamento from '../components/PedidoEmAndamento';
import SaudacaoCliente from '../components/SaudacaoCliente';
import Destaques from '../components/Destaques';
import InstalarApp from '../components/InstalarApp';
import FooterTecnoDias from '../components/FooterTecnoDias';
import SemCardapio from '../components/SemCardapio';
import Foto from '../components/Foto';
import { Certo, Estrela } from '../components/Icones';
import { Preco } from '../components/ProdutoCard';
import { BarraDePontos, textoProximaTroca } from './PontosPage';
import { useCardapio } from '../Cardapio';
import { useLojaConfig } from '../LojaConfig';
import { useFidelidade } from '../FidelidadeProvider';
import { fotoDaCategoria, montarSecoes } from '../secoes';
import { formasDeReceber } from '../sacola';
import { loja } from '../rotas';

const FILEIRAS = 2;
const POR_FILEIRA = 8;
const nada = () => {};

function ComoReceber({ config, tipo, onTipo }) {
  if (!config) return <div className="loja-tipo loja-tipo-inicio" aria-hidden="true" />;
  const { entrega, retirada } = formasDeReceber(config);
  if (!entrega || !retirada) {
    return (
      <p className="loja-tipo-unico" data-testid="so-uma-forma">
        {entrega ? 'Agora: só entrega' : retirada ? 'Agora: só retirada no balcão' : 'Agora não estamos entregando nem com retirada'}
      </p>
    );
  }
  return (
    <div className="loja-tipo loja-tipo-inicio" role="group" aria-label="Como quer receber">
      {[['delivery', 'Entrega'], ['retirada', 'Retirar']].map(([id, nome]) => (
        <button key={id} type="button" className={tipo === id ? 'marcada' : ''} aria-pressed={tipo === id}
          onClick={() => onTipo(id)} data-testid={`inicio-${id}`}>{tipo === id && <Certo />}{nome}</button>
      ))}
    </div>
  );
}

function CartaoPontos({ fid, onIr }) {
  const { pontos_ativo: ativo, conta } = fid;
  return (
    <button type="button" className="loja-inicio-pontos" onClick={onIr} data-testid="inicio-pontos">
      <span className="loja-inicio-pontos-topo">
        <Estrela t={28} /><span>{conta ? 'Seus pontos' : 'Pontos'}</span>
        {conta ? <strong>{conta.saldo}</strong> : !ativo && <em>Em breve</em>}
      </span>
      {conta && <BarraDePontos saldo={conta.saldo} />}
      <span className="loja-inicio-pontos-texto">
        {!ativo ? 'Seus pedidos pelo site vão virar pontos para trocar.'
          : conta ? textoProximaTroca(fid.recompensas, conta.saldo) : 'Junte pontos nos pedidos pelo site e troque por itens do cardápio.'}
      </span>
    </button>
  );
}

export default function InicioPage({ onAbrir = nada, tipo = 'delivery', onTipo = nada }) {
  const navigate = useNavigate();
  const config = useLojaConfig();
  const fid = useFidelidade();
  const { products, categories, loading, erro, recarregar } = useCardapio();
  const secoes = useMemo(() => montarSecoes(products, categories).map(s => ({ ...s, foto: fotoDaCategoria(s.produtos) })), [products, categories]);
  // Na fileira, quem tem foto vem antes; a ordem do Gestor continua dentro de cada grupo.
  const fileiras = useMemo(() => secoes.slice(0, FILEIRAS).map(s => ({
    ...s, itens: [...s.produtos.filter(p => p.image_url), ...s.produtos.filter(p => !p.image_url)].slice(0, POR_FILEIRA),
  })), [secoes]);
  const abrirCategoria = (secao) => navigate(loja('/cardapio'), { state: { secao } });
  const cupom = fid.cupons[0];

  return (
    <main className="loja-pagina loja-inicio" data-testid="inicio">
      <LojaCabecalho />
      <StoreStatusBanner config={config} />
      <PedidoEmAndamento />
      {(config || !erro) && <ComoReceber config={config} tipo={tipo} onTipo={onTipo} />}
      <Destaques produtos={products} carregando={loading} onPedir={onAbrir} />
      {erro && <SemCardapio onTentar={recarregar} />}

      {secoes.length > 0 && (
        <nav className="loja-atalhos" aria-label="Categorias" data-testid="atalhos">
          {secoes.map(s => (
            <button key={s.id} type="button" onClick={() => abrirCategoria(s.id)} data-testid={`atalho-${s.id}`}>
              <Foto url={s.foto} className="loja-atalho-foto" logo={40} /><span>{s.name}</span>
            </button>
          ))}
        </nav>
      )}

      <CartaoPontos fid={fid} onIr={() => navigate(loja('/pontos'))} />

      {fileiras.map(s => (
        <section key={s.id} className="loja-fileira" aria-label={s.name} data-testid={`fileira-${s.id}`}>
          <div className="loja-fileira-topo">
            <h2 className="loja-titulo">{s.name}</h2>
            <button type="button" className="loja-link" onClick={() => abrirCategoria(s.id)}
              aria-label={`Ver tudo de ${s.name}`}>Ver tudo</button>
          </div>
          <div className="loja-fileira-itens">
            {s.itens.map(p => (
              <button key={p.id} type="button" className="loja-mini" onClick={() => onAbrir(p)} data-testid={`mini-${p.id}`}>
                <Foto url={p.image_url} className="loja-mini-foto" logo={64} />
                <span className="loja-mini-info"><span className="loja-mini-nome">{p.name}</span><Preco product={p} /></span>
              </button>
            ))}
          </div>
        </section>
      ))}

      {cupom && (
        <section className="loja-inicio-cupom" aria-label="Cupom em destaque" data-testid="inicio-cupom">
          <h2 className="loja-titulo">Cupom em destaque</h2>
          <div className="loja-bilhete-laranja">
            <div className="loja-bilhete-valor"><strong>{cupom.percentual}%</strong><span>de desconto</span></div>
            <div className="loja-bilhete-texto">
              <span>{cupom.titulo}</span>
              <button type="button" onClick={() => navigate(loja('/cupons'))}>Ver cupons</button>
            </div>
          </div>
        </section>
      )}

      <SaudacaoCliente />
      {products.length > 0 && <p className="loja-ilustrativa" data-testid="aviso-imagens">Imagens meramente ilustrativas</p>}
      <InstalarApp />
      <FooterTecnoDias />
    </main>
  );
}
