// Pontos: saldo, barra até 500, faixas com as trocas e extrato. Desligado no Gestor (ou sem resposta
// do servidor), mostra só "Em breve": nada aqui calcula, guarda ou promete pontos.
import React, { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import LojaTopo from '../components/LojaTopo';
import FooterTecnoDias from '../components/FooterTecnoDias';
import Foto from '../components/Foto';
import { Certo, Estrela } from '../components/Icones';
import { AcessoPontos, contaPendente } from '../components/ContaPontos';
import { useFidelidade } from '../FidelidadeProvider';
import { dataCurta, juntinho, MAXIMO_PONTOS, porFaixa, proximaTroca } from '../fidelidade';
import { money } from '../escolhas';
import { loja } from '../rotas';

const PASSOS = [
  'Peça direto com a gente, pelo site.',
  'Cada pedido direto vai somar pontos para você.',
  'Troque os pontos por itens do cardápio.',
];
const TIPOS = { ganho: 'Pedido entregue', troca: 'Troca na sacola', devolucao: 'Troca devolvida', estorno: 'Pedido cancelado' };
const nada = () => {};

export function BarraDePontos({ saldo, marcas = false }) {
  const parte = Math.max(0, Math.min(1, saldo / MAXIMO_PONTOS));
  return (
    <span className="loja-barra-pontos">
      <span className="loja-barra-pontos-trilho" role="progressbar" aria-label="Seus pontos até 500"
        aria-valuemin={0} aria-valuemax={MAXIMO_PONTOS} aria-valuenow={Math.max(0, Math.min(MAXIMO_PONTOS, saldo))}>
        <span className="loja-barra-pontos-cheia" style={{ transform: `translateX(${(parte - 1) * 100}%)` }} />
        {marcas && [20, 40, 60, 80].map(x => <i key={x} style={{ left: `${x}%` }} />)}
      </span>
      {marcas && (
        <span className="loja-barra-pontos-numeros" aria-hidden="true">
          {[100, 200, 300, 400].map((n, i) => <span key={n} style={{ left: `${(i + 1) * 20}%` }}>{n}</span>)}
          <span className="fim">500</span>
        </span>
      )}
    </span>
  );
}

export function textoProximaTroca(recompensas, saldo) {
  const r = proximaTroca(recompensas, saldo);
  if (!r) return recompensas.length ? 'Você já pode trocar por qualquer item.' : 'As trocas aparecem aqui em breve.';
  const falta = r.pontos - saldo;
  return `${falta === 1 ? 'Falta 1 ponto' : `Faltam ${falta} pontos`} para ${r.nome}${r.dinheiro > 0 ? ` por mais ${juntinho(money(r.dinheiro))}` : ' grátis'}.`;
}

function EmBreve() {
  const navigate = useNavigate();
  return (
    <div className="loja-coluna loja-pontos" data-testid="pontos">
      <LojaTopo titulo="Pontos" onVoltar={() => navigate(loja())} />
      <section className="loja-pontos-cartao" aria-label="Pontos EMAÚS">
        <Estrela t={40} />
        <div className="loja-pontos-breve" data-testid="pontos-em-breve">Em breve</div>
        <p>Estamos preparando os pontos dos pedidos diretos. Quando começar, avisamos por aqui.</p>
      </section>
      <section className="loja-sacola-secao">
        <h2 className="loja-h2">Como vai funcionar</h2>
        <ol className="loja-pontos-passos">
          {PASSOS.map((t, n) => <li key={t}><span aria-hidden="true">{n + 1}</span>{t}</li>)}
        </ol>
        <p className="loja-ajuda">As regras, o valor dos pontos e as recompensas serão divulgados quando o programa começar.</p>
      </section>
      <FooterTecnoDias />
    </div>
  );
}

function Troca({ r, livre, conta, escolhida, onTrocar, onEntrar }) {
  const falta = conta ? r.pontos - livre : 0;
  const bloqueada = !escolhida && falta > 0;
  return (
    <div className="loja-troca" data-testid={`troca-${r.id}`}>
      <Foto url={r.image_url} className="loja-troca-foto" logo={48} />
      <div className="loja-troca-info">
        <span className="loja-troca-nome">{r.nome}</span>
        <span className="loja-troca-custo">{r.pontos} pontos{r.dinheiro > 0 && <> + <span>{money(r.dinheiro)}</span></>}</span>
        <span className="loja-ajuda">{r.dinheiro > 0 ? 'Em vez de' : 'Grátis, em vez de'} {money(r.preco)}</span>
        <button type="button" className={`loja-botao ${escolhida ? 'loja-botao-escuro' : bloqueada ? 'loja-botao-vazio' : ''}`}
          disabled={bloqueada} aria-pressed={conta ? escolhida : undefined} onClick={conta ? onTrocar : onEntrar} data-testid={`trocar-${r.id}`}>
          {escolhida && <Certo t={18} />}
          {!conta ? 'Entrar para trocar' : escolhida ? 'Na sacola' : bloqueada ? (falta === 1 ? 'Falta 1 ponto' : `Faltam ${falta} pontos`) : 'Trocar'}
        </button>
      </div>
    </div>
  );
}

export default function PontosPage({ onAviso = nada }) {
  const fid = useFidelidade();
  const navigate = useNavigate();
  const { pontos_ativo: ativo, pontos_por_real: porReal, recompensas, conta, recompensa, setRecompensa, sair, recarregarConta } = fid;
  const acesso = useRef(null);
  const [modo, setModo] = useState(useLocation()?.state?.modo === 'entrar' ? 'entrar' : 'criar');
  useEffect(() => { recarregarConta(); }, [recarregarConta]);
  if (!ativo) return <EmBreve />;

  // Uma troca por pedido: escolher outra substitui, então os pontos da atual voltam a contar.
  const livre = conta ? conta.saldo : 0;
  const mostrado = livre - (recompensa?.pontos || 0);
  const trocar = (r) => {
    const tirar = recompensa?.id === r.id;
    setRecompensa(tirar ? null : r);
    onAviso(tirar ? 'Troca retirada' : `${r.nome} na sacola`);
  };
  const irEntrar = () => {
    setModo('entrar');
    acesso.current?.scrollIntoView?.({ block: 'start' });
  };
  const pendente = contaPendente(conta);
  // Quem já tinha conta e se cadastrou de novo por engano volta para o PIN antigo.
  const usarOutra = () => { sair(); setModo('entrar'); };

  return (
    <main className="loja-coluna loja-pontos" data-testid="pontos">
      <header className="loja-faixa loja-faixa-escura">
        <h1 className="loja-titulo">Pontos</h1>
        {conta ? (
          <>
            <div className="loja-saldo"><strong data-testid="saldo">{mostrado}</strong><span>pontos para trocar</span></div>
            <BarraDePontos saldo={mostrado} marcas />
            <p>{textoProximaTroca(recompensas, mostrado)}</p>
            {recompensa && <p data-testid="pontos-reservados">{recompensa.pontos} pontos separados na sacola, para {recompensa.nome}.</p>}
          </>
        ) : <p>Peça pelo site, junte pontos e troque por itens do cardápio.</p>}
      </header>

      {!conta && <div ref={acesso} className="loja-conta-ancora"><AcessoPontos modo={modo} onModo={setModo} /></div>}
      {pendente && (
        <section className="loja-conta" role="status" data-testid="conta-pendente">
          <h2 className="loja-titulo">Pronto!</h2>
          <p><strong>Sua conta fica ativa no seu primeiro pedido pelo site com este telefone.</strong></p>
          <p>{[conta.nome, conta.telefone_mascarado].filter(Boolean).join(' · ')}</p>
          <button type="button" className="loja-botao" onClick={() => navigate(loja('/cardapio'))} data-testid="pendente-pedir">Fazer meu pedido</button>
          <button type="button" className="loja-link" onClick={usarOutra} data-testid="pendente-entrar">Já tinha conta com este telefone? Entre com o seu PIN</button>
        </section>
      )}

      <p className="loja-pontos-regra">
        <strong>Cada R$ 1 vale {porReal === 1 ? '1 ponto' : `${String(porReal).replace('.', ',')} pontos`}</strong> nos pedidos pelo site, sem contar a entrega.
        Os pontos entram quando o pedido é entregue. Uma troca por pedido, junto com pelo menos um item pago.
      </p>

      {porFaixa(recompensas).map(f => {
        const liberada = conta && livre >= f.itens[0].pontos;
        return (
          <section key={f.nome} className="loja-faixa-trocas" aria-label={f.nome}>
            <div className="loja-faixa-trocas-topo">
              <h2 className="loja-titulo">{f.nome}</h2>
              {conta && <span className={`loja-etiqueta ${liberada ? 'escura' : ''}`}>{liberada ? <><Certo t={14} />Liberada</> : 'Bloqueada'}</span>}
            </div>
            {f.itens.map(r => (
              <Troca key={r.id} r={r} livre={livre} conta={conta} escolhida={recompensa?.id === r.id}
                onTrocar={() => trocar(r)} onEntrar={irEntrar} />
            ))}
          </section>
        );
      })}

      {conta && (
        <section className="loja-sacola-secao" data-testid="extrato">
          <h2 className="loja-titulo loja-extrato-titulo">Extrato</h2>
          {conta.extrato?.length ? conta.extrato.map((l, i) => (
            <div key={`${l.em}-${i}`} className="loja-extrato">
              <span>{l.descricao || TIPOS[l.tipo] || 'Pontos'}<span className="loja-ajuda">{dataCurta(l.em)}</span></span>
              <strong>{l.pontos > 0 ? `+${l.pontos}` : `−${Math.abs(l.pontos)}`}</strong>
            </div>
          )) : <p className="loja-ajuda">Seus pontos vão aparecer aqui depois do primeiro pedido entregue.</p>}
          <p className="loja-ajuda">Conta: {[conta.nome, conta.telefone_mascarado].filter(Boolean).join(' · ')}</p>
          <button type="button" className="loja-link loja-esquecer" onClick={sair} data-testid="pontos-sair">Sair da conta de pontos</button>
        </section>
      )}
      <p className="loja-ilustrativa">Pedidos pelo iFood e pela 99 não somam pontos.<br />Imagens meramente ilustrativas</p>
      <FooterTecnoDias />
    </main>
  );
}
