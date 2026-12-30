// Notas de compra: categorias da tela e leitura do código da nota.
// As categorias são as mesmas de backend/nota_compra.py (TIPOS).
export const TIPOS = [
  ['carne', 'Carne'], ['pao', 'Pão'], ['mercado', 'Mercado'], ['hortifruti', 'Hortifruti'],
  ['frios', 'Frios e laticínios'], ['bebidas', 'Bebidas'], ['embalagens', 'Embalagens'], ['limpeza', 'Limpeza'],
  ['gas', 'Gás'], ['combustivel', 'Combustível'], ['manutencao', 'Manutenção'], ['outros', 'Outros'],
];

const CHAVE = /\d{6}[0-9A-Z]{12}\d{26}/;

// Chave de acesso dentro do QR ou do texto digitado (null quando não há).
export function chaveDaNota(texto) {
  let t = String(texto || '').trim();
  if (/^https?:/i.test(t)) {
    try { t = decodeURIComponent(t); } catch { /* endereço malformado: usa como veio */ }
    return t.toUpperCase().match(CHAVE)?.[0] || null;
  }
  t = t.split('|')[0].toUpperCase().replace(/^CFE/, '').replace(/[\s.\-/]/g, '');
  return t.length === 44 && CHAVE.test(t) ? t : null;
}

// Evita mandar ao servidor o QR do Pix, do Wi-Fi ou o código de barras de um produto.
export function pareceNota(texto) {
  const t = String(texto || '').trim();
  if (/^https?:/i.test(t) && !/[?&](p|chNFe)=/i.test(t)) return false;
  return chaveDaNota(t) !== null;
}

// "1.234,56", "1234,56" e "1234.56" -> 1234.56. NaN quando não é número.
export function lerValor(texto) {
  let t = String(texto ?? '').replace(/[R$\s]/g, '');
  if (t.includes(',')) t = t.replace(/\./g, '').replace(',', '.');
  else if (/^\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, '');
  return /^\d+(\.\d+)?$/.test(t) ? Number(t) : NaN;
}

export const valorNoCampo = (v) => (v ? Number(v).toFixed(2).replace('.', ',') : '');

// "data:image/webp;base64,..." -> arquivo para o envio do comprovante.
export function arquivoDaFoto(dataUrl) {
  const [cabeca, base64] = dataUrl.split(',');
  const tipo = cabeca.match(/data:([^;]+)/)[1];
  const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  return new File([bytes], `nota.${tipo.split('/')[1]}`, { type: tipo });
}
