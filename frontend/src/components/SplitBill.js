import React, { useMemo, useState } from 'react';
import { toast } from 'sonner';
import api from '../lib/api';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { changeFor, fromCents, splitParts, toCents } from '../lib/cashierTools';

const money = v => Number(v || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
const errorText = e => {
  const d = e?.response?.data?.detail;
  return typeof d === 'string' ? d : d?.message || (e?.response ? 'Falha na operação' : 'Sem conexão com o servidor');
};
const METHODS = [
  ['cash', 'Dinheiro'], ['pix', 'PIX'], ['credit', 'Crédito'], ['debit', 'Débito'], ['voucher', 'Voucher'],
];
const newId = () => `${Date.now()}-${Math.random().toString(36).slice(2)}`;

/** Recebe uma parte com uma ou mais formas; "Recebido" mostra o troco do dinheiro. */
function PartPayment({ order, part, onDone, onCancel }) {
  const [lines, setLines] = useState([{ id: newId(), method: 'cash', amount: String(part.amount) }]);
  const [received, setReceived] = useState('');
  const [busy, setBusy] = useState(false);
  const total = lines.reduce((s, l) => s + toCents(l.amount), 0);
  const due = toCents(part.amount);
  const cashDue = lines.filter(l => l.method === 'cash').reduce((s, l) => s + toCents(l.amount), 0);
  const change = cashDue > 0 ? changeFor(received, fromCents(cashDue)) : null;
  const set = (id, field, value) => setLines(old => old.map(l => (l.id === id ? { ...l, [field]: value } : l)));

  const submit = async () => {
    if (busy || total !== due) return;
    setBusy(true);
    try {
      await api.post(`/orders/${encodeURIComponent(order.id)}/partial-payments`, {
        split_part: part.index,
        payments: lines.map(l => ({ method: l.method, amount: Number(l.amount) })),
      });
      toast.success(`Parte ${part.index} recebida`);
      onDone();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2 rounded border border-green-600 p-2" data-testid={`split-part-form-${part.index}`}>
      <p className="text-sm font-medium">Receber parte {part.index}: {money(part.amount)}</p>
      {lines.map(l => (
        <div key={l.id} className="flex gap-2">
          <select className="rounded-md border bg-background p-1 text-sm" value={l.method} onChange={e => set(l.id, 'method', e.target.value)}>
            {METHODS.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
          </select>
          <Input type="number" step="0.01" min="0" className="flex-1" value={l.amount} onChange={e => set(l.id, 'amount', e.target.value)} />
          {lines.length > 1 && (
            <Button type="button" variant="ghost" size="sm" onClick={() => setLines(old => old.filter(x => x.id !== l.id))}>×</Button>
          )}
        </div>
      ))}
      <Button type="button" variant="outline" size="sm" className="w-full"
        onClick={() => setLines(old => [...old, { id: newId(), method: 'pix', amount: String(fromCents(Math.max(0, due - total))) }])}>
        + Outra forma nesta parte
      </Button>
      {cashDue > 0 && (
        <div className="flex items-center gap-2 text-sm">
          <span className="shrink-0">Recebido em dinheiro</span>
          <Input type="number" step="0.01" min="0" value={received} onChange={e => setReceived(e.target.value)} />
          {change !== null && <strong className="shrink-0" data-testid="split-change">Troco: {money(change)}</strong>}
        </div>
      )}
      {total !== due && (
        <p className="text-xs text-red-600">As formas somam {money(fromCents(total))}; a parte é {money(part.amount)}.</p>
      )}
      <div className="flex gap-2">
        <Button type="button" variant="outline" size="sm" disabled={busy} onClick={onCancel}>Cancelar</Button>
        <Button type="button" size="sm" className="flex-1" disabled={busy || total !== due} onClick={submit}>
          {busy ? 'Recebendo...' : 'Confirmar parte'}
        </Button>
      </div>
    </div>
  );
}

/**
 * Dividir a conta em N pessoas (Fase 3.2). As partes ficam gravadas na comanda
 * (POST /orders/{id}/split); cada uma é paga como pagamento parcial. A última
 * vai para o fechamento normal da conta (onUseLastPart).
 */
export default function SplitBill({ order, register, onChanged, onUseLastPart }) {
  const [people, setPeople] = useState('2');
  const [paying, setPaying] = useState(null);
  const [busy, setBusy] = useState(false);
  const remainingCents = toCents(order.total) - toCents(order.paid_amount);
  const plan = order.split_plan;
  const unpaid = (plan?.parts || []).filter(p => p.status !== 'paid');
  const unpaidCents = unpaid.reduce((s, p) => s + toCents(p.amount), 0);
  const current = !!plan && unpaidCents === remainingCents;
  const preview = useMemo(() => splitParts(remainingCents, Number(people)), [remainingCents, people]);

  const run = async (fn) => {
    if (busy) return;
    setBusy(true);
    try { await fn(); await onChanged(); } catch (e) { toast.error(errorText(e)); } finally { setBusy(false); }
  };
  const split = () => run(() => api.post(`/orders/${encodeURIComponent(order.id)}/split`, { people: Number(people) }));
  const undo = () => run(() => api.delete(`/orders/${encodeURIComponent(order.id)}/split`));

  if (remainingCents <= 0) return null;

  return (
    <div className="space-y-2 rounded-lg border p-3" data-testid="split-bill">
      <div className="flex items-center justify-between">
        <strong className="text-sm">Dividir a conta</strong>
        {plan && <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={undo}>Desfazer divisão</Button>}
      </div>
      {(!plan || !current) && (
        <>
          {plan && !current && <p className="text-xs text-amber-700">A conta mudou depois da divisão: divida de novo.</p>}
          <div className="flex items-center gap-2">
            <span className="text-sm">Falta {money(fromCents(remainingCents))} em</span>
            <Input type="number" min="2" max="50" className="w-20" value={people} onChange={e => setPeople(e.target.value)}
              data-testid="split-people" />
            <span className="text-sm">pessoas</span>
            <Button type="button" size="sm" disabled={busy || !preview.length || !register} onClick={split} data-testid="split-btn">
              Dividir
            </Button>
          </div>
          {preview.length > 0 && (
            <p className="text-xs text-muted-foreground">
              {preview.map(c => money(fromCents(c))).join(' + ')}
              {preview[0] !== preview[preview.length - 1] && ' (o centavo que sobra fica na 1ª parte)'}
            </p>
          )}
        </>
      )}
      {plan && current && (
        <div className="space-y-1">
          {plan.parts.map(part => {
            const isLast = part.status !== 'paid' && unpaid.length === 1;
            return (
              <div key={part.index} className="space-y-1">
                <div className="flex items-center justify-between gap-2 text-sm">
                  <span>Parte {part.index} de {plan.people}: <strong>{money(part.amount)}</strong></span>
                  {part.status === 'paid' ? (
                    <span className="font-medium text-green-700">Paga</span>
                  ) : isLast ? (
                    <Button type="button" size="sm" variant="outline" disabled={busy}
                      onClick={() => onUseLastPart(part.amount)} data-testid={`split-last-${part.index}`}>
                      Última parte: fechar a conta
                    </Button>
                  ) : (
                    <Button type="button" size="sm" variant="outline" disabled={busy || !register || paying !== null}
                      onClick={() => setPaying(part.index)} data-testid={`split-pay-${part.index}`}>
                      Receber
                    </Button>
                  )}
                </div>
                {paying === part.index && (
                  <PartPayment order={order} part={part} onCancel={() => setPaying(null)}
                    onDone={async () => { setPaying(null); await onChanged(); }} />
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
