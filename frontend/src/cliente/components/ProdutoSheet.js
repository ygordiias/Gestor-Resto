// Folha do produto (design Produto no celular, DesktopProduto no computador): foto grande, descrição
// completa, escolhas, observação e "Adicionar • R$" presos embaixo. O servidor confere tudo de novo.
// inicial (opcional): editar uma linha da sacola, com escolhas, observação e quantidade já marcadas.
import React, { useEffect, useRef, useState } from 'react';
import { contar, missingGroup, money, mudarQuantidade, precoComCombo, regraDoGrupo, toggleOption, unitPrice, visibleGroups } from '../escolhas';
import ComboBebida from './ComboBebida';
import { useCardapio } from '../Cardapio';
import { Preco } from './ProdutoCard';
import LogoEmaus from './LogoEmaus';
import { menosMovimento } from './CategoriaNav';
import { useVoltarFecha } from '../useVoltarFecha';
import { MAXIMO_POR_ITEM } from '../sacola';

const NOTES_MAX = 140;

function Quantidade({ valor, onMenos, onMais, menosOff, maisOff, rotulo, testId }) {
  return (
    <span className="loja-qtd">
      {valor > 0 && (
        <>
          <button type="button" onClick={onMenos} disabled={menosOff} aria-label={`Diminuir ${rotulo}`} data-testid={`${testId}-menos`}>−</button>
          <span aria-live="polite" data-testid={`${testId}-qtd`}>{valor}</span>
        </>
      )}
      <button type="button" onClick={onMais} disabled={maisOff} aria-label={`Aumentar ${rotulo}`} data-testid={`${testId}-mais`}>+</button>
    </span>
  );
}

export default function ProdutoSheet({ product, onClose: aoFechar, onAdd, inicial }) {
  const [selected, setSelected] = useState(inicial?.selected || {});
  const [notes, setNotes] = useState(inicial?.notes || '');
  const [semFoto, setSemFoto] = useState(false);
  const [quantity, setQuantity] = useState(inicial?.quantity || 1);
  const { combo: opcoesCombo } = useCardapio();
  const bebidas = (product.combo && opcoesCombo?.drinks) || [];
  const [comboId, setComboId] = useState(inicial?.combo?.id || null);
  const combo = bebidas.find(b => b.id === comboId) || null; // bebida que saiu do cardápio não fica marcada
  const folha = useRef(null);
  const fechando = useRef(false);
  // Desce antes de sair (só transform); sem animação disponível ou com "reduzir movimento", fecha na hora.
  const onClose = () => {
    if (fechando.current) return;
    fechando.current = true;
    if (!folha.current?.animate || menosMovimento()) { aoFechar(); return; }
    folha.current.parentElement.classList.add('saindo');
    const anima = folha.current.animate([{ transform: 'none' }, { transform: 'translateY(100%)' }], { duration: 220, easing: 'ease-in', fill: 'forwards' });
    anima.onfinish = aoFechar;
    anima.oncancel = aoFechar;
  };
  useVoltarFecha(onClose);
  const groups = product.option_groups || [];
  const falta = missingGroup(groups, selected);

  // Foco dentro da folha, Esc fecha, a página de trás não rola, e o foco volta ao card no fim.
  useEffect(() => {
    const antes = document.activeElement;
    const rolagem = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    folha.current?.focus();
    const tecla = (e) => {
      if (e.key === 'Escape') { onClose(); return; }
      if (e.key !== 'Tab' || !folha.current) return;
      const foco = [...folha.current.querySelectorAll('button:not(:disabled), input, textarea')];
      const [primeiro, ultimo] = [foco[0], foco[foco.length - 1]];
      if (e.shiftKey && (document.activeElement === primeiro || document.activeElement === folha.current)) { e.preventDefault(); ultimo.focus(); }
      else if (!e.shiftKey && document.activeElement === ultimo) { e.preventDefault(); primeiro.focus(); }
    };
    document.addEventListener('keydown', tecla);
    return () => {
      document.removeEventListener('keydown', tecla);
      document.body.style.overflow = rolagem;
      antes?.focus?.({ preventScroll: true });
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const add = () => {
    if (falta) return;
    onAdd(product, { selected, notes: notes.trim(), quantity, ...(combo ? { combo } : {}) });
    onClose();
  };

  return (
    <div className="loja-folha-fundo" data-testid="product-sheet">
      <button type="button" className="loja-folha-sair" aria-label="Fechar" tabIndex={-1} onClick={onClose} />
      <div ref={folha} className="loja-folha" role="dialog" aria-modal="true" aria-label={product.name} tabIndex={-1}>
        <button type="button" className="loja-folha-fechar" onClick={onClose} aria-label="Fechar" data-testid="sheet-close">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
            strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
        </button>
        <div className="loja-folha-corpo">
          <div className="loja-folha-info">
            <div className="loja-folha-foto loja-sem-foto">
              {product.image_url && !semFoto ? <img src={product.image_url} alt={product.name} onError={() => setSemFoto(true)} /> : <LogoEmaus tamanho={96} />}
            </div>
            <div className="loja-folha-texto">
              {product.original_price > product.price && <span className="loja-promo">PROMO</span>}
              <h2 className="loja-titulo">{product.name}</h2>
              <Preco product={product} />
              {product.description && <p>{product.description}</p>}
              {product.accompaniment && (
                <p className="loja-folha-acompanha" data-testid="sheet-accompaniment">Acompanha {product.accompaniment}</p>
              )}
              <p className="loja-ajuda">Imagem meramente ilustrativa</p>
            </div>
          </div>

          <div className="loja-folha-escolhas">
            {visibleGroups(groups, selected).map((group) => {
              const total = (selected[group.id] || []).length;
              return (
                <fieldset key={group.id} className="loja-grupo" data-testid={`group-${group.id}`}>
                  <legend>
                    <span>
                      <span className="loja-h2">{group.name}</span>
                      <span className="loja-ajuda">{regraDoGrupo(group)}{group.max > 1 && total > 0 ? ` · ${total} de ${group.max}` : ''}</span>
                    </span>
                    <span className={group.required ? 'loja-grupo-obrigatorio' : 'loja-grupo-opcional'}>
                      {group.required ? 'OBRIGATÓRIO' : 'OPCIONAL'}
                    </span>
                  </legend>
                  {group.options.map((option) => {
                    const n = contar(selected, group, option.id);
                    const preco = option.price > 0 && <span className="loja-ajuda">+ {money(option.price)}</span>;
                    if (group.max > 1) {
                      return (
                        <div key={option.id} className={`loja-opcao ${n ? 'marcada' : ''}`} data-testid={`opt-${option.id}`}>
                          <span className="loja-opcao-nome">{option.name}{preco}</span>
                          <Quantidade valor={n} rotulo={option.name} testId={`opt-${option.id}`} maisOff={total >= group.max}
                            onMenos={() => setSelected(s => mudarQuantidade(groups, s, group, option.id, -1))}
                            onMais={() => setSelected(s => mudarQuantidade(groups, s, group, option.id, 1))} />
                        </div>
                      );
                    }
                    return (
                      <label key={option.id} className={`loja-opcao ${n ? 'marcada' : ''}`}>
                        <input type={group.required ? 'radio' : 'checkbox'} name={group.id} checked={n > 0}
                          onChange={() => setSelected(s => toggleOption(groups, s, group, option.id))} data-testid={`opt-${option.id}`} />
                        <span className="loja-opcao-nome">{option.name}{preco}</span>
                      </label>
                    );
                  })}
                </fieldset>
              );
            })}
            {bebidas.length > 0 && <ComboBebida bebidas={bebidas} escolhida={combo} onEscolher={setComboId} />}
            <label className="loja-grupo loja-grupo-obs">
              <span className="loja-h2">Alguma observação?</span>
              <textarea className="loja-input" rows={3} maxLength={NOTES_MAX} placeholder="Ex.: sem cebola"
                value={notes} onChange={(e) => setNotes(e.target.value)} data-testid="sheet-notes" />
              <span className="loja-ajuda">{notes.length}/{NOTES_MAX}</span>
            </label>
          </div>
        </div>

        <div className="loja-folha-barra">
          {falta && <p className="loja-ajuda" id="folha-falta" role="status" data-testid="sheet-falta">Falta escolher: {falta.name}</p>}
          <div className="loja-folha-acoes">
            <span className="loja-qtd loja-qtd-grande">
              <button type="button" onClick={() => setQuantity(q => Math.max(1, q - 1))} disabled={quantity === 1}
                aria-label="Diminuir" data-testid="sheet-minus">−</button>
              <span data-testid="sheet-qty">{quantity}</span>
              <button type="button" onClick={() => setQuantity(q => Math.min(MAXIMO_POR_ITEM, q + 1))} disabled={quantity >= MAXIMO_POR_ITEM}
                aria-label="Aumentar" data-testid="sheet-plus">+</button>
            </span>
            <button type="button" className="loja-botao-principal" onClick={add} disabled={!!falta}
              aria-describedby={falta ? 'folha-falta' : undefined} data-testid="sheet-add">
              {inicial ? 'Salvar' : 'Adicionar'} • {money(precoComCombo(unitPrice(product, selected), combo) * quantity)}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
