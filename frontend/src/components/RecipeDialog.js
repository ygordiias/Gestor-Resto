import React, { useEffect, useState } from 'react';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from './ui/select';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from './ui/dialog';
import { productsAPI, recipesAPI, stockAPI } from '../lib/api';
import { cn, formatCurrency } from '../lib/utils';
import { compatibleUnits, naturalUnit, toStockQty, formatUnitCost, STOCK_UNITS } from '../lib/units';
import { toast } from 'sonner';
import { Plus, Trash2, Calculator, TrendingUp, AlertTriangle } from 'lucide-react';

const DEFAULT_UNIT = '__insumo__'; // ingrediente sem unidade: usa a unidade do insumo (receitas antigas)

function lineCost(item, stock) {
  if (!stock) return { cost: 0, problem: item.stock_item_id ? 'insumo inexistente' : null };
  const q = toStockQty(item.quantity, item.unit, stock.unit);
  if (q === null) return { cost: 0, problem: 'unidade incompatível' };
  if (!(stock.unit_cost > 0)) return { cost: 0, problem: 'insumo sem custo' };
  return { cost: q * stock.unit_cost, problem: null };
}

function RecipeSummary({ items, stockById, salePrice }) {
  const cost = items.reduce((sum, it) => sum + lineCost(it, stockById[it.stock_item_id]).cost, 0);
  const profit = salePrice - cost;
  const margin = salePrice > 0 ? (profit / salePrice) * 100 : 0;
  return (
    <div className="grid grid-cols-4 gap-2 p-3 rounded-lg bg-muted/40 border border-border" data-testid="recipe-summary">
      <div className="text-center">
        <p className="text-[10px] text-muted-foreground uppercase tracking-wider">Venda</p>
        <p className="text-sm font-bold">{formatCurrency(salePrice)}</p>
      </div>
      <div className="text-center">
        <p className="text-[10px] text-muted-foreground uppercase tracking-wider">CMV</p>
        <p className="text-sm font-bold text-foreground" data-testid="recipe-cost">{formatCurrency(cost)}</p>
      </div>
      <div className="text-center">
        <p className="text-[10px] text-muted-foreground uppercase tracking-wider">Lucro</p>
        <p className={cn('text-sm font-bold', profit >= 0 ? 'text-emerald-500' : 'text-destructive')} data-testid="recipe-profit">
          {formatCurrency(profit)}
        </p>
      </div>
      <div className="text-center">
        <p className="text-[10px] text-muted-foreground uppercase tracking-wider">Margem</p>
        <p className={cn('text-sm font-bold',
          margin >= 50 ? 'text-emerald-500' : margin >= 20 ? 'text-amber-400' : 'text-destructive'
        )} data-testid="recipe-margin">
          {cost > 0 ? `${margin.toFixed(1)}%` : '—'}
        </p>
      </div>
    </div>
  );
}

/**
 * Receita técnica (CMV) de um produto: insumos do estoque, quantidade e unidade.
 * Usada na aba Cardápio e na tela de CMV.
 */
export default function RecipeDialog({ open, onOpenChange, product, onSaved }) {
  const [recipeId, setRecipeId] = useState(null);
  const [items, setItems] = useState([]);
  const [stockById, setStockById] = useState({});
  const [options, setOptions] = useState([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open || !product) return;
    let active = true;
    setLoading(true);
    setRecipeId(null);
    setItems([]);
    (async () => {
      try {
        const [stockRes, prodRes] = await Promise.all([stockAPI.getAll(), productsAPI.getAll()]);
        const prodName = Object.fromEntries((prodRes.data || []).map(p => [p.id, p.name]));
        const byId = {};
        for (const s of stockRes.data) {
          byId[s.id] = {
            id: s.id, name: s.name || prodName[s.product_id] || 'Sem nome', unit: s.unit, unit_cost: Number(s.unit_cost || 0),
          };
        }
        let loaded = [{ stock_item_id: '', quantity: '', unit: '' }];
        let rid = null;
        try {
          const recipeRes = await recipesAPI.getByProduct(product.id);
          rid = recipeRes.data.id;
          loaded = (recipeRes.data.ingredients || []).map(i => ({
            stock_item_id: i.stock_item_id, quantity: String(i.quantity ?? ''), unit: i.unit || '',
          }));
          // Insumo excluído ou inexistente ainda usado na receita: mostra com o nome que o servidor conhece.
          for (const d of recipeRes.data.ingredients_detail || []) {
            if (!byId[d.stock_item_id]) {
              byId[d.stock_item_id] = {
                id: d.stock_item_id,
                name: `${d.ingredient_name || 'Insumo'} (${d.problem === 'insumo inexistente' ? 'inexistente' : 'excluído'})`,
                unit: d.unit, unit_cost: d.problem === 'insumo inexistente' ? 0 : Number(d.unit_cost || 0),
                missing: d.problem === 'insumo inexistente',
              };
            }
          }
        } catch (e) {
          if (e.response?.status !== 404) throw e;
          // Sem receita: pode vir pré-preenchida com o insumo (ex.: acréscimo ligado a insumo em kg).
          if (product.prefill?.stock_item_id && byId[product.prefill.stock_item_id]) {
            loaded = [{ stock_item_id: product.prefill.stock_item_id, quantity: '', unit: product.prefill.unit || '' }];
          }
        }
        if (!active) return;
        setStockById(byId);
        setOptions(Object.values(byId).sort((a, b) => a.name.localeCompare(b.name)));
        setRecipeId(rid);
        setItems(loaded);
      } catch (e) {
        toast.error('Erro ao carregar receita');
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => { active = false; };
  }, [open, product]);

  const update = (idx, patch) => setItems(list => list.map((it, i) => (i === idx ? { ...it, ...patch } : it)));
  const add = () => setItems(list => [...list, { stock_item_id: '', quantity: '', unit: '' }]);
  const remove = (idx) => setItems(list => list.filter((_, i) => i !== idx));

  const selectStock = (idx, sid) => {
    const stock = stockById[sid];
    // Ingrediente novo já nasce com a unidade do insumo, explícita.
    update(idx, { stock_item_id: sid, unit: stock ? naturalUnit(stock.unit) || '' : '' });
  };

  const save = async () => {
    if (!product) return;
    const clean = items
      .filter(i => i.stock_item_id && parseFloat(i.quantity) > 0)
      .map(i => ({ stock_item_id: i.stock_item_id, quantity: parseFloat(i.quantity), ...(i.unit ? { unit: i.unit } : {}) }));
    setSaving(true);
    try {
      if (recipeId) {
        await recipesAPI.update(recipeId, { ingredients: clean });
      } else {
        const created = await recipesAPI.create({ product_id: product.id, ingredients: clean });
        setRecipeId(created.data.id);
      }
      toast.success('Receita salva!');
      onOpenChange(false);
      if (onSaved) onSaved();
    } catch (err) {
      const d = err.response?.data?.detail;
      toast.error(typeof d === 'string' ? d : 'Erro ao salvar receita');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto" data-testid="recipe-dialog">
        <DialogHeader>
          <DialogTitle className="font-heading flex items-center gap-2">
            <Calculator className="h-5 w-5 text-emerald-500" />
            Receita Técnica · {product?.name}
          </DialogTitle>
        </DialogHeader>

        {loading ? (
          <div className="py-12 text-center text-muted-foreground">Carregando...</div>
        ) : (
          <div className="space-y-4">
            {product && (
              <RecipeSummary items={items} stockById={stockById} salePrice={Number(product.price ?? product.sale_price ?? 0)} />
            )}

            <div className="space-y-2">
              <Label className="flex items-center justify-between">
                <span>Ingredientes (itens do estoque)</span>
                {options.length === 0 && (
                  <span className="text-xs text-amber-500">Nenhum item de estoque cadastrado</span>
                )}
              </Label>

              {items.length === 0 ? (
                <p className="text-sm text-muted-foreground py-4 text-center">
                  Clique em &quot;Adicionar Ingrediente&quot; para iniciar.
                </p>
              ) : (
                items.map((item, idx) => {
                  const stock = stockById[item.stock_item_id];
                  const { cost, problem } = lineCost(item, stock);
                  const units = stock ? compatibleUnits(stock.unit) : [];
                  return (
                    <div key={idx} className="rounded-md border border-border/60 p-2 space-y-1" data-testid={`recipe-item-${idx}`}>
                      <div className="flex flex-wrap sm:flex-nowrap gap-2 items-center">
                        <Select value={item.stock_item_id} onValueChange={v => selectStock(idx, v)}>
                          <SelectTrigger className="w-full sm:flex-1 min-w-0" data-testid={`recipe-stock-select-${idx}`}>
                            <SelectValue placeholder="Selecione o item do estoque" />
                          </SelectTrigger>
                          <SelectContent>
                            {options.map(s => (
                              <SelectItem key={s.id} value={s.id} disabled={s.missing}>
                                {s.name} · {formatUnitCost(s.unit_cost)}/{STOCK_UNITS[s.unit]?.short || s.unit}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                        <Input
                          type="number"
                          step="any"
                          min="0"
                          inputMode="decimal"
                          placeholder="Qtd"
                          value={item.quantity}
                          onChange={e => update(idx, { quantity: e.target.value })}
                          className="w-24"
                          data-testid={`recipe-qty-${idx}`}
                        />
                        <Select
                          value={item.unit || DEFAULT_UNIT}
                          onValueChange={v => update(idx, { unit: v === DEFAULT_UNIT ? '' : v })}
                          disabled={!stock}
                        >
                          <SelectTrigger className="w-28" data-testid={`recipe-unit-${idx}`}>
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value={DEFAULT_UNIT}>
                              {stock ? `${STOCK_UNITS[stock.unit]?.short || stock.unit} (insumo)` : 'unidade'}
                            </SelectItem>
                            {units.map(u => <SelectItem key={u} value={u}>{u}</SelectItem>)}
                          </SelectContent>
                        </Select>
                        <div className="w-20 text-right text-xs text-muted-foreground">
                          {stock && !problem ? `= ${formatCurrency(cost)}` : ''}
                        </div>
                        <Button type="button" size="icon" variant="ghost" onClick={() => remove(idx)} data-testid={`recipe-remove-${idx}`}>
                          <Trash2 className="h-4 w-4 text-destructive" />
                        </Button>
                      </div>
                      {problem && (
                        <p className="text-[11px] text-amber-500 flex items-center gap-1">
                          <AlertTriangle className="h-3 w-3" /> {problem}
                        </p>
                      )}
                    </div>
                  );
                })
              )}

              <Button
                type="button"
                variant="outline"
                onClick={add}
                className="w-full"
                disabled={options.length === 0}
                data-testid="recipe-add-item-btn"
              >
                <Plus className="h-4 w-4 mr-2" /> Adicionar Ingrediente
              </Button>
            </div>

            <p className="text-xs text-muted-foreground">
              <TrendingUp className="h-3 w-3 inline mr-1" />
              Escolha a unidade da quantidade (g, kg, ml, L, un): o sistema converte para a unidade do insumo
              no custo e na baixa do estoque. &quot;(insumo)&quot; usa a unidade cadastrada no estoque.
            </p>
          </div>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} data-testid="recipe-cancel-btn">
            Cancelar
          </Button>
          <Button onClick={save} disabled={saving || loading} data-testid="recipe-save-btn">
            {saving ? 'Salvando...' : (recipeId ? 'Atualizar Receita' : 'Criar Receita')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
