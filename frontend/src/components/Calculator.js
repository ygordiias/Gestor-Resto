import React, { useEffect, useState } from 'react';
import { Button } from './ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from './ui/dialog';
import { evaluate, formatNumber } from '../lib/cashierTools';

const KEYS = ['7', '8', '9', '÷', '4', '5', '6', '×', '1', '2', '3', '-', '0', ',', '=', '+'];

/**
 * Calculadora do caixa (F2). Teclado: números, + - * /, vírgula ou ponto,
 * Enter (=), Backspace, Delete/C (limpar) e Esc (fechar).
 * "Usar este valor" devolve o resultado para o pagamento selecionado.
 */
export default function Calculator({ open, onOpenChange, onUse }) {
  const [expr, setExpr] = useState('');
  const [result, setResult] = useState(null);

  const press = key => {
    if (key === '=') { setResult(evaluate(expr)); return; }
    if (key === 'C') { setExpr(''); setResult(null); return; }
    if (key === '⌫') { setExpr(e => e.slice(0, -1)); return; }
    // Depois de "=", um número começa conta nova; um operador continua do resultado.
    if (result !== null) {
      const continues = /[+\-×÷]/.test(key);
      setExpr(continues ? formatNumber(result).replace(/\./g, '') + key : key);
      setResult(null);
      return;
    }
    setExpr(e => e + key);
  };

  useEffect(() => {
    if (!open) return undefined;
    const onKey = e => {
      const map = { '*': '×', '/': '÷', '.': ',', Enter: '=', '=': '=', Backspace: '⌫', Delete: 'C', c: 'C', C: 'C' };
      const key = map[e.key] || (/^[0-9+\-,()]$/.test(e.key) ? e.key : null);
      if (!key) return;
      e.preventDefault();
      press(key);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  useEffect(() => { if (open) { setExpr(''); setResult(null); } }, [open]);

  const preview = result ?? evaluate(expr);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xs" data-testid="cashier-calculator">
        <DialogHeader>
          <DialogTitle>Calculadora</DialogTitle>
          <DialogDescription>Atalho F2. Enter calcula, Esc fecha.</DialogDescription>
        </DialogHeader>
        <div className="rounded bg-muted p-2 text-right">
          <div className="min-h-[1.25rem] break-all text-sm text-muted-foreground" data-testid="calc-expr">{expr || '0'}</div>
          <div className="text-2xl font-bold" data-testid="calc-result">
            {preview === null ? (expr ? 'Erro' : '0') : formatNumber(preview)}
          </div>
        </div>
        <div className="grid grid-cols-4 gap-1">
          <Button type="button" variant="outline" onClick={() => press('C')}>C</Button>
          <Button type="button" variant="outline" onClick={() => press('(')}>(</Button>
          <Button type="button" variant="outline" onClick={() => press(')')}>)</Button>
          <Button type="button" variant="outline" onClick={() => press('⌫')}>⌫</Button>
          {KEYS.map(k => (
            <Button key={k} type="button" variant={k === '=' ? 'default' : 'outline'} onClick={() => press(k)}>{k}</Button>
          ))}
        </div>
        {onUse && (
          <Button type="button" className="w-full" disabled={preview === null || preview <= 0}
            onClick={() => { onUse(Math.round(preview * 100) / 100); onOpenChange(false); }}
            data-testid="calc-use">
            Usar este valor no pagamento
          </Button>
        )}
      </DialogContent>
    </Dialog>
  );
}
