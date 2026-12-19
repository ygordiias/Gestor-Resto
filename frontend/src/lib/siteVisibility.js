// O que aparece na loja online. A conta é do servidor (GET /products/site-visibility);
// aqui só o texto para a tela e o filtro.

export const aparece = (visibility, id) => visibility?.[id]?.visible === true;

export const filtrarNaLoja = (products, visibility, soNaLoja) => (
  soNaLoja && visibility ? products.filter(p => aparece(visibility, p.id)) : products);

// Adicional nunca aparece sozinho: a chave não muda nada.
export const ehAdicional = info => ['adicional', 'categoria_adicionais'].includes(info?.reason);

export function textoDaLoja(info) {
  if (!info) return '';
  if (info.visible) return 'Aparece na loja online';
  switch (info.reason) {
    case 'adicional': {
      const nomes = info.used_in || [];
      const resto = nomes.length > 2 ? ` e mais ${nomes.length - 2}` : '';
      return `Só dentro do lanche (escolha de ${nomes.slice(0, 2).join(', ')}${resto})`;
    }
    case 'categoria_adicionais': return 'Só dentro do lanche (categoria de adicionais)';
    case 'desligado': return 'Fora da loja online';
    case 'indisponivel': return 'Fora da loja: produto indisponível';
    case 'sem_opcao': return 'Fora da loja: escolha obrigatória sem opção disponível';
    default: return 'Fora da loja online';
  }
}
