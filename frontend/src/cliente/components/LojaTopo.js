// Topo das telas internas do site: botão voltar redondo (44 px) e título.
import React from 'react';

export function IconeVoltar() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7" /></svg>
  );
}

export default function LojaTopo({ titulo, onVoltar, rotuloVoltar = 'Voltar ao cardápio', testId = 'loja-voltar', children }) {
  return (
    <header className="loja-topo">
      <button type="button" className="loja-voltar" onClick={onVoltar} aria-label={rotuloVoltar} data-testid={testId}>
        <IconeVoltar />
      </button>
      <h1 className="loja-titulo" style={{ flex: 1 }}>{titulo}</h1>
      {children}
    </header>
  );
}
