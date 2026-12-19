// Tirar os 10% da comanda: o caixa tira sem chamar gerente, com motivo obrigatório,
// e pode devolver enquanto a comanda não fecha. O servidor valida tudo (taxa_servico.py).
import React, { useState } from 'react';
import { Button } from './ui/button';
import { Input } from './ui/input';
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from './ui/dialog';
import { ordersAPI } from '../lib/api';
import { formatCurrency } from '../lib/utils';
import { apiError, formatTime } from '../lib/billing';
import { toast } from 'sonner';

export const MOTIVOS_10 = [
  ['cliente_recusou', 'Cliente não quis pagar'],
  ['demora', 'Demora no atendimento'],
  ['reclamacao', 'Reclamação do cliente'],
  ['funcionario', 'Consumo de funcionário'],
  ['outro', 'Outro'],
];

export function TaxaServicoControle({ order, onDone, disabled }) {
  const [aberto, setAberto] = useState(false);
  const [codigo, setCodigo] = useState('');
  const [texto, setTexto] = useState('');
  const [ocupado, setOcupado] = useState(false);
  if (!order || order.is_closed) return null;
  const retirada = order.service_fee_removal;
  const valor = Number(order.service_fee || 0);

  const rodar = async (fn, ok) => {
    setOcupado(true);
    try {
      await fn();
      toast.success(ok);
      setAberto(false);
      await onDone?.();
    } catch (e) {
      toast.error(apiError(e, 'Não foi possível alterar os 10%'));
    } finally {
      setOcupado(false);
    }
  };
  const confirmar = () => {
    if (!codigo) return toast.error('Escolha o motivo');
    if (codigo === 'outro' && !texto.trim()) return toast.error('Escreva o motivo');
    return rodar(() => ordersAPI.removeServiceFee(order.id, { reason_code: codigo, reason_text: texto.trim() || undefined }),
      '10% retirados');
  };

  if (retirada) {
    return (
      <div className="rounded border border-amber-600/40 bg-amber-500/10 p-2 text-xs sm:text-sm space-y-1" data-testid="dez-retirado">
        <p><strong>10% retirados</strong> ({formatCurrency(retirada.amount)}) por {retirada.removed_by_name} às {formatTime(retirada.removed_at)}</p>
        <p>Motivo: {retirada.reason_code === 'outro' ? retirada.reason_text : retirada.reason_label}</p>
        <Button variant="outline" size="sm" disabled={disabled || ocupado} data-testid="dez-devolver"
          onClick={() => rodar(() => ordersAPI.restoreServiceFee(order.id), '10% devolvidos à comanda')}>
          Devolver os 10%
        </Button>
      </div>
    );
  }
  if (!(valor > 0)) return null;
  return (
    <>
      <Button variant="outline" size="sm" className="w-full" disabled={disabled || ocupado}
        onClick={() => { setCodigo(''); setTexto(''); setAberto(true); }} data-testid="dez-tirar">
        Tirar os 10% ({formatCurrency(valor)})
      </Button>
      <Dialog open={aberto} onOpenChange={(o) => !ocupado && setAberto(o)}>
        <DialogContent className="max-w-sm" data-testid="dez-dialogo">
          <DialogHeader>
            <DialogTitle>Tirar os 10%</DialogTitle>
            <DialogDescription>
              {formatCurrency(valor)} saem da conta. Fica registrado quem tirou, quando e o motivo.
            </DialogDescription>
          </DialogHeader>
          <fieldset className="space-y-2" aria-label="Motivo">
            {MOTIVOS_10.map(([c, rotulo]) => (
              <label key={c} className="flex items-center gap-2 rounded border p-2 cursor-pointer min-h-[44px]">
                <input type="radio" name="motivo-10" checked={codigo === c} onChange={() => setCodigo(c)}
                  data-testid={`dez-motivo-${c}`} />
                {rotulo}
              </label>
            ))}
            {codigo === 'outro' && (
              <Input value={texto} maxLength={200} onChange={(e) => setTexto(e.target.value)}
                placeholder="Escreva o motivo" data-testid="dez-texto" />
            )}
          </fieldset>
          <DialogFooter>
            <Button variant="outline" onClick={() => setAberto(false)} disabled={ocupado}>Voltar</Button>
            <Button onClick={confirmar} disabled={ocupado} data-testid="dez-confirmar">
              {ocupado ? 'Salvando...' : 'Tirar os 10%'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

// Lista "10% retirados" do fechamento do caixa (prévia, confirmação e histórico).
export function DezRetirados({ resumo }) {
  if (!resumo || !resumo.count) return null;
  return (
    <div className="rounded border p-2 space-y-1" data-testid="dez-retirados">
      <p><strong>10% retirados:</strong> {resumo.count} · total {formatCurrency(resumo.total)}</p>
      <ul className="text-xs space-y-1">
        {resumo.items.map((i) => (
          <li key={`${i.order_id}-${i.at}`}>
            {i.order_label} · {formatCurrency(i.amount)} · {i.by} · {i.reason}
          </li>
        ))}
      </ul>
    </div>
  );
}
