// Endereço da loja online (decisão 0001): /pedir. O antigo /cliente redireciona para cá.
export const LOJA = '/pedir';
export const ANTIGA = '/cliente';

export const loja = (caminho = '') => `${LOJA}${caminho}`;

// /cliente/acompanhar/x?y=1 -> /pedir/acompanhar/x?y=1 (links antigos continuam valendo).
export function caminhoNovo(pathname = '', search = '', hash = '') {
  const resto = pathname.startsWith(ANTIGA) ? pathname.slice(ANTIGA.length) : '';
  return `${LOJA}${resto}${search}${hash}`;
}
