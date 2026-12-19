import React, { useState } from 'react';
import { Minus, Plus, X } from 'lucide-react';
import { visibleGroups, toggleOption, missingGroup, unitPrice, money } from '../escolhas';

const NOTES_MAX = 140;

// Folha do produto: escolhas ("Como você quer?", refrigerante, adicionais), observação e quantidade.
// inicial (opcional): editar uma linha da sacola, com escolhas, observação e quantidade já marcadas.
export default function ProdutoSheet({ product, onClose, onAdd, inicial }) {
  const [selected, setSelected] = useState(inicial?.selected || {});
  const [notes, setNotes] = useState(inicial?.notes || '');
  const [quantity, setQuantity] = useState(inicial?.quantity || 1);
  const [warning, setWarning] = useState('');
  const groups = product.option_groups || [];
  const price = unitPrice(product, selected);

  const pick = (group, optionId) => {
    setWarning('');
    setSelected((prev) => toggleOption(groups, prev, group, optionId));
  };

  const add = () => {
    const missing = missingGroup(groups, selected);
    if (missing) {
      setWarning(`Escolha uma opção em “${missing.name}”.`);
      return;
    }
    onAdd(product, { selected, notes: notes.trim(), quantity });
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center" role="dialog" aria-modal="true"
      aria-label={product.name} data-testid="product-sheet">
      <button className="absolute inset-0 bg-black/60" aria-label="Fechar" onClick={onClose} />
      <div className="relative w-full max-w-lg max-h-[90vh] overflow-y-auto rounded-t-2xl pb-28"
        style={{ background: 'var(--emaus-bg-card)', borderTop: '1px solid var(--emaus-border)' }}>
        <div className="flex items-start gap-3 p-4">
          <div className="flex-1 min-w-0">
            <h2 className="emaus-title text-xl font-bold">{product.name}</h2>
            {product.description && (
              <p className="text-sm mt-1" style={{ color: 'var(--emaus-text-muted)' }}>{product.description}</p>
            )}
            {product.accompaniment && (
              <p className="text-sm font-semibold mt-1" style={{ color: 'var(--emaus-gold-light)' }}
                data-testid="sheet-accompaniment">
                Acompanha {product.accompaniment}
              </p>
            )}
            <p className="font-bold mt-1" style={{ color: 'var(--emaus-gold)' }}>{money(product.price)}</p>
          </div>
          <button onClick={onClose} aria-label="Fechar" data-testid="sheet-close">
            <X size={22} style={{ color: 'var(--emaus-text-muted)' }} />
          </button>
        </div>

        {visibleGroups(groups, selected).map((group) => {
          const picked = selected[group.id] || [];
          const multi = group.max > 1;
          return (
            <fieldset key={group.id} className="px-4 py-3" style={{ borderTop: '1px solid var(--emaus-border)' }}
              data-testid={`group-${group.id}`}>
              <legend className="w-full flex items-baseline justify-between gap-2 mb-2">
                <span className="font-semibold" style={{ color: 'var(--emaus-cream)' }}>{group.name}</span>
                <span className="text-[11px] font-bold px-2 py-0.5 rounded-md shrink-0"
                  style={group.required
                    ? { background: 'var(--emaus-gold)', color: '#1a1510' }
                    : { border: '1px solid var(--emaus-border)', color: 'var(--emaus-text-muted)' }}>
                  {group.required ? 'OBRIGATÓRIO' : multi ? `ATÉ ${group.max}` : 'OPCIONAL'}
                </span>
              </legend>
              <div className="space-y-2">
                {group.options.map((option) => {
                  const checked = picked.includes(option.id);
                  return (
                    <label key={option.id}
                      className="flex items-center gap-3 rounded-xl px-3 py-3 cursor-pointer"
                      style={{ background: 'var(--emaus-bg-elevated)',
                        border: `1px solid ${checked ? 'var(--emaus-gold)' : 'var(--emaus-border)'}` }}>
                      <input type={multi ? 'checkbox' : 'radio'} name={group.id} checked={checked}
                        onChange={() => pick(group, option.id)} className="accent-[#c9a84c] w-4 h-4"
                        data-testid={`opt-${option.id}`} />
                      <span className="flex-1 text-sm">{option.name}</span>
                      <span className="text-sm" style={{ color: 'var(--emaus-text-muted)' }}>
                        {option.price > 0 ? `+ ${money(option.price)}` : 'sem acréscimo'}
                      </span>
                    </label>
                  );
                })}
              </div>
            </fieldset>
          );
        })}

        <div className="px-4 py-3" style={{ borderTop: '1px solid var(--emaus-border)' }}>
          <label htmlFor="sheet-notes" className="font-semibold text-sm" style={{ color: 'var(--emaus-cream)' }}>
            Observação para a cozinha <span style={{ color: 'var(--emaus-text-muted)' }}>(opcional)</span>
          </label>
          <textarea id="sheet-notes" className="emaus-input mt-2" rows={2} maxLength={NOTES_MAX}
            placeholder="Ex.: sem cebola" value={notes} onChange={(e) => setNotes(e.target.value)}
            data-testid="sheet-notes" />
          <p className="text-[11px] text-right" style={{ color: 'var(--emaus-text-muted)' }}>
            {notes.length}/{NOTES_MAX}
          </p>
        </div>

        <div className="fixed bottom-0 left-1/2 -translate-x-1/2 w-full max-w-lg p-4 space-y-2"
          style={{ background: 'var(--emaus-bg-card)', borderTop: '1px solid var(--emaus-border)' }}>
          {warning && (
            <p className="text-sm font-semibold" style={{ color: 'var(--emaus-red)' }} role="alert"
              data-testid="sheet-warning">{warning}</p>
          )}
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2">
              <button className="w-10 h-10 rounded-lg flex items-center justify-center"
                style={{ background: 'var(--emaus-bg-elevated)', color: 'var(--emaus-gold)' }}
                onClick={() => setQuantity((q) => Math.max(1, q - 1))} aria-label="Diminuir"
                data-testid="sheet-minus">
                <Minus size={16} />
              </button>
              <span className="w-6 text-center font-bold" data-testid="sheet-qty">{quantity}</span>
              <button className="w-10 h-10 rounded-lg flex items-center justify-center"
                style={{ background: 'var(--emaus-bg-elevated)', color: 'var(--emaus-gold)' }}
                onClick={() => setQuantity((q) => Math.min(20, q + 1))} aria-label="Aumentar"
                data-testid="sheet-plus">
                <Plus size={16} />
              </button>
            </div>
            <button className="emaus-btn emaus-btn-primary flex-1 text-base" onClick={add} data-testid="sheet-add">
              {inicial ? 'Salvar' : 'Adicionar'} · {money(price * quantity)}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
