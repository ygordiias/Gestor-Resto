import React from 'react';
import { itemOptionLines } from '../lib/itemOptions';

// Escolhas do item (combo, refrigerante, adicionais) nas telas da cozinha, bar e caixa.
export default function ItemOptions({ item, className = '' }) {
  const lines = itemOptionLines(item);
  if (!lines.length) return null;
  return (
    <ul className={`mt-1 space-y-0.5 ${className}`} data-testid="item-options">
      {lines.map((line) => <li key={line}>• {line}</li>)}
    </ul>
  );
}
