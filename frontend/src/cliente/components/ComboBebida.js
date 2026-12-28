// "Transformar em combo" na folha do lanche: abre a lista de bebidas; escolhida uma, mostra só ela.
import React, { useState } from 'react';
import { descontoDoCombo, money } from '../escolhas';

function Desconto({ bebida }) {
  const menos = descontoDoCombo(bebida);
  return menos > 0 ? <span className="loja-ajuda">De {money(bebida.menu_price)} · desconto do combo {money(menos)}</span> : null;
}

export default function ComboBebida({ bebidas, escolhida, onEscolher }) {
  const [aberto, setAberto] = useState(false);
  const menor = Math.min(...bebidas.map(b => b.price));
  const escolher = (id) => { onEscolher(id); setAberto(false); };

  return (
    <fieldset className="loja-grupo" data-testid="combo">
      <legend>
        <span>
          <span className="loja-h2">Transformar em combo</span>
          <span className="loja-ajuda">Leve uma bebida junto, a partir de {money(menor)}</span>
        </span>
        <span className="loja-grupo-opcional">OPCIONAL</span>
      </legend>
      {escolhida && !aberto && (
        <div className="loja-opcao marcada" data-testid="combo-escolhido">
          <span className="loja-opcao-nome">Combo: + {escolhida.name} {money(escolhida.price)}<Desconto bebida={escolhida} /></span>
          <button type="button" className="loja-link loja-link-suave" onClick={() => escolher(null)} data-testid="combo-tirar">Tirar</button>
        </div>
      )}
      <button type="button" className="loja-opcao loja-combo-abrir" aria-expanded={aberto} onClick={() => setAberto(a => !a)}
        data-testid="combo-abrir">
        {aberto ? 'Fechar a lista' : escolhida ? 'Trocar a bebida' : 'Escolher a bebida'}
        <span aria-hidden="true">{aberto ? '−' : '+'}</span>
      </button>
      {aberto && bebidas.map(b => (
        <label key={b.id} className={`loja-opcao ${escolhida?.id === b.id ? 'marcada' : ''}`}>
          <input type="radio" name="combo-bebida" checked={escolhida?.id === b.id} onChange={() => escolher(b.id)}
            onClick={() => escolhida?.id === b.id && setAberto(false)} data-testid={`combo-${b.id}`} />
          <span className="loja-opcao-nome">{b.name}<Desconto bebida={b} /></span>
          <strong>+ {money(b.price)}</strong>
        </label>
      ))}
    </fieldset>
  );
}
