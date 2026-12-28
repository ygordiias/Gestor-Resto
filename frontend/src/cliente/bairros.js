// Casa o bairro do CEP com os bairros de entrega: sem acento, sem caixa e com as abreviações abertas
// ("Jd." = "Jardim", "Vl." = "Vila", "Pq." = "Parque", "II" = "2").
const ABREVIADO = {
  jd: 'jardim', jrd: 'jardim', jard: 'jardim', vl: 'vila', pq: 'parque', pque: 'parque', parq: 'parque', res: 'residencial',
  resid: 'residencial', cj: 'conjunto', conj: 'conjunto', hab: 'habitacional', cond: 'condominio', lot: 'loteamento',
  nuc: 'nucleo', ch: 'chacara', chac: 'chacara', cid: 'cidade', sta: 'santa', sto: 'santo', s: 'sao', n: 'nossa', sra: 'senhora',
  dep: 'deputado', mons: 'monsenhor', dr: 'doutor', prof: 'professor',
  i: '1', ii: '2', iii: '3', iv: '4', v: '5',
};
const TIPOS = new Set(['jardim', 'vila', 'parque', 'residencial', 'conjunto', 'habitacional', 'condominio', 'loteamento',
  'nucleo', 'chacara', 'recreio', 'portal', 'social', 'municipal']);

export const semAcento = (t) => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

export function chaveDoBairro(nome) {
  return semAcento(nome).replace(/[^a-z0-9]+/g, ' ').trim().split(' ').map((p) => ABREVIADO[p] || p).join(' ');
}

const semTipo = (chave) => {
  const p = chave.split(' ');
  while (p.length > 1 && TIPOS.has(p[0])) p.shift();
  return p.join(' ');
};

// "Arnon de Mello (São Carlos V)" vale pelo nome inteiro, pelo de fora e pelo de dentro dos parênteses.
function chaves(nome) {
  const fora = String(nome || '').replace(/\([^)]*\)/g, ' ');
  const dentro = [...String(nome || '').matchAll(/\(([^)]*)\)/g)].map((m) => m[1]);
  return [...new Set([nome, fora, ...dentro].map(chaveDoBairro).filter(Boolean))];
}

// { zona, duvida }: zona = o bairro de entrega certo; duvida = há mais de um parecido, o cliente escolhe.
// "Jardim Paulista" nunca vira "Vila Paulista": sem o tipo só vale quando um dos dois nomes não tem tipo.
export function acharBairro(nome, zonas) {
  const lista = (zonas || []).map((zona) => ({ zona, chaves: chaves(zona.name) }));
  const inteira = chaveDoBairro(nome);
  if (!inteira) return { zona: null, duvida: false };
  const minhas = chaves(nome);
  const regras = [
    (z) => z.chaves[0] === inteira,
    (z) => z.chaves.some((c) => minhas.includes(c)),
    (z) => z.chaves.some((c) => minhas.some((m) => semTipo(c) === semTipo(m) && (c === semTipo(c) || m === semTipo(m)))),
  ];
  for (const regra of regras) {
    const achados = lista.filter(regra);
    if (achados.length) return { zona: achados.length === 1 ? achados[0].zona : null, duvida: achados.length > 1 };
  }
  return { zona: null, duvida: false };
}
