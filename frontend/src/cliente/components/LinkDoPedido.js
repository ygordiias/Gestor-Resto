// Link secreto do pedido, com botão de copiar (confirmação).
import React, { useRef, useState } from 'react';

export default function LinkDoPedido({ link }) {
  const campo = useRef(null);
  const [aviso, setAviso] = useState('');
  if (!link) return null;
  const copiar = async () => {
    try {
      await navigator.clipboard.writeText(link);
      setAviso('Link copiado');
    } catch (_) {
      // Navegador sem acesso à área de transferência: deixa o texto marcado para copiar à mão.
      campo.current?.select();
      setAviso('Link marcado: toque em Copiar');
    }
  };
  return (
    <div data-testid="link-do-pedido">
      <div className="loja-link-pedido">
        <input ref={campo} className="loja-input" readOnly value={link} aria-label="Link do pedido" onFocus={e => e.target.select()} />
        <button type="button" onClick={copiar} data-testid="copiar-link">Copiar link</button>
      </div>
      <p className="loja-ajuda" role="status">{aviso || 'Quem tiver este link vê o andamento do pedido.'}</p>
    </div>
  );
}
