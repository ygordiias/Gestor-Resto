// Cabeçalho do Início: logo, título, nome da loja das Configurações (sem nome cadastrado, "Cardápio")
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

export default function LojaCabecalho({ titulo = 'Paz! O que vai ser hoje?' }) {
  const config = useLojaConfig();
  const nome = nomeDaLoja(config);
  const selo = seloHorario(config);
  return (
    <header className="loja-cabecalho" data-testid="loja-cabecalho">
      <LogoEmaus tamanho={44} />
      <div className="loja-cabecalho-texto">
        <h1 className="loja-titulo">{titulo}</h1>
        <div className="loja-cabecalho-linha">
          <span data-testid="loja-nome">{config ? (nome || 'Cardápio') : ' '}</span>
          {selo && (
            <span className={`loja-selo ${selo.aberto ? 'loja-selo-aberto' : 'loja-selo-fechado'}`} data-testid="loja-selo">
              <span className="loja-selo-ponto" aria-hidden="true" />{selo.texto}
            </span>
          )}
        </div>
      </div>
    </header>
  );
}
