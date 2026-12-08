import React, { useEffect, useState } from 'react';
import { Button } from './ui/button';
import { Card, CardContent } from './ui/card';
import { Label } from './ui/label';
import { Textarea } from './ui/textarea';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogDescription } from './ui/dialog';
import { formatDate } from '../lib/utils';
import { AlertTriangle, History, RotateCcw, Trash2 } from 'lucide-react';

/**
 * Exclusão lógica: pede o motivo (obrigatório). Se `usedBy` tiver produtos,
 * mostra quais usam o item e o botão vira "Excluir mesmo assim".
 */
export function DeleteReasonDialog({ open, onOpenChange, title, itemName, description, usedBy = [], onConfirm }) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (open) setReason(''); }, [open]);

  const valid = reason.trim().length >= 3;
  const submit = async () => {
    if (!valid) return;
    setBusy(true);
    try {
      await onConfirm(reason.trim());
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md" data-testid="delete-reason-dialog">
        <DialogHeader>
          <DialogTitle className="font-heading flex items-center gap-2">
            <Trash2 className="h-5 w-5 text-destructive" /> {title}
          </DialogTitle>
          <DialogDescription>
            <span className="font-medium text-foreground">{itemName}</span>
            {' — '}{description || 'Sai das listas, mas não é apagado: continua nos relatórios e pode ser restaurado.'}
          </DialogDescription>
        </DialogHeader>

        {usedBy.length > 0 && (
          <div className="rounded-md border border-amber-500/40 bg-amber-500/10 p-3 text-sm space-y-1" data-testid="delete-usage">
            <p className="flex items-center gap-1.5 font-medium text-amber-500">
              <AlertTriangle className="h-4 w-4" /> Usado na receita de {usedBy.length} produto{usedBy.length > 1 ? 's' : ''}:
            </p>
            <ul className="list-disc pl-5 text-muted-foreground max-h-32 overflow-y-auto">
              {usedBy.map(p => <li key={p.id}>{p.name}</li>)}
            </ul>
            <p className="text-xs text-muted-foreground">
              As receitas continuam com o último custo deste insumo, mas ele deixa de receber baixa.
            </p>
          </div>
        )}

        <div className="space-y-2">
          <Label>Motivo *</Label>
          <Textarea
            value={reason}
            onChange={e => setReason(e.target.value)}
            placeholder="Ex.: saiu do cardápio, cadastro duplicado..."
            maxLength={300}
            data-testid="delete-reason-input"
          />
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button variant="destructive" disabled={!valid || busy} onClick={submit} data-testid="delete-confirm-btn">
            {busy ? 'Excluindo...' : usedBy.length > 0 ? 'Excluir mesmo assim' : 'Excluir'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function HistoryList({ history }) {
  return (
    <ul className="mt-2 space-y-1 border-l border-border pl-3" data-testid="deletion-history">
      {[...history].reverse().map((h, i) => (
        <li key={i} className="text-xs text-muted-foreground">
          <span className={h.action === 'excluido' ? 'text-destructive' : 'text-emerald-500'}>
            {h.action === 'excluido' ? 'Excluído' : 'Restaurado'}
          </span>
          {' '}em {formatDate(h.at)} por {h.by?.name || '—'}
          {h.reason ? <> · “{h.reason}”</> : null}
        </li>
      ))}
    </ul>
  );
}

/** Lista de itens excluídos com motivo, autor, data, histórico e botão Restaurar. */
export function DeletedItemsList({ items, nameOf, subtitleOf, onRestore, emptyText = 'Nada excluído.' }) {
  const [openHistory, setOpenHistory] = useState({});
  if (!items.length) {
    return <p className="text-center text-muted-foreground py-12">{emptyText}</p>;
  }
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4" data-testid="deleted-items">
      {items.map(item => (
        <Card key={item.id} className="border-destructive/30" data-testid={`deleted-item-${item.id}`}>
          <CardContent className="p-4 space-y-2">
            <div>
              <h3 className="font-medium">{nameOf(item)}</h3>
              {subtitleOf && <p className="text-xs text-muted-foreground">{subtitleOf(item)}</p>}
            </div>
            <p className="text-xs text-muted-foreground">
              Excluído em {item.deleted_at ? formatDate(item.deleted_at) : '—'} por {item.deleted_by?.name || '—'}
            </p>
            {item.deleted_reason && <p className="text-sm">“{item.deleted_reason}”</p>}
            {openHistory[item.id] && <HistoryList history={item.deletion_history || []} />}
            <div className="flex gap-2 pt-2 border-t">
              <Button
                variant="outline"
                size="sm"
                className="flex-1"
                onClick={() => setOpenHistory(h => ({ ...h, [item.id]: !h[item.id] }))}
              >
                <History className="h-4 w-4 mr-2" /> Histórico
              </Button>
              <Button
                variant="outline"
                size="sm"
                className="flex-1 border-emerald-500/40 text-emerald-500 hover:bg-emerald-500/10"
                onClick={() => onRestore(item)}
                data-testid={`restore-${item.id}`}
              >
                <RotateCcw className="h-4 w-4 mr-2" /> Restaurar
              </Button>
            </div>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
