// Contagem da gaveta no fechamento: esperado em dinheiro, valor contado, diferença e
// justificativa obrigatória quando houver diferença (o servidor confere de novo: gaveta.py).
import React, { useEffect, useState } from 'react';
import api from '../lib/api';
import { formatCurrency, formatDate } from '../lib/utils';

export const JUSTIFICATIVA_MIN = 5;

// "1.234,56" | "170" | "170,5" -> centavos; null se vazio/inválido.
export function centavosDe(texto) {
  if (texto === null || texto === undefined) return null;
  let t = String(texto).replace(/R\$/g, '').replace(/\s/g, '');
  if (!t) return null;
  if (t.includes(',')) t = t.replace(/\./g, '').replace(',', '.');
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return null;
  return Math.round(Number(t) * 100);
}

// Situação da contagem: {pronto, diferenca (R$), precisaJustificar, erro}.
export function conferirContagem(esperado, contadoTexto, justificativa) {
  const contado = centavosDe(contadoTexto);
  if (contado === null) return { pronto: false, diferenca: null, precisaJustificar: false, erro: 'Informe o dinheiro contado' };
  const dif = contado - Math.round(Number(esperado || 0) * 100);
  const precisa = dif !== 0;
  const ok = !precisa || (justificativa || '').trim().length >= JUSTIFICATIVA_MIN;
  return { pronto: ok, diferenca: dif / 100, precisaJustificar: precisa,
    erro: ok ? null : 'Há diferença: escreva a justificativa' };
}

export function ContagemGaveta({ esperado, contado, onContado, justificativa, onJustificativa, disabled }) {
  const st = conferirContagem(esperado, contado, justificativa);
  const dif = st.diferenca;
  return (
    <div className="rounded border p-3 space-y-2" data-testid="contagem-gaveta">
      <p className="flex justify-between"><span>Esperado em dinheiro</span>
        <strong data-testid="contagem-esperado">{formatCurrency(esperado)}</strong></p>
      <label className="block space-y-1">
        <span className="font-medium">Dinheiro contado na gaveta</span>
        <input className="w-full rounded border bg-background px-3 h-11 text-base" inputMode="decimal"
          placeholder="Ex.: 170,00" value={contado} disabled={disabled}
          onChange={(e) => onContado(e.target.value)} data-testid="contagem-valor" />
      </label>
      {dif !== null && (
        <p className={`flex justify-between font-semibold ${dif === 0 ? 'text-green-600' : 'text-red-600'}`}
          data-testid="contagem-diferenca">
          <span>{dif === 0 ? 'Bateu' : dif > 0 ? 'Sobra' : 'Falta'}</span>
          <span>{formatCurrency(Math.abs(dif))}</span>
        </p>
      )}
      {st.precisaJustificar && (
        <label className="block space-y-1">
          <span className="font-medium">Justificativa da diferença (obrigatória)</span>
          <textarea className="w-full rounded border bg-background p-2 text-sm" rows={2} maxLength={500}
            value={justificativa} disabled={disabled} onChange={(e) => onJustificativa(e.target.value)}
            placeholder="Ex.: troco dado a mais na mesa 4" data-testid="contagem-justificativa" />
        </label>
      )}
    </div>
  );
}

export function HistoricoCaixa({ atualizar }) {
  const [linhas, setLinhas] = useState(null);
  useEffect(() => {
    let vivo = true;
    api.get('/cash-register/history', { params: { limit: 15 } })
      .then((r) => { if (vivo) setLinhas(r.data || []); })
      .catch(() => { if (vivo) setLinhas([]); });
    return () => { vivo = false; };
  }, [atualizar]);
  if (!linhas || !linhas.length) return null;
  return (
    <div className="space-y-2" data-testid="historico-caixa">
      <h3 className="font-semibold">Histórico do caixa</h3>
      {linhas.map((h) => {
        const dif = Number(h.cash_difference || 0);
        return (
          <div key={h.id} className="rounded border p-2 text-xs sm:text-sm space-y-1" data-testid={`historico-${h.id}`}>
            <p className="font-medium">{formatDate(h.closed_at)} · {h.closed_by || '—'}</p>
            <p>Esperado {formatCurrency(h.expected_cash)} · Contado{' '}
              {h.counted_cash === null || h.counted_cash === undefined ? '—' : formatCurrency(h.counted_cash)}
              {h.counted_cash !== null && h.counted_cash !== undefined && (
                <strong className={dif === 0 ? 'text-green-600' : 'text-red-600'}>
                  {' '}· {dif === 0 ? 'bateu' : `${dif > 0 ? 'sobra' : 'falta'} ${formatCurrency(Math.abs(dif))}`}
                </strong>
              )}
            </p>
            {h.difference_justification && <p>Justificativa: {h.difference_justification}</p>}
            {Number(h.service_fee_removed_count) > 0 && (
              <p>10% retirados: {h.service_fee_removed_count} · {formatCurrency(h.service_fee_removed_total)}</p>
            )}
            {Number(h.delivery_change_pending_count) > 0 && (
              <p className="text-red-600">Trocos de delivery pendentes: {h.delivery_change_pending_count}</p>
            )}
          </div>
        );
      })}
    </div>
  );
}
