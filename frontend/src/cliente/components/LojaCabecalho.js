// Cabeçalho do cardápio: logo + nome da loja das Configurações (sem nome cadastrado, "Cardápio")
// e o selo "Aberto agora"/"Fechado" pelo horário cadastrado (sem horário, sem selo).
import React from 'react';
import { nomeDaLoja, useLojaConfig } from '../LojaConfig';
import LogoEmaus from './LogoEmaus';
import { situacao } from '../horario';

export function seloHorario(config, agora = Date.now()) {
  const st = situacao(config, agora);
  if (!st) return null;
  return st.aberto ? { aberto: true, texto: 'Aberto agora' } : { aberto: false, texto: 'Fechado' };
}

export default function LojaCabecalho({ children }) {
  const config = useLojaConfig();
  const nome = nomeDaLoja(config);
  const selo = seloHorario(config);
  return (
    <header className="loja-cabecalho" data-testid="loja-cabecalho">
      <div className="loja-cabecalho-marca">
        <LogoEmaus tamanho={44} />
        <h1 className="loja-marca" data-testid="loja-nome">{config ? (nome || 'Cardápio') : ' '}</h1>
      </div>
      {selo && (
        <span className={`loja-selo ${selo.aberto ? 'loja-selo-aberto' : 'loja-selo-fechado'}`}
          data-testid="loja-selo">
          <span className="loja-selo-ponto" aria-hidden="true" />{selo.texto}
        </span>
      )}
      {children}
    </header>
  );
}
