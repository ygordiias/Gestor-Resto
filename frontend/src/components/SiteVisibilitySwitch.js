import React from 'react';
import { Switch } from './ui/switch';
import { ehAdicional, textoDaLoja } from '../lib/siteVisibility';

/** Chave "Mostrar na loja online" no cartão do produto, com a situação atual. */
export default function SiteVisibilitySwitch({ product, info, saving, onChange }) {
  const adicional = ehAdicional(info);
  return (
    <div className="mt-3 flex items-center gap-2 rounded-md border border-border p-2">
      <Switch
        id={`site-visible-${product.id}`}
        checked={!adicional && product.site_visible !== false}
        disabled={saving || adicional}
        onCheckedChange={v => onChange(product, v)}
        data-testid={`site-visible-${product.id}`}
      />
      <div className="min-w-0">
        <label htmlFor={`site-visible-${product.id}`} className="text-sm font-medium">Mostrar na loja online</label>
        {info && (
          <p className={`text-xs ${info.visible ? 'text-emerald-500' : 'text-muted-foreground'}`}
            data-testid={`site-status-${product.id}`}>{textoDaLoja(info)}</p>
        )}
      </div>
    </div>
  );
}
