// Pontos (design Pontos.dc.html): só o visual, com "Em breve". Ainda sem regra, saldo nem resgate:
// nada aqui calcula, guarda ou promete pontos.
import React from 'react';
import { useNavigate } from 'react-router-dom';
import LojaTopo from '../components/LojaTopo';
import LogoEmaus from '../components/LogoEmaus';
import FooterTecnoDias from '../components/FooterTecnoDias';
import { loja } from '../rotas';

const PASSOS = [
  'Peça direto com a gente, pelo site ou pelo WhatsApp.',
  'Cada pedido direto vai somar pontos para você.',
  'Troque os pontos por recompensas e retire no balcão.',
];

export default function PontosPage() {
  const navigate = useNavigate();
  return (
    <div className="loja-pontos" data-testid="pontos">
      <LojaTopo titulo="Seus pontos" onVoltar={() => navigate(loja())} />

      <section className="loja-pontos-cartao" aria-label="Pontos EMAÚS">
        <div className="loja-pontos-cartao-topo"><span>Programa de pontos</span><span className="loja-pontos-marca">PONTOS EMAÚS</span></div>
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

      <section className="loja-sacola-secao">
        <h2 className="loja-h2">Trocar pontos</h2>
        <div className="loja-pontos-recompensas">
          {[1, 2].map(n => (
            <div key={n} className="loja-pontos-recompensa" aria-hidden={n > 1 ? 'true' : undefined}>
              <div className="loja-sem-foto"><LogoEmaus tamanho={40} /></div>
              <div className="loja-pontos-recompensa-info">
                <div className="loja-pontos-recompensa-nome">Recompensas</div>
                <div className="loja-pontos-recompensa-botao">Em breve</div>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="loja-sacola-secao">
        <h2 className="loja-h2">Histórico</h2>
        <p className="loja-ajuda">Seus pontos vão aparecer aqui quando o programa começar.</p>
      </section>

      <FooterTecnoDias />
    </div>
  );
}
