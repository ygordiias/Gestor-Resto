import React, { useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import api from '../lib/api';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/dialog';
import { orderTitle } from '../lib/orderIdentity';
import { stockWarningsText } from '../lib/cmv';

const money = v => Number(v || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
const errorText = e => {
  const d = e?.response?.data?.detail;
  return typeof d === 'string' ? d : d?.message || (e?.response ? 'Falha na operação' : 'Sem conexão com o servidor');
};
const norm = t => String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

/**
 * Caixa lança itens.
 * - mode="add": numa mesa/comanda aberta (POST /orders/{id}/items).
 * - mode="counter": venda avulsa de balcão, sem mesa e sem 10% (POST /orders/counter).
 * Preço, nome e tipo vêm do cadastro no servidor; itens de balcão não vão para os KDS.
 */
export default function CashierItemsDialog({ open, onOpenChange, mode, order, onDone }) {
  const [products, setProducts] = useState([]);
  const [search, setSearch] = useState('');
  const [cart, setCart] = useState([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setCart([]); setSearch('');
    api.get('/products')
      .then(res => setProducts((res.data || []).filter(p => p.is_available !== false)))
      .catch(e => toast.error(errorText(e)));
  }, [open]);

  const found = useMemo(() => {
    const term = norm(search.trim());
    const list = term ? products.filter(p => norm(p.name).includes(term)) : products;
    return [...list].sort((a, b) => (b.counter_item === true) - (a.counter_item === true) || a.name.localeCompare(b.name));
  }, [products, search]);

  const add = p => setCart(old => {
    const hit = old.find(x => x.id === p.id);
    if (hit) return old.map(x => (x.id === p.id ? { ...x, quantity: Math.min(99, x.quantity + 1) } : x));
    return [...old, { id: p.id, name: p.name, price: Number(p.price || 0), counter: !!p.counter_item, quantity: 1, notes: '' }];
  });
  const update = (id, field, value) => setCart(old => old.map(x => (x.id === id ? { ...x, [field]: value } : x)));
  const remove = id => setCart(old => old.filter(x => x.id !== id));

  const counterSale = mode === 'counter';
  const feePct = counterSale ? 0 : Number(order?.service_fee_percentage ?? 10);
  const sub = cart.reduce((s, x) => s + x.price * x.quantity, 0);
  const feeBase = cart.filter(x => !x.counter).reduce((s, x) => s + x.price * x.quantity, 0);
  const fee = Math.round(feeBase * feePct) / 100;

  const submit = async () => {
    if (busy || !cart.length) return;
    const body = { items: cart.map(x => ({ product_id: x.id, quantity: Number(x.quantity) || 1, notes: x.notes.trim() || null })) };
    setBusy(true);
    try {
      const res = counterSale
        ? await api.post('/orders/counter', body)
        : await api.post(`/orders/${encodeURIComponent(order.id)}/items`, body);
      toast.success(counterSale ? `Venda de balcão Nº ${res.data.order_number} criada: receba o pagamento` : 'Itens lançados');
      const stockWarning = stockWarningsText(res);
      if (stockWarning) toast.warning(stockWarning, { duration: 8000 });
      onOpenChange(false);
      onDone?.(res.data);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={o => { if (!busy) onOpenChange(o); }}>
      <DialogContent className="max-w-3xl max-h-[90vh] overflow-y-auto" data-testid="cashier-items-dialog">
        <DialogHeader>
          <DialogTitle>{counterSale ? 'Venda de balcão' : `Adicionar itens · ${orderTitle(order)}`}</DialogTitle>
          <DialogDescription>
            {counterSale
              ? 'Venda rápida sem mesa e sem comanda: não paga 10%, recebe Nº do pedido e é paga na hora.'
              : 'Itens comuns vão para Cozinha, Bar e Churrasqueira. Itens de balcão já saem entregues e não pagam os 10%.'}
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-2">
            <Input autoFocus placeholder="Buscar produto..." value={search} onChange={e => setSearch(e.target.value)}
              data-testid="cashier-items-search" />
            <div className="max-h-80 overflow-y-auto rounded border">
              {found.map(p => (
                <button key={p.id} type="button" onClick={() => add(p)}
                  className="flex w-full items-center justify-between gap-2 border-b px-2 py-2 text-left text-sm hover:bg-muted">
                  <span>{p.name}{p.counter_item && <span className="ml-2 rounded bg-amber-100 px-1 text-xs text-amber-900">Balcão</span>}</span>
                  <span className="shrink-0">{money(p.price)}</span>
                </button>
              ))}
              {!found.length && <p className="p-2 text-sm text-muted-foreground">Nenhum produto encontrado.</p>}
            </div>
          </div>
          <div className="space-y-2">
            {cart.map(x => (
              <div key={x.id} className="space-y-1 rounded border p-2 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{x.name}{x.counter && ' (balcão)'}</span>
                  <button type="button" className="text-red-600 underline" onClick={() => remove(x.id)}>Remover</button>
                </div>
                <div className="flex items-center gap-2">
                  <Input type="number" min="1" max="99" className="w-20" value={x.quantity}
                    onChange={e => update(x.id, 'quantity', Math.max(1, Math.min(99, parseInt(e.target.value, 10) || 1)))} />
                  <span>× {money(x.price)} = <strong>{money(x.price * x.quantity)}</strong></span>
                </div>
                {!x.counter && (
                  <Input placeholder="Observação para o preparo (opcional)" value={x.notes} maxLength={200}
                    onChange={e => update(x.id, 'notes', e.target.value)} />
                )}
              </div>
            ))}
            {!cart.length && <p className="text-sm text-muted-foreground">Clique nos produtos para adicionar.</p>}
            <div className="rounded bg-muted p-2 text-sm">
              <div className="flex justify-between"><span>Itens</span><span>{money(sub)}</span></div>
              {fee > 0 && <div className="flex justify-between"><span>{feePct}% (sem itens de balcão)</span><span>{money(fee)}</span></div>}
              <div className="flex justify-between font-bold"><span>A acrescentar</span><span>{money(sub + fee)}</span></div>
            </div>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" disabled={busy} onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button disabled={busy || !cart.length} onClick={submit} data-testid="cashier-items-submit">
            {busy ? 'Lançando...' : counterSale ? 'Criar venda e receber' : 'Lançar itens'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
