import React from 'react';
import { AlertTriangle } from 'lucide-react';
import { Button } from './ui/button';
import { COST_ALERT_CASE } from '../lib/cmv';

// Alerta de custo do CMV (casos A, B, C). No caso A oferece criar a receita
// já com o insumo ligado ao produto (onCreateRecipe).
export default function CostAlert({ row, onCreateRecipe, compact = false }) {
  const alert = row?.cost_alert;
  if (!alert) return null;
  return (
    <div
      className="mt-1 rounded-md border border-destructive/40 bg-destructive/10 px-2 py-1 text-[11px] text-destructive text-left whitespace-normal"
      data-testid={`cost-alert-${row.product_id}`}
    >
      <div className="flex items-start gap-1">
        <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-px" />
        <span>
          <strong>{COST_ALERT_CASE[alert.case] || 'Atenção'}:</strong>{' '}
          {compact ? alert.label : alert.message}
        </span>
      </div>
      {alert.case === 'A' && onCreateRecipe && row.own_stock_id && (
        <Button
          size="sm"
          variant="outline"
          className="mt-1 h-7 text-[11px]"
          onClick={() => onCreateRecipe(row)}
          data-testid={`create-recipe-from-stock-${row.product_id}`}
        >
          Criar receita com este insumo
        </Button>
      )}
    </div>
  );
}
