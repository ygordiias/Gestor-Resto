// Regras de cupom e pontos mostradas no site. O servidor confere e calcula tudo de novo no pedido.
const centavos = (v) => Math.round(Number(v || 0) * 100);

export const DESLIGADA = { cupons_ativo: false, pontos_ativo: false, pontos_por_real: 1, cupons: [], recompensas: [] };

// Resposta de /public/fidelidade; qualquer coisa fora do combinado vira "desligado".
export function lerFidelidade(dados) {
  if (!dados || typeof dados !== 'object') return DESLIGADA;
  return {
    cupons_ativo: dados.cupons_ativo === true,
    pontos_ativo: dados.pontos_ativo === true,
    pontos_por_real: Number(dados.pontos_por_real) > 0 ? Number(dados.pontos_por_real) : 1,
    cupons: dados.cupons_ativo === true && Array.isArray(dados.cupons) ? dados.cupons : [],
    recompensas: dados.pontos_ativo === true && Array.isArray(dados.recompensas) ? dados.recompensas : [],
  };
}

const emPromocao = (item) => Number(item.product?.original_price || 0) > Number(item.product?.price || 0);

// Desconto em centavos por UNIDADE, meio centavo para cima, como as promoções do servidor (promotions.py):
// vale para o item com os acréscimos (fidelidade.py); produto que já está em promoção não acumula.
export function descontoDoCupom(cart, percentual) {
  const menos = (preco) => {
    const base = centavos(preco);
    const valor = Math.floor((base * percentual + 50) / 100);
    return valor > 0 && valor < base ? valor : 0;
  };
  const total = (cart || []).reduce((soma, item) => {
    const lanche = emPromocao(item) ? 0 : menos(item.price);
    // A bebida do combo é item próprio no pedido; com desconto do combo, já está em promoção.
    const c = item.combo;
    const bebida = !c || c.on_promo || centavos(c.price) < centavos(c.menu_price) ? 0 : menos(c.price);
    return soma + (lanche + bebida) * item.quantity;
  }, 0);
  return total / 100;
}

export const faltaParaCupom = (cupom, subtotal) => Math.max(0, centavos(cupom?.minimo) - centavos(subtotal)) / 100;

// Pontos do pedido: sem a taxa de entrega, arredondado para baixo.
export const pontosDoPedido = (produtos, porReal) => Math.max(0, Math.floor((centavos(produtos) * porReal) / 100));

export const FAIXAS = [
  { ate: 50, nome: 'Até 50 pontos' }, { ate: 100, nome: '51 a 100 pontos' }, { ate: 200, nome: '101 a 200 pontos' },
  { ate: 300, nome: '201 a 300 pontos' }, { ate: 400, nome: '301 a 400 pontos' }, { ate: 500, nome: '401 a 500 pontos' },
];
export const MAXIMO_PONTOS = 500;

// Só as faixas que têm alguma troca, cada uma da mais barata para a mais cara.
export function porFaixa(recompensas) {
  const ordenadas = [...(recompensas || [])].sort((a, b) => a.pontos - b.pontos || a.dinheiro - b.dinheiro);
  return FAIXAS.map((f, i) => ({
    ...f, itens: ordenadas.filter(r => r.pontos <= f.ate && r.pontos > (FAIXAS[i - 1]?.ate || 0)),
  })).filter(f => f.itens.length);
}

export const proximaTroca = (recompensas, saldo) =>
  [...(recompensas || [])].sort((a, b) => a.pontos - b.pontos).find(r => r.pontos > saldo) || null;

// "R$ 20,00" sem quebrar entre o R$ e o número, no meio de uma frase.
export const juntinho = (dinheiro) => dinheiro.replace(' ', '\u00a0');

export const PIN_OK = /^\d{6}$/;
export const soPin = (texto) => String(texto || '').replace(/\D/g, '').slice(0, 6);

// "2027-01-15" -> "15/01/2027" (sem passar por fuso).
export function dataCurta(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
  return m ? `${m[3]}/${m[2]}/${m[1]}` : '';
}
