// Sessão da conta de pontos neste aparelho: só o token do servidor (nem telefone, nem PIN, nem saldo).
const CHAVE = 'emaus.pontos.v1';

export function lerSessao() {
  try { return window.localStorage.getItem(CHAVE) || null; } catch (_) { return null; }
}
export function guardarSessao(token) {
  try { window.localStorage.setItem(CHAVE, token); } catch (_) { /* sem armazenamento: vale até fechar a página */ }
}
export function apagarSessao() {
  try { window.localStorage.removeItem(CHAVE); } catch (_) { /* nada a apagar */ }
}
