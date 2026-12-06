// Ferramentas do caixa (Fase 3): dividir a conta, troco e calculadora.

export const toCents = value => Math.round(Number(value || 0) * 100);
export const fromCents = value => Math.round(value) / 100;

// Mesmo cálculo do backend (order_billing.split_parts): partes iguais e o
// centavo que sobra vai para a 1ª parte. 100,01 em 3 → 33,35 + 33,33 + 33,33.
export function splitParts(totalCents, people) {
  const n = Number(people);
  if (!Number.isInteger(n) || n < 2 || n > 50 || totalCents < n) return [];
  const base = Math.floor(totalCents / n);
  const rest = totalCents - base * n;
  return [base + rest, ...Array(n - 1).fill(base)];
}

// Troco do dinheiro recebido; null quando ainda não cobre o valor.
export function changeFor(received, due) {
  const r = toCents(received);
  const d = toCents(due);
  if (!(r > 0) || r < d) return null;
  return fromCents(r - d);
}

// ---------------------------------------------------------------- calculadora
// Avalia "12,5 + 3 × 2" sem eval: números (vírgula ou ponto), + - × ÷ * / x,
// parênteses e sinal negativo. Devolve número ou null se a conta for inválida.
export function evaluate(expression) {
  const text = String(expression || '').replace(/×|x/gi, '*').replace(/÷/g, '/').replace(/,/g, '.').replace(/\s+/g, '');
  if (!text || /[^0-9.+\-*/()]/.test(text)) return null;
  let pos = 0;
  const peek = () => text[pos];
  const number = () => {
    const m = /^\d*\.?\d+|^\d+\./.exec(text.slice(pos));
    if (!m) throw new Error('número');
    pos += m[0].length;
    return parseFloat(m[0]);
  };
  const factor = () => {
    if (peek() === '-') { pos += 1; return -factor(); }
    if (peek() === '+') { pos += 1; return factor(); }
    if (peek() === '(') {
      pos += 1;
      const v = expr();
      if (peek() !== ')') throw new Error('parêntese');
      pos += 1;
      return v;
    }
    return number();
  };
  const term = () => {
    let v = factor();
    while (peek() === '*' || peek() === '/') {
      const op = text[pos++];
      const r = factor();
      if (op === '/' && r === 0) throw new Error('divisão por zero');
      v = op === '*' ? v * r : v / r;
    }
    return v;
  };
  function expr() {
    let v = term();
    while (peek() === '+' || peek() === '-') {
      const op = text[pos++];
      const r = term();
      v = op === '+' ? v + r : v - r;
    }
    return v;
  }
  try {
    const v = expr();
    if (pos !== text.length || !Number.isFinite(v)) return null;
    return Math.round(v * 1e8) / 1e8;
  } catch {
    return null;
  }
}

export const formatNumber = value =>
  Number(value).toLocaleString('pt-BR', { maximumFractionDigits: 8 });
