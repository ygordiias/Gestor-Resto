// Endereço da loja online (decisão 0001): "/" no domínio do cliente, "/pedir" no da equipe.
import { lojaNaRaiz } from '../lib/enderecoDaLoja';

export const loja = (caminho = '') => (lojaNaRaiz() ? caminho || '/' : `/pedir${caminho}`);

export const naLoja = (pathname = window.location.pathname) => lojaNaRaiz() || /^\/pedir(\/|$)/.test(pathname);

// Links antigos continuam valendo: /cliente/acompanhar/x?y=1 (e /pedir/..., no domínio do cliente)
// vão para o mesmo lugar no endereço de hoje.
export function caminhoNovo(pathname = '', search = '', hash = '') {
  return `${loja(pathname.replace(/^\/(cliente|pedir)(?=\/|$)/, ''))}${search}${hash}`;
}
