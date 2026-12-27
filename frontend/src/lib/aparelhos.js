// Aparelho fixo (backend: aparelhos.py): só abre as telas do setor, cada uma em
// um endereço fixo. A Cozinha tem duas: um computador com duas janelas.

const TELA_COZINHA = { nome: 'Cozinha', rota: '/kds/kitchen' };
const TELA_GRILL = { nome: 'Churrasqueira', rota: '/kds/grill' };
const TELA_BAR = { nome: 'Bar', rota: '/kds/bar' };

export const SETORES = [
  { value: 'kitchen', label: 'Cozinha', telas: [TELA_COZINHA, TELA_GRILL] },
  { value: 'bar', label: 'Bar', telas: [TELA_BAR] },
  { value: 'grill', label: 'Churrasqueira', telas: [TELA_GRILL] },
];

export const telasDoSetor = (setor) => (SETORES.find((s) => s.value === setor) || {}).telas || [];

// Endereço que o aparelho abre. `pedida`: a tela em que ele estava; se não for
// do setor (ou não vier), abre a primeira do setor.
export function rotaDoSetor(setor, pedida) {
  const rotas = telasDoSetor(setor).map((t) => t.rota);
  return rotas.includes(pedida) ? pedida : rotas[0] || '/login';
}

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
