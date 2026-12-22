// Usuário curto (ex.: ana.emaus): mesma regra do backend (backend/contas.py).
export const SUFIXO = 'emaus';
const RE = /^[a-z0-9]+(\.[a-z0-9]+)*$/;

export const semAcento = (texto) => String(texto || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '');

export const chaveUsuario = (texto) => semAcento(texto).trim().toLowerCase();

export function usuarioValido(valor) {
  const nome = chaveUsuario(valor);
  return nome.length >= 3 && nome.length <= 40 && RE.test(nome);
}

// Primeiro nome + .emaus; repetido: ana2.emaus, ana3.emaus…
export function sugerirUsuario(nome, ocupados = []) {
  const partes = chaveUsuario(nome).match(/[a-z0-9]+/g) || [];
  let base = (partes[0] || 'usuario').slice(0, 40 - SUFIXO.length - 4);
  if (base.length < 2) base = `${base}usuario`.slice(0, 7);
  const usados = new Set(ocupados.filter(Boolean).map(chaveUsuario));
  let candidato = `${base}.${SUFIXO}`;
  for (let n = 2; usados.has(candidato); n += 1) candidato = `${base}${n}.${SUFIXO}`;
  return candidato;
}
