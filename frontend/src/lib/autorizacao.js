// PIN de autorização: código do aparelho, pedido de criação do PIN e textos (backend/autorizacao.py).
const APARELHO_KEY = 'gestor-aparelho';
const OBRIGATORIO_KEY = 'gestor-pin-obrigatorio';
const EVENTO = 'gestor:criar-pin';

export const PIN_RE = /^[0-9]{4,6}$/;
export const soNumeros = (texto) => String(texto || '').replace(/\D/g, '').slice(0, 6);
export const ehAdmin = (user) => ['admin', 'superadmin'].includes(user?.role);
// Só com `false` explícito: um backend antigo não manda o campo.
export const semPin = (user) => ehAdmin(user) && user.has_pin === false;

let aparelhoSemStorage = null;
// Código aleatório deste navegador: serve só para contar os erros de PIN por aparelho.
export function codigoDoAparelho() {
  const novo = () => (globalThis.crypto?.randomUUID?.()
    || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}${Math.random().toString(36).slice(2)}`);
  try {
    let codigo = localStorage.getItem(APARELHO_KEY);
    if (!codigo) {
      codigo = novo();
      localStorage.setItem(APARELHO_KEY, codigo);
    }
    return codigo;
  } catch (_) {
    aparelhoSemStorage = aparelhoSemStorage || novo();
    return aparelhoSemStorage;
  }
}

// Depois do login de um admin sem PIN, a criação é obrigatória (vale até recarregar a página).
export function marcarPinObrigatorio(sim) {
  try {
    if (sim) sessionStorage.setItem(OBRIGATORIO_KEY, '1');
    else sessionStorage.removeItem(OBRIGATORIO_KEY);
  } catch (_) { /* sem storage */ }
}
export function pinObrigatorio() {
  try { return sessionStorage.getItem(OBRIGATORIO_KEY) === '1'; } catch (_) { return false; }
}

export const abrirCriarPin = () => window.dispatchEvent(new Event(EVENTO));
export function aoPedirCriarPin(fn) {
  window.addEventListener(EVENTO, fn);
  return () => window.removeEventListener(EVENTO, fn);
}
