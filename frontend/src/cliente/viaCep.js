// Endereço pelo ViaCEP (público, direto do navegador): por rua, em São Carlos/SP, ou por CEP.
// Só o texto da rua ou o CEP vai para lá. Se falhar, quem chama segue com o preenchimento à mão.
import { semAcento } from './bairros';

export const CIDADE = 'São Carlos';
const BASE = 'https://viacep.com.br/ws';
const ESPERA_MS = 6000;
const MAXIMO = 20;
const TIPO = /^(rua|r|avenida|av|aven|alameda|al|travessa|trav|tv|praca|pca|rodovia|rod|estrada|estr)\b\.?\s*/;
const TIPO_INTEIRO = { r: 'rua', av: 'avenida', aven: 'avenida', al: 'alameda', trav: 'travessa', tv: 'travessa', pca: 'praca', rod: 'rodovia', estr: 'estrada' };
// Nos Correios as datas vêm por extenso: "Rua Quinze de Novembro".
const DATAS = { 1: 'primeiro', 7: 'sete', 9: 'nove', 13: 'treze', 15: 'quinze', xv: 'quinze', 28: 'vinte e oito' };

const cache = new Map();
export const limparCache = () => cache.clear();

async function pedir(caminho) {
  if (cache.has(caminho)) return cache.get(caminho);
  const parar = new AbortController();
  const relogio = setTimeout(() => parar.abort(), ESPERA_MS);
  try {
    const res = await fetch(`${BASE}/${caminho}/json/`, { signal: parar.signal });
    if (!res.ok) throw new Error(`ViaCEP ${res.status}`);
    const dados = await res.json();
    cache.set(caminho, dados);
    return dados;
  } finally {
    clearTimeout(relogio);
  }
}

const endereco = (d) => ({
  cep: d.cep || '', rua: d.logradouro || '', bairro: d.bairro || '', trecho: d.complemento || '', cidade: d.localidade || '', uf: d.uf || '',
});

export const soCep = (texto) => (/^\s*\d{5}[-\s.]?\d{0,3}\s*$/.test(texto || '') ? texto.replace(/\D/g, '') : '');
export const formatarCep = (texto) => {
  const d = String(texto || '').replace(/\D/g, '').slice(0, 8);
  return d.length > 5 ? `${d.slice(0, 5)}-${d.slice(5)}` : d;
};

// "Rua Episcopal, 1200" -> { rua: 'Rua Episcopal', numero: '1200' }. Sem vírgula, só com nome antes ("Rua 7" fica inteira).
export function separarNumero(texto) {
  const t = String(texto || '').trim();
  const m = /^(.+?)\s*,\s*(\d+\s?[a-z]?|s\/?n)$/i.exec(t) || /^(\S+\s+\S*[a-zà-ú]{3,}.*?)\s+(\d+[a-z]?)$/i.exec(t);
  return m ? { rua: m[1].trim(), numero: m[2].trim() } : { rua: t, numero: '' };
}

// { tipo: 'rua ', nome: 'episcopal' }, ou null com menos de 3 letras de nome.
export function termoDaRua(texto) {
  const t = semAcento(separarNumero(texto).rua).replace(/[^a-z0-9.\s]/g, ' ').replace(/\s+/g, ' ').trim();
  const m = TIPO.exec(t);
  const nome = (m ? t.slice(m[0].length) : t).replace(/\./g, ' ').replace(/^(\d+|xv)(?= de\b)/, (n) => DATAS[n] || n).trim();
  if (nome.replace(/[^a-z]/g, '').length < 3) return null;
  return { tipo: m ? `${TIPO_INTEIRO[m[1]] || m[1]} ` : '', nome };
}

export async function buscarRua(texto) {
  const termo = termoDaRua(texto);
  if (!termo) return [];
  const buscar = (q) => pedir(`SP/${encodeURIComponent(CIDADE)}/${encodeURIComponent(q)}`);
  let dados = await buscar(termo.tipo + termo.nome);
  if (termo.tipo && !dados.length) dados = await buscar(termo.nome); // "Rua São Carlos" que é avenida
  const vistos = new Set();
  const comeca = (e) => (semAcento(e.rua).replace(TIPO, '').startsWith(termo.nome) ? 0 : 1);
  return dados.filter((d) => d.logradouro && !d.unidade).map(endereco)
    .filter((e) => !vistos.has(e.cep) && vistos.add(e.cep))
    .sort((a, b) => comeca(a) - comeca(b)).slice(0, MAXIMO);
}

// Endereço do CEP, ou null se ele não existe.
export async function buscarCep(cep) {
  const dados = await pedir(cep);
  return dados.erro ? null : endereco(dados);
}
