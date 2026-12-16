// Cabeçalho do cardápio: nome da loja das Configurações (sem nome cadastrado, "Cardápio").
import React from 'react';
import { nomeDaLoja, useLojaConfig } from '../LojaConfig';

export default function LojaCabecalho({ children }) {
  const config = useLojaConfig();
  const nome = nomeDaLoja(config);
  return (
    <header className="loja-cabecalho" data-testid="loja-cabecalho">
      <div>
        <h1 className="loja-marca" data-testid="loja-nome">{config ? (nome || 'Cardápio') : ' '}</h1>
      </div>
      {children}
    </header>
  );
}
