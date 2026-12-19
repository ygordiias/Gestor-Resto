// Links dos últimos pedidos feitos neste aparelho (localStorage), para o cartão "Seu pedido em
// andamento". Só o código secreto do link, o número e o horário: nada de nome, telefone ou endereço.
// O servidor continua abrindo pedido só pelo link secreto.
const CHAVE = 'emaus.pedidos.v1';
export const MAX_PEDIDOS = 3;
const HORA = 60 * 60 * 1000;
export const SOME_EM_MS = 24 * HORA;             // qualquer pedido
export const SOME_DEPOIS_DO_FIM_MS = 2 * HORA;   // entregue ou cancelado

const valido = (p, agora) => typeof p?.token === 'string' && p.token && Number.isFinite(p.em)
  && agora - p.em < SOME_EM_MS && !(p.fim && agora - p.fim >= SOME_DEPOIS_DO_FIM_MS);

export function lerPedidos(agora = Date.now()) {
  try {
    const lista = JSON.parse(window.localStorage.getItem(CHAVE) || '[]');
    return (Array.isArray(lista) ? lista : []).filter(p => valido(p, agora)).slice(0, MAX_PEDIDOS);
  } catch (_) {
    return []; // modo privado ou valor estragado: segue sem o cartão
  }
}

function gravar(lista) {
  try { window.localStorage.setItem(CHAVE, JSON.stringify(lista.slice(0, MAX_PEDIDOS))); } catch (_) { /* sem armazenamento */ }
}

export function guardarPedido({ token, codigo }, agora = Date.now()) {
  if (!token) return;
  gravar([{ token, codigo: codigo || '', em: agora }, ...lerPedidos(agora).filter(p => p.token !== token)]);
}

// Primeira vez que o pedido apareceu entregue/cancelado (o servidor diz a hora quando sabe).
export function marcarFim(token, fim) {
  const lista = lerPedidos();
  if (!lista.some(p => p.token === token && !p.fim)) return;
  gravar(lista.map(p => (p.token === token ? { ...p, fim } : p)));
}

export const tirarPedido = (token) => gravar(lerPedidos().filter(p => p.token !== token));

export function esquecerPedidos() {
  try { window.localStorage.removeItem(CHAVE); } catch (_) { /* nada a apagar */ }
}
