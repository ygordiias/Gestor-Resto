import React, { useState, useEffect, useMemo, useCallback } from 'react';
import Layout from '../components/Layout';
import RecipeDialog from '../components/RecipeDialog';
import { Card, CardContent } from '../components/ui/card';
import { Input } from '../components/ui/input';
import { Button } from '../components/ui/button';
import { Badge } from '../components/ui/badge';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { cmvAPI, productsAPI, recipesAPI } from '../lib/api';
import { CHANNELS, COST_SOURCE_LABEL } from '../lib/cmv';
import { formatCurrency, cn } from '../lib/utils';
import { toast } from 'sonner';
import {
  Calculator, Award, Search, Loader2, CircleDollarSign, Percent, Package,
  Pencil, Check, X, AlertTriangle, ChevronDown, ChevronRight,
} from 'lucide-react';

const ORDERINGS = [
  { value: 'margin_desc', label: 'Maior margem' },
  { value: 'margin_asc', label: 'Menor margem' },
  { value: 'name_asc', label: 'Nome (A-Z)' },
];

const SOURCE_STYLE = {
  receita: 'border-emerald-500/40 text-emerald-500',
  estoque: 'border-sky-500/40 text-sky-400',
  manual: 'border-amber-400/40 text-amber-400',
};

function marginColor(margin) {
  if (margin == null) return 'text-muted-foreground';
  if (margin > 60) return 'text-emerald-500';
  if (margin >= 40) return 'text-amber-400';
  return 'text-destructive';
}

// Canal com preço próprio (site) ou custo extra (batata inclusa no site): mostra os dois.
function ChannelExtras({ channel, row }) {
  if (!channel) return null;
  const ownPrice = channel.price != null && channel.price !== row.sale_price;
  const extra = row.site_side && channel.extra_cost !== 0;
  if (!ownPrice && !extra) return null;
  return (
    <div className="text-[10px] text-muted-foreground leading-tight">
      {ownPrice && <div>preço {formatCurrency(channel.price)}</div>}
      {extra && (
        <div>
          + {row.site_side.name}{' '}
          {channel.extra_cost == null ? '(sem custo)' : formatCurrency(channel.extra_cost)}
        </div>
      )}
    </div>
  );
}

function MarginCell({ channel, row }) {
  if (!channel || channel.margin == null) {
    return (
      <div className="leading-tight">
        <span className="text-muted-foreground">—</span>
        {row && <ChannelExtras channel={channel} row={row} />}
      </div>
    );
  }
  return (
    <div className="leading-tight">
      <span className={cn('font-semibold', marginColor(channel.margin))}>{channel.margin.toFixed(1)}%</span>
      <div className="text-[11px] text-muted-foreground">{formatCurrency(channel.profit)}</div>
      {row && <ChannelExtras channel={channel} row={row} />}
    </div>
  );
}

function CostBadges({ row }) {
  return (
    <div className="flex flex-wrap gap-1 mt-0.5">
      {!row.has_cost && (
        <Badge variant="outline" className="text-[10px] border-destructive/40 text-destructive" data-testid={`no-cost-${row.product_id}`}>
          sem custo
        </Badge>
      )}
      {row.incomplete_ingredients?.length > 0 && (
        <Badge
          variant="outline"
          className="text-[10px] border-amber-500/40 text-amber-500 whitespace-normal text-left"
          title={row.incomplete_ingredients.map(i => `${i.name}: ${i.problem}`).join('\n')}
          data-testid={`incomplete-${row.product_id}`}
        >
          receita incompleta: {row.incomplete_ingredients.map(i => i.name).join(', ')}
        </Badge>
      )}
    </div>
  );
}

function CostCell({ row, editing, value, onChange, onSave, onCancel, saving }) {
  if (editing) {
    return (
      <div className="flex items-center gap-1 justify-end">
        <Input
          type="number"
          step="0.01"
          min="0"
          inputMode="decimal"
          autoFocus
          value={value}
          onChange={e => onChange(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter') onSave(); if (e.key === 'Escape') onCancel(); }}
          className="h-8 w-24 text-right"
          data-testid={`manual-cost-input-${row.product_id}`}
        />
        <Button size="icon" variant="ghost" className="h-8 w-8" onClick={onSave} disabled={saving} title="Salvar custo manual">
          <Check className="h-4 w-4 text-emerald-500" />
        </Button>
        <Button size="icon" variant="ghost" className="h-8 w-8" onClick={onCancel} title="Cancelar">
          <X className="h-4 w-4" />
        </Button>
      </div>
    );
  }
  if (!row.has_cost) return <span className="text-muted-foreground">—</span>;
  return (
    <div className="leading-tight">
      <span className="font-medium">{formatCurrency(row.cost)}</span>
      <div>
        <Badge variant="outline" className={cn('text-[10px] px-1.5 py-0', SOURCE_STYLE[row.cost_source])}>
          {COST_SOURCE_LABEL[row.cost_source]}
        </Badge>
      </div>
    </div>
  );
}

function StatCard({ icon: Icon, tone, label, children, testid }) {
  return (
    <Card data-testid={testid}>
      <CardContent className="p-4">
        <div className="flex items-center gap-3">
          <div className={cn('rounded-lg p-2.5', tone)}>
            <Icon className="h-5 w-5" />
          </div>
          <div className="min-w-0 flex-1">
            <p className="text-xs text-muted-foreground uppercase tracking-wider">{label}</p>
            {children}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

export default function CMVReportPage() {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('all');
  const [only, setOnly] = useState('all'); // all | no_cost | incomplete
  const [ordering, setOrdering] = useState('margin_desc');
  const [editing, setEditing] = useState(null); // product_id
  const [editValue, setEditValue] = useState('');
  const [saving, setSaving] = useState(false);
  const [recipeProduct, setRecipeProduct] = useState(null);
  const [suspects, setSuspects] = useState([]);
  const [showSuspects, setShowSuspects] = useState(false);

  const load = useCallback(() => {
    return cmvAPI.getReport()
      .then(res => setRows(res.data || []))
      .catch(() => toast.error('Erro ao carregar relatório de CMV'));
  }, []);

  useEffect(() => {
    load().finally(() => setLoading(false));
    recipesAPI.unitCheck().then(res => setSuspects(res.data || [])).catch(() => {});
  }, [load]);

  const categories = useMemo(() => {
    const m = new Map();
    for (const r of rows) {
      const key = r.category_id || '__none__';
      if (!m.has(key)) m.set(key, { id: key, name: r.category_name, icon: r.category_icon });
    }
    return [...m.values()].sort((a, b) => a.name.localeCompare(b.name));
  }, [rows]);

  // Cards: só produtos com custo e preço > 0. Sem custo não vira "margem 100%".
  const stats = useMemo(() => {
    const priced = rows.filter(r => r.sale_price > 0);
    const withCost = priced.filter(r => r.has_cost);
    if (withCost.length === 0) return { withCost: 0, total: priced.length, avgCmvPct: null, avgCost: null, avgMargin: null, top: null };
    const n = withCost.length;
    return {
      withCost: n,
      total: priced.length,
      avgCost: withCost.reduce((s, r) => s + r.cost, 0) / n,
      avgCmvPct: withCost.reduce((s, r) => s + (r.cost / r.sale_price) * 100, 0) / n,
      avgMargin: withCost.reduce((s, r) => s + r.channels.salao.margin, 0) / n,
      top: [...withCost].sort((a, b) => b.channels.salao.profit - a.channels.salao.profit)[0],
    };
  }, [rows]);

  const feePcts = rows[0]?.channels || null;

  const groups = useMemo(() => {
    const term = search.trim().toLowerCase();
    let arr = rows.filter(r => {
      if (term && !r.product_name.toLowerCase().includes(term)) return false;
      if (category !== 'all' && (r.category_id || '__none__') !== category) return false;
      if (only === 'no_cost' && r.has_cost) return false;
      if (only === 'incomplete' && !(r.incomplete_ingredients?.length > 0)) return false;
      return true;
    });
    const byMargin = (a, b, dir) => {
      const ma = a.channels.salao.margin;
      const mb = b.channels.salao.margin;
      if (ma == null && mb == null) return a.product_name.localeCompare(b.product_name);
      if (ma == null) return 1; // sem custo sempre no fim
      if (mb == null) return -1;
      return dir * (mb - ma);
    };
    arr = [...arr].sort((a, b) => {
      if (ordering === 'name_asc') return a.product_name.localeCompare(b.product_name);
      return byMargin(a, b, ordering === 'margin_desc' ? 1 : -1);
    });
    const m = new Map();
    for (const r of arr) {
      const key = r.category_id || '__none__';
      if (!m.has(key)) m.set(key, { id: key, name: r.category_name, icon: r.category_icon, rows: [] });
      m.get(key).rows.push(r);
    }
    return [...m.values()].sort((a, b) => a.name.localeCompare(b.name));
  }, [rows, search, category, only, ordering]);

  const shownCount = groups.reduce((s, g) => s + g.rows.length, 0);

  const startEdit = (row) => {
    setEditing(row.product_id);
    setEditValue(row.manual_cost ? String(row.manual_cost) : '');
  };

  const saveManualCost = async (row) => {
    const value = parseFloat(String(editValue).replace(',', '.'));
    if (Number.isNaN(value) || value < 0) {
      toast.error('Informe um custo válido');
      return;
    }
    setSaving(true);
    try {
      await productsAPI.update(row.product_id, { cost: value });
      if (row.cost_source === 'receita' || row.cost_source === 'estoque') {
        toast.info(`Custo manual salvo, mas ${row.product_name} usa o custo da ${row.cost_source}`);
      } else {
        toast.success('Custo manual salvo');
      }
      setEditing(null);
      await load();
    } catch (e) {
      const d = e.response?.data?.detail;
      toast.error(typeof d === 'string' ? d : 'Erro ao salvar custo');
    } finally {
      setSaving(false);
    }
  };

  const openRecipe = (row) => setRecipeProduct({ id: row.product_id, name: row.product_name, price: row.sale_price });

  const actions = (row) => (
    <div className="flex gap-1 justify-end">
      <Button
        size="sm"
        variant="outline"
        className="h-8 px-2"
        onClick={() => startEdit(row)}
        title="Editar custo manual"
        data-testid={`edit-cost-${row.product_id}`}
      >
        <Pencil className="h-3.5 w-3.5" />
        <span className="ml-1 hidden xl:inline">Custo</span>
      </Button>
      <Button
        size="sm"
        variant="outline"
        className="h-8 px-2 border-emerald-500/40 text-emerald-500 hover:bg-emerald-500/10"
        onClick={() => openRecipe(row)}
        title="Abrir receita técnica"
        data-testid={`open-recipe-${row.product_id}`}
      >
        <Calculator className="h-3.5 w-3.5" />
        <span className="ml-1 hidden xl:inline">Receita</span>
      </Button>
    </div>
  );

  if (loading) {
    return (
      <Layout title="Relatório CMV">
        <div className="flex items-center justify-center h-64">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
        </div>
      </Layout>
    );
  }

  return (
    <Layout title="Relatório CMV">
      <div className="space-y-6" data-testid="cmv-report-page">
        {/* Cards: só produtos com custo */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
          <StatCard icon={Package} tone="bg-primary/15 text-primary" label="Com custo" testid="stat-with-cost">
            <p className="text-xl font-bold font-heading">
              {stats.withCost}
              <span className="text-xs text-muted-foreground font-normal ml-1">de {stats.total}</span>
            </p>
          </StatCard>
          <StatCard icon={CircleDollarSign} tone="bg-amber-400/15 text-amber-400" label="CMV médio" testid="stat-avg-cost">
            {stats.avgCmvPct == null ? <p className="text-xl font-bold font-heading text-muted-foreground">—</p> : (
              <>
                <p className="text-xl font-bold font-heading">{stats.avgCmvPct.toFixed(1)}%</p>
                <p className="text-[11px] text-muted-foreground">{formatCurrency(stats.avgCost)} por item</p>
              </>
            )}
          </StatCard>
          <StatCard icon={Percent} tone="bg-emerald-500/15 text-emerald-500" label="Margem média (salão)" testid="stat-avg-margin">
            <p className={cn('text-xl font-bold font-heading', marginColor(stats.avgMargin))}>
              {stats.avgMargin == null ? '—' : `${stats.avgMargin.toFixed(1)}%`}
            </p>
            <p className="text-[11px] text-muted-foreground">{stats.withCost} de {stats.total} com custo</p>
          </StatCard>
          <StatCard icon={Award} tone="bg-emerald-500/15 text-emerald-500" label="Mais lucrativo" testid="stat-top-product">
            {stats.top ? (
              <>
                <p className="text-sm font-bold font-heading truncate" title={stats.top.product_name}>{stats.top.product_name}</p>
                <p className="text-xs text-emerald-500 font-semibold">
                  {formatCurrency(stats.top.channels.salao.profit)}
                  <span className="opacity-70"> · {stats.top.channels.salao.margin.toFixed(1)}%</span>
                </p>
              </>
            ) : (
              <p className="text-sm text-muted-foreground italic">Cadastre custos</p>
            )}
          </StatCard>
        </div>

        {feePcts && (
          <p className="text-xs text-muted-foreground">
            Margem por canal = preço − taxa da plataforma − custo (os 10% de serviço ficam de fora).
            Taxas do Financeiro: 99 {feePcts['99food'].fee_pct}% · iFood {feePcts.ifood.fee_pct}%.
          </p>
        )}

        {suspects.length > 0 && (
          <Card className="border-amber-500/40" data-testid="unit-suspects">
            <CardContent className="p-3">
              <button
                type="button"
                className="w-full flex items-center gap-2 text-sm text-amber-500 font-medium text-left"
                onClick={() => setShowSuspects(v => !v)}
              >
                {showSuspects ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                <AlertTriangle className="h-4 w-4" />
                {suspects.length} ingrediente{suspects.length > 1 ? 's' : ''} de receita com unidade suspeita (nada foi alterado)
              </button>
              {showSuspects && (
                <ul className="mt-2 space-y-1 text-sm">
                  {suspects.map((s, i) => (
                    <li key={i} className="flex flex-wrap items-center gap-x-2">
                      <button
                        type="button"
                        className="font-medium underline-offset-2 hover:underline"
                        onClick={() => {
                          const row = rows.find(r => r.product_id === s.product_id);
                          if (row) openRecipe(row);
                        }}
                      >
                        {s.product_name}
                      </button>
                      <span className="text-muted-foreground">· {s.ingredient_name}: {s.reason}</span>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        )}

        {/* Filtros */}
        <div className="flex flex-col sm:flex-row flex-wrap gap-3">
          <div className="relative flex-1 min-w-[12rem] sm:max-w-sm">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
            <Input
              placeholder="Buscar produto..."
              value={search}
              onChange={e => setSearch(e.target.value)}
              className="pl-9"
              data-testid="cmv-search"
            />
          </div>
          <Select value={category} onValueChange={setCategory}>
            <SelectTrigger className="w-full sm:w-48" data-testid="cmv-category">
              <SelectValue placeholder="Categoria" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">Todas as categorias</SelectItem>
              {categories.map(c => (
                <SelectItem key={c.id} value={c.id}>{c.icon ? `${c.icon} ` : ''}{c.name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={only} onValueChange={setOnly}>
            <SelectTrigger className="w-full sm:w-52" data-testid="cmv-filter">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">Todos os produtos</SelectItem>
              <SelectItem value="no_cost">Só sem custo</SelectItem>
              <SelectItem value="incomplete">Só receita incompleta</SelectItem>
            </SelectContent>
          </Select>
          <Select value={ordering} onValueChange={setOrdering}>
            <SelectTrigger className="w-full sm:w-44" data-testid="cmv-ordering">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {ORDERINGS.map(o => <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>

        {shownCount === 0 && (
          <p className="text-center py-10 text-muted-foreground">Nenhum produto encontrado</p>
        )}

        {groups.map(group => (
          <section key={group.id} className="space-y-2" data-testid={`cmv-group-${group.id}`}>
            <h2 className="font-heading text-lg flex items-center gap-2">
              {group.icon && <span>{group.icon}</span>}
              {group.name}
              <span className="text-xs text-muted-foreground font-normal">
                {group.rows.filter(r => r.has_cost).length} de {group.rows.length} com custo
              </span>
            </h2>

            {/* Tela larga: tabela */}
            <Card className="hidden md:block">
              <CardContent className="p-0 overflow-x-auto">
                <table className="w-full text-sm" data-testid="cmv-table">
                  <thead className="bg-muted/40">
                    <tr className="border-b border-border">
                      <th className="text-left px-3 py-2 font-heading font-semibold">Produto</th>
                      <th className="text-right px-3 py-2 font-heading font-semibold">Preço</th>
                      <th className="text-right px-3 py-2 font-heading font-semibold">Custo</th>
                      {CHANNELS.map(c => (
                        <th key={c.key} className="text-right px-3 py-2 font-heading font-semibold whitespace-nowrap">{c.label}</th>
                      ))}
                      <th className="text-right px-3 py-2 font-heading font-semibold">Ações</th>
                    </tr>
                  </thead>
                  <tbody>
                    {group.rows.map(r => (
                      <tr key={r.product_id} className="border-b border-border/50 hover:bg-muted/30 transition-colors" data-testid={`cmv-row-${r.product_id}`}>
                        <td className="px-3 py-2 align-top">
                          <span className="font-medium">{r.product_name}</span>
                          <CostBadges row={r} />
                        </td>
                        <td className="px-3 py-2 text-right align-top whitespace-nowrap">
                          {formatCurrency(r.sale_price)}
                          {r.site_price_set && (
                            <div className="text-[11px] text-muted-foreground" data-testid={`cmv-site-price-${r.product_id}`}>
                              site {formatCurrency(r.site_price)}
                            </div>
                          )}
                        </td>
                        <td className="px-3 py-2 text-right align-top whitespace-nowrap">
                          <CostCell
                            row={r}
                            editing={editing === r.product_id}
                            value={editValue}
                            onChange={setEditValue}
                            onSave={() => saveManualCost(r)}
                            onCancel={() => setEditing(null)}
                            saving={saving}
                          />
                        </td>
                        {CHANNELS.map(c => (
                          <td key={c.key} className="px-3 py-2 text-right align-top whitespace-nowrap">
                            <MarginCell channel={r.channels[c.key]} row={r} />
                          </td>
                        ))}
                        <td className="px-3 py-2 align-top">{actions(r)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </CardContent>
            </Card>

            {/* Celular: um cartão por produto */}
            <div className="md:hidden space-y-2">
              {group.rows.map(r => (
                <Card key={r.product_id} data-testid={`cmv-card-${r.product_id}`}>
                  <CardContent className="p-3 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="font-medium">{r.product_name}</p>
                        <CostBadges row={r} />
                      </div>
                      <div className="text-right shrink-0">
                        <p className="font-semibold">{formatCurrency(r.sale_price)}</p>
                        {r.site_price_set && (
                          <p className="text-[11px] text-muted-foreground">site {formatCurrency(r.site_price)}</p>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center justify-between gap-2 text-sm">
                      <span className="text-muted-foreground">Custo</span>
                      <CostCell
                        row={r}
                        editing={editing === r.product_id}
                        value={editValue}
                        onChange={setEditValue}
                        onSave={() => saveManualCost(r)}
                        onCancel={() => setEditing(null)}
                        saving={saving}
                      />
                    </div>
                    <div className="grid grid-cols-4 gap-1 text-center text-xs">
                      {CHANNELS.map(c => (
                        <div key={c.key} className="rounded-md bg-muted/40 border border-border p-1.5">
                          <p className="text-[10px] text-muted-foreground">{c.label}</p>
                          <MarginCell channel={r.channels[c.key]} row={r} />
                        </div>
                      ))}
                    </div>
                    {actions(r)}
                  </CardContent>
                </Card>
              ))}
            </div>
          </section>
        ))}

        <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1.5"><span className="inline-block w-3 h-3 rounded-full bg-emerald-500" /> Margem &gt; 60%</span>
          <span className="inline-flex items-center gap-1.5"><span className="inline-block w-3 h-3 rounded-full bg-amber-400" /> 40% — 60%</span>
          <span className="inline-flex items-center gap-1.5"><span className="inline-block w-3 h-3 rounded-full bg-destructive" /> &lt; 40%</span>
          <span>Custo: receita → item de estoque do produto → custo manual.</span>
        </div>
      </div>

      <RecipeDialog
        open={!!recipeProduct}
        onOpenChange={v => { if (!v) setRecipeProduct(null); }}
        product={recipeProduct}
        onSaved={load}
      />
    </Layout>
  );
}
