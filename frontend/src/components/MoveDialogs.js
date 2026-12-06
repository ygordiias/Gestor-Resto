import React, { useEffect, useState } from 'react';
import { toast } from 'sonner';
import api from '../lib/api';
import { Button } from './ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/dialog';
import { orderTitle } from '../lib/orderIdentity';

const money = v => Number(v || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
const errorText = e => {
  const d = e?.response?.data?.detail;
  return typeof d === 'string' ? d : d?.message || (e?.response ? 'Falha na operação' : 'Sem conexão com o servidor');
};

// Comandas do salão abertas, para juntar (online e delivery não entram).
export const mergeCandidates = (orders, order) => (orders || []).filter(o =>
  o.id !== order?.id && !o.is_closed && o.status !== 'cancelled'
  && o.source !== 'online' && !o.external_source && !o.delivery_type);

/** Juntar a comanda selecionada em outra (caixa e admin). Vale o Nº da comanda de destino. */
export function MergeOrderDialog({ open, onOpenChange, order, orders, onDone }) {
  const [targetId, setTargetId] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) setTargetId(''); }, [open]);
  const candidates = mergeCandidates(orders, order);
  const target = candidates.find(o => o.id === targetId);
  const feeDiffers = target && Number(target.service_fee_percentage ?? 10) !== Number(order?.service_fee_percentage ?? 10);

  const submit = async () => {
    if (!target || busy) return;
    setBusy(true);
    try {
      const res = await api.post(`/orders/${encodeURIComponent(order.id)}/merge`, { target_order_id: target.id });
      toast.success(`Juntada em ${orderTitle(res.data)}`);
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
      <DialogContent className="max-w-lg" data-testid="merge-order-dialog">
        <DialogHeader>
          <DialogTitle>Juntar {orderTitle(order)} em outra comanda</DialogTitle>
          <DialogDescription>
            Itens e pagamentos já feitos vão para a comanda escolhida, que mantém o Nº dela.
            Esta comanda deixa de existir (fica no histórico).
          </DialogDescription>
        </DialogHeader>
        <div className="max-h-72 space-y-1 overflow-y-auto">
          {candidates.map(o => (
            <label key={o.id} className={`flex cursor-pointer items-center justify-between gap-2 rounded border p-2 text-sm ${targetId === o.id ? 'border-primary bg-muted' : ''}`}>
              <span className="flex items-center gap-2">
                <input type="radio" name="merge-target" checked={targetId === o.id} onChange={() => setTargetId(o.id)} />
                {orderTitle(o)}
              </span>
              <span>{money(o.total)}{Number(o.service_fee_percentage ?? 10) ? '' : ' · sem taxa'}</span>
            </label>
          ))}
          {!candidates.length && <p className="text-sm text-muted-foreground">Nenhuma outra comanda aberta.</p>}
        </div>
        {feeDiffers && (
          <p className="text-sm font-medium text-red-600">
            Taxas diferentes: iguale os 10% nas duas comandas antes de juntar.
          </p>
        )}
        <DialogFooter>
          <Button variant="outline" disabled={busy} onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button disabled={busy || !target || feeDiffers} onClick={submit} data-testid="merge-order-submit">
            {busy ? 'Juntando...' : 'Juntar'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/**
 * Transferir mesa (para uma mesa livre: caixa, admin e garçom) ou
 * juntar mesas (numa mesa ocupada: caixa e admin).
 */
export function TableMoveDialog({ open, onOpenChange, table, tables, canMerge, onDone }) {
  const [targetId, setTargetId] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) setTargetId(''); }, [open]);
  const others = (tables || []).filter(t => t.id !== table?.id && t.status !== 'cleaning')
    .sort((a, b) => a.number - b.number);
  const free = others.filter(t => t.status !== 'occupied');
  const busyTables = others.filter(t => t.status === 'occupied');
  const target = others.find(t => t.id === targetId);
  const merging = target?.status === 'occupied';

  const submit = async () => {
    if (!target || busy) return;
    setBusy(true);
    try {
      const path = merging ? 'merge' : 'transfer';
      const res = await api.post(`/tables/${encodeURIComponent(table.id)}/${path}`, { to_table_id: target.id });
      toast.success(merging ? `Mesa ${res.data.from_table} juntada na mesa ${res.data.to_table}`
        : `Mesa ${res.data.from_table} transferida para a mesa ${res.data.to_table}`);
      onOpenChange(false);
      onDone?.(res.data);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const pick = (list, title) => (
    <div>
      <p className="mb-1 text-sm font-medium">{title}</p>
      <div className="flex flex-wrap gap-1">
        {list.map(t => (
          <Button key={t.id} type="button" size="sm" variant={targetId === t.id ? 'default' : 'outline'}
            onClick={() => setTargetId(t.id)} data-testid={`move-target-${t.number}`}>
            {t.number}
          </Button>
        ))}
        {!list.length && <span className="text-sm text-muted-foreground">Nenhuma</span>}
      </div>
    </div>
  );

  return (
    <Dialog open={open} onOpenChange={o => { if (!busy) onOpenChange(o); }}>
      <DialogContent className="max-w-lg" data-testid="table-move-dialog">
        <DialogHeader>
          <DialogTitle>Mesa {table?.number}: {canMerge ? 'transferir ou juntar' : 'transferir'}</DialogTitle>
          <DialogDescription>
            Transferir leva todas as comandas da mesa para uma mesa livre.
            {canMerge && ' Juntar leva para uma mesa ocupada: comandas físicas continuam separadas; pedidos sem comanda viram um só.'}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          {pick(free, 'Mesas livres (transferir)')}
          {canMerge && pick(busyTables, 'Mesas ocupadas (juntar)')}
        </div>
        <DialogFooter>
          <Button variant="outline" disabled={busy} onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button disabled={busy || !target} onClick={submit} data-testid="table-move-submit">
            {busy ? 'Movendo...' : !target ? 'Escolha a mesa' : merging ? `Juntar na mesa ${target.number}` : `Transferir para a mesa ${target.number}`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
