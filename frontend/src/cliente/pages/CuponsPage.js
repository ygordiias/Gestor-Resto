// Cupons: cartões picotados com "Usar". O desconto aparece na sacola e quem confirma é o pedido.
import React from 'react';
import FooterTecnoDias from '../components/FooterTecnoDias';
import { Bilhete, Certo } from '../components/Icones';
import { useFidelidade } from '../FidelidadeProvider';
import { dataCurta, juntinho } from '../fidelidade';
import { money } from '../escolhas';

const nada = () => {};

export default function CuponsPage({ onAviso = nada }) {
  const { cupons_ativo: ativo, cupons, cupom, setCupom, carregando } = useFidelidade();
  const usar = (c) => {
    const tirar = cupom?.codigo === c.codigo;
    setCupom(tirar ? null : c);
    onAviso(tirar ? 'Cupom retirado' : `Cupom ${c.codigo} na sacola`);
  };
  return (
    <main className="loja-coluna loja-cupons" data-testid="cupons">
      <header className="loja-faixa loja-faixa-laranja">
        <h1 className="loja-titulo">Cupons</h1>
        <p>{ativo ? 'Escolha um e ele já entra na sacola. Vale um cupom por pedido.' : 'Descontos para quem pede direto com a gente.'}</p>
      </header>
      <div className="loja-cupons-lista">
        {carregando ? (
          <div className="loja-cupom loja-cupom-aviso" role="status"><p>Carregando…</p></div>
        ) : !ativo || cupons.length === 0 ? (
          <div className="loja-cupom loja-cupom-aviso" data-testid={ativo ? 'sem-cupons' : 'cupons-em-breve'}>
            <Bilhete t={44} />
            <strong>{ativo ? 'Nenhum cupom hoje' : 'Em breve'}</strong>
            <p>{ativo ? 'Quando tiver um cupom valendo, ele aparece aqui.' : 'Estamos preparando os cupons. Quando começar, eles aparecem aqui.'}</p>
          </div>
        ) : cupons.map(c => {
          const usando = cupom?.codigo === c.codigo;
          const regras = [
            c.minimo > 0 ? `Em pedidos a partir de ${juntinho(money(c.minimo))}, sem a taxa.` : 'Vale para entrega e retirada.',
            c.fim ? `Até ${dataCurta(c.fim)}.` : '',
          ].filter(Boolean).join(' ');
          return (
            <article key={c.codigo} className="loja-cupom" data-testid={`cupom-${c.codigo}`}>
              <div className="loja-cupom-cima">
                <div className="loja-cupom-valor"><strong>{c.percentual}%</strong><span>de desconto</span></div>
                <div><h2>{c.titulo}</h2><p>{regras}</p></div>
              </div>
              <div className="loja-cupom-picote" aria-hidden="true" />
              <div className="loja-cupom-baixo">
                <span className="loja-cupom-codigo">{c.codigo}</span>
                <button type="button" className={`loja-botao ${usando ? 'loja-botao-escuro' : ''}`} aria-pressed={usando}
                  onClick={() => usar(c)} data-testid={`usar-${c.codigo}`}>{usando && <Certo t={18} />}{usando ? 'Na sacola' : 'Usar'}</button>
              </div>
            </article>
          );
        })}
      </div>
      {ativo && cupons.length > 0 && <p className="loja-ilustrativa">Um uso por telefone. Não soma com item em promoção.</p>}
      <FooterTecnoDias />
    </main>
  );
}
