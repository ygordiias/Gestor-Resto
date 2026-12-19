import React, { useEffect, useState } from 'react';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from './ui/dialog';
import { productsAPI } from '../lib/api';
import { toast } from 'sonner';
import { Plus, Trash2 } from 'lucide-react';
import {
  comboTemplate, drinkTemplate, dropTriggers, emptyGroup, emptyOption, fromSaved, MAX_PICKS, nextDrinkPrice, toPayload,
  triggerChoices,
} from '../lib/productOptionsEditor';

const selectClass = 'h-9 w-full min-w-0 rounded-md border border-input bg-background px-2 text-sm';

// Adicionais e escolhas do produto: grupos ("Como você quer?", "Quer bebida?", "Adicionais")
// com acréscimo em R$ e o produto que baixa no estoque.
export default function ProductOptionsDialog({ open, onOpenChange, product, products = [], onSaved }) {
  const [groups, setGroups] = useState([]);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open && product) {
      setGroups(fromSaved(product.option_groups));
      setError('');
    }
  }, [open, product]);

  if (!product) return null;
  const others = products.filter((p) => p.id !== product.id);
  const drinks = others.filter((p) => p.type === 'drink');
  const withChoices = others.filter((p) => (p.option_groups || []).length > 0);

  const setGroup = (gi, patch) => setGroups((gs) => gs.map((g, i) => (i === gi ? { ...g, ...patch } : g)));
  const setOption = (gi, oi, patch) => setGroups((gs) => gs.map((g, i) => (i !== gi ? g : {
    ...g, options: g.options.map((o, j) => (j === oi ? { ...o, ...patch } : o)),
  })));
  const removeGroup = (gi) => setGroups((gs) => dropTriggers(gs.filter((_, i) => i !== gi)));
  const removeOption = (gi, oi) => setGroups((gs) => dropTriggers(gs.map((g, i) => (i !== gi ? g : {
    ...g, options: g.options.filter((_, j) => j !== oi),
  }))));
  const addOption = (gi, extra) => setGroups((gs) => gs.map((g, i) => (i !== gi ? g : {
    ...g, options: [...g.options, emptyOption(extra)],
  })));
  const addDrink = (gi, productId) => {
    const drink = drinks.find((p) => p.id === productId);
    if (drink) addOption(gi, { name: drink.name, price: nextDrinkPrice(groups[gi]), product_id: drink.id });
  };
  const copyFrom = (productId) => {
    const source = withChoices.find((p) => p.id === productId);
    if (source) setGroups(fromSaved(source.option_groups));
  };

  const save = async () => {
    setSaving(true);
    setError('');
    try {
      await productsAPI.update(product.id, { option_groups: toPayload(groups) });
      toast.success(`Escolhas de ${product.name} salvas`);
      onSaved?.();
      onOpenChange(false);
    } catch (e) {
      const detail = e.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Não foi possível salvar as escolhas');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="font-heading">Escolhas · {product.name}</DialogTitle>
        </DialogHeader>
        <p className="text-sm text-muted-foreground">
          O acréscimo soma ao preço do produto. “Baixa no estoque” desconta aquele produto (receita ou estoque
          próprio) quando o item sai. Opção ligada a produto sem saldo não aparece no site. A batata que já vem
          no lanche do site é marcada em Editar › “Acompanha no site”.
        </p>

        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => setGroups((gs) => [...gs, ...drinkTemplate(drinks)])}
            data-testid="options-template-drink" title="Site: o lanche já vem com batata; bebida opcional a R$ 6,00">
            Modelo “Lanche com batata”
          </Button>
          <Button type="button" variant="outline" size="sm" onClick={() => setGroups((gs) => [...gs, ...comboTemplate()])}
            data-testid="options-template" title="Como na 99 e no iFood: só o lanche / + batata / + batata + refri">
            Modelo “Como você quer?”
          </Button>
          {withChoices.length > 0 && (
            <select className={`${selectClass} sm:w-auto`} value="" onChange={(e) => copyFrom(e.target.value)}
              aria-label="Copiar escolhas de outro produto" data-testid="options-copy">
              <option value="">Copiar de outro produto…</option>
              {withChoices.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          )}
        </div>

        <div className="space-y-4">
          {groups.length === 0 && (
            <p className="text-sm text-muted-foreground" data-testid="options-empty">
              Sem escolhas: no site, o produto vai direto para a sacola.
            </p>
          )}
          {groups.map((g, gi) => {
            const triggers = triggerChoices(groups, gi);
            return (
              <div key={g.id} className="rounded-lg border p-3 space-y-3" data-testid={`options-group-${gi}`}>
                <div className="flex items-end gap-2">
                  <div className="flex-1 min-w-0">
                    <Label htmlFor={`group-name-${gi}`}>Nome do grupo</Label>
                    <Input id={`group-name-${gi}`} value={g.name} maxLength={60} placeholder="Ex.: Adicionais"
                      onChange={(e) => setGroup(gi, { name: e.target.value })} />
                  </div>
                  <Button type="button" variant="outline" size="sm" className="text-destructive"
                    onClick={() => removeGroup(gi)} aria-label={`Apagar o grupo ${g.name}`}>
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
                <div className="grid grid-cols-2 gap-2 items-end">
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={g.required} onChange={(e) => setGroup(gi, { required: e.target.checked })} />
                    Obrigatório
                  </label>
                  <div>
                    <Label htmlFor={`group-max-${gi}`}>Escolhe até</Label>
                    <Input id={`group-max-${gi}`} type="number" min={1} max={MAX_PICKS} value={g.max}
                      onChange={(e) => setGroup(gi, { max: e.target.value })} />
                  </div>
                  {g.required && Number(g.max) > 1 && (
                    <div>
                      <Label htmlFor={`group-min-${gi}`}>Escolhe no mínimo</Label>
                      <Input id={`group-min-${gi}`} type="number" min={1} max={Number(g.max)} value={g.min || 1}
                        onChange={(e) => setGroup(gi, { min: e.target.value })} />
                    </div>
                  )}
                  {Number(g.max) > 1 && (
                    <p className="col-span-2 text-xs text-muted-foreground">
                      No site, o cliente usa + e − e pode repetir a mesma opção (ex.: 2x Bacon).
                    </p>
                  )}
                </div>
                {triggers.length > 0 && (
                  <div>
                    <Label htmlFor={`group-show-${gi}`}>Aparece</Label>
                    <select id={`group-show-${gi}`} className={selectClass} value={g.show_if || ''}
                      onChange={(e) => setGroup(gi, { show_if: e.target.value || null })}>
                      <option value="">Sempre</option>
                      {triggers.map((t) => <option key={t.id} value={t.id}>Só com {t.label}</option>)}
                    </select>
                  </div>
                )}

                <div className="space-y-2">
                  {g.options.map((o, oi) => (
                    <div key={o.id} className="rounded-md bg-muted/40 p-2 space-y-2" data-testid={`options-option-${gi}-${oi}`}>
                      <div className="grid grid-cols-[1fr_6.5rem_auto] gap-2 items-end">
                        <div className="min-w-0">
                          <Label htmlFor={`opt-name-${gi}-${oi}`} className="text-xs">Opção</Label>
                          <Input id={`opt-name-${gi}-${oi}`} value={o.name} maxLength={60}
                            onChange={(e) => setOption(gi, oi, { name: e.target.value })} />
                        </div>
                        <div>
                          <Label htmlFor={`opt-price-${gi}-${oi}`} className="text-xs">Acréscimo R$</Label>
                          <Input id={`opt-price-${gi}-${oi}`} inputMode="decimal" value={o.price} placeholder="0,00"
                            onChange={(e) => setOption(gi, oi, { price: e.target.value })} />
                        </div>
                        <Button type="button" variant="ghost" size="sm" className="text-destructive"
                          onClick={() => removeOption(gi, oi)} aria-label={`Apagar a opção ${o.name}`}>
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                      <select className={selectClass} value={o.product_id}
                        onChange={(e) => setOption(gi, oi, { product_id: e.target.value })}
                        aria-label={`Baixa no estoque de ${o.name || 'opção'}`}>
                        <option value="">Não baixa no estoque</option>
                        {others.map((p) => <option key={p.id} value={p.id}>Baixa: {p.name}</option>)}
                      </select>
                    </div>
                  ))}
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button type="button" variant="outline" size="sm" onClick={() => addOption(gi)}>
                    <Plus className="h-4 w-4 mr-1" /> Opção
                  </Button>
                  {drinks.length > 0 && (
                    <select className={`${selectClass} sm:w-auto`} value="" onChange={(e) => addDrink(gi, e.target.value)}
                      aria-label="Adicionar bebida do cadastro" data-testid={`options-add-drink-${gi}`}>
                      <option value="">+ Bebida do cadastro…</option>
                      {drinks.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </select>
                  )}
                </div>
              </div>
            );
          })}
          <Button type="button" variant="outline" onClick={() => setGroups((gs) => [...gs, emptyGroup()])}
            data-testid="options-add-group">
            <Plus className="h-4 w-4 mr-1" /> Grupo de escolhas
          </Button>
        </div>

        {error && <p className="text-sm font-semibold text-destructive" role="alert" data-testid="options-error">{error}</p>}

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button onClick={save} disabled={saving} data-testid="options-save">
            {saving ? 'Salvando…' : 'Salvar escolhas'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
