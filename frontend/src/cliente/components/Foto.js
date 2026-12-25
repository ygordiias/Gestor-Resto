// Foto de produto com o lugar reservado; sem foto (ou foto quebrada), o logo no fundo laranja-claro.
import React, { useState } from 'react';
import LogoEmaus from './LogoEmaus';

export default function Foto({ url, className = '', logo = 48, testId, alt = '' }) {
  const [quebrou, setQuebrou] = useState(null);
  if (!url || quebrou === url) {
    return <span className={`${className} loja-sem-foto`} data-testid={testId}><LogoEmaus tamanho={logo} /></span>;
  }
  return <img src={url} alt={alt} className={className} loading="lazy" decoding="async" onError={() => setQuebrou(url)} />;
}
