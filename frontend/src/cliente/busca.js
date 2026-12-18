// Busca do cardápio: ignora acentos e maiúsculas ("sansao" encontra "Sansão").
export const normalizar = (texto) =>
  (texto || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();

export function filtrarProdutos(produtos, { categoria = null, busca = '' } = {}) {
  const termo = normalizar(busca);
  return produtos.filter(p =>
    (!categoria || p.category_id === categoria) &&
    (!termo || normalizar(`${p.name} ${p.description || ''}`).includes(termo)));
}
