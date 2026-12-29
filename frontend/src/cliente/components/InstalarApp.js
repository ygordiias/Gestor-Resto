// "Instalar o app" discreto no fim do Início. Some quando o app já está aberto pelo ícone
// e quando o navegador não oferece instalação.
import React, { useState, useSyncExternalStore } from 'react';
import { aoMudarConvite, ehIphone, instalar, jaInstalado, lerConvite } from '../instalarApp';

export default function InstalarApp() {
  const convite = useSyncExternalStore(aoMudarConvite, lerConvite);
  const [dica, setDica] = useState(false);
  const iphone = ehIphone();
  if (jaInstalado() || (!convite && !iphone)) return null;
  return (
    <div className="loja-instalar">
      <button type="button" className="loja-link" onClick={() => (convite ? instalar() : setDica(d => !d))}
        aria-expanded={convite ? undefined : dica} data-testid="instalar-app">Instalar o app</button>
      {dica && !convite && (
        <p role="status" data-testid="instalar-dica">
          Toque em <strong>Compartilhar</strong> › <strong>Adicionar à Tela de Início</strong>.
        </p>
      )}
    </div>
  );
}
