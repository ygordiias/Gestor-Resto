// Aparelho fixo (backend: aparelhos.py): o tablet só abre a tela do setor.

export const SETORES = [
  { value: 'kitchen', label: 'Cozinha', rota: '/kitchen' },
  { value: 'bar', label: 'Bar', rota: '/bar' },
  { value: 'grill', label: 'Churrasqueira', rota: '/grill' },
];

export const rotaDoSetor = (setor) => (SETORES.find((s) => s.value === setor) || {}).rota || '/login';

export const ehAparelho = (user) => !!user?.is_device;

// Só letras e números, em maiúsculas, com o traço no meio: "abcd efgh" -> "ABCD-EFGH".
export function formatarCodigo(texto) {
  const limpo = String(texto || '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 8);
  return limpo.length > 4 ? `${limpo.slice(0, 4)}-${limpo.slice(4)}` : limpo;
}

export const codigoCompleto = (texto) => formatarCodigo(texto).replace('-', '').length === 8;

// "há 3 min", "há 2 h", "há 5 dias"; null: "nunca".
export function haQuanto(iso, agora = Date.now()) {
  if (!iso) return 'nunca';
  const min = Math.max(0, Math.round((agora - new Date(iso).getTime()) / 60000));
  if (min < 1) return 'agora';
  if (min < 60) return `há ${min} min`;
  const h = Math.round(min / 60);
  if (h < 24) return `há ${h} h`;
  const d = Math.round(h / 24);
  return `há ${d} ${d === 1 ? 'dia' : 'dias'}`;
}
