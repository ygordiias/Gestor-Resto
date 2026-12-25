// Cupons e pontos: faixas, situação do cupom e conferência dos formulários do Gestor.
import { parseMoney } from './productForm';

export const FAIXAS = [
  [0, 50, 'Até 50 pontos'], [51, 100, '51 a 100 pontos'], [101, 200, '101 a 200 pontos'],
  [201, 300, '201 a 300 pontos'], [301, 400, '301 a 400 pontos'], [401, 500, '401 a 500 pontos'],
];

export const faixaDePontos = (pontos) => {
  const n = Number(pontos);
  if (!Number.isInteger(n) || n < 10) return null;
  return FAIXAS.find(([de, ate]) => n >= de && n <= ate)?.[2] || null;
};

export const hojeSaoPaulo = (agora = new Date()) =>
  new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit' })
    .format(agora);

const dia = (v) => String(v || '').slice(0, 10);
export const dataBR = (v) => dia(v).split('-').reverse().join('/');

export function situacaoCupom(cupom, hoje = hojeSaoPaulo()) {
  if (!cupom.ativo) return 'Desligado';
  if (dia(cupom.fim) && dia(cupom.fim) < hoje) return 'Vencido';
  if (cupom.limite_total != null && Number(cupom.usos || 0) >= cupom.limite_total) return 'Esgotado';
  if (dia(cupom.inicio) > hoje) return 'Agendado';
  return 'Valendo';
}

const inteiro = (v) => (/^\d+$/.test(String(v ?? '').trim()) ? Number(v) : NaN);

// Formulário -> { data } para a API ou { error } com a mensagem.
export function montarCupom(form) {
  const codigo = String(form.codigo || '').trim().toUpperCase();
  if (!/^[A-Z0-9]{3,20}$/.test(codigo)) return { error: 'Código: de 3 a 20 letras e números, sem espaço nem acento' };
  const titulo = String(form.titulo || '').trim();
  if (!titulo) return { error: 'Escreva o título do cupom, ex.: 10% na primeira compra' };
  const percentual = inteiro(form.percentual);
  if (!(percentual >= 1 && percentual <= 90)) return { error: 'Desconto: número inteiro de 1 a 90 por cento' };
  const minimo = parseMoney(form.minimo) ?? 0;
  if (!(minimo >= 0)) return { error: 'Pedido mínimo inválido, ex.: 50,00 (vazio = sem mínimo)' };
  const inicio = dia(form.inicio);
  const fim = dia(form.fim);
  if (!inicio || !fim) return { error: 'Informe o primeiro e o último dia do cupom' };
  if (fim < inicio) return { error: 'O último dia não pode ser antes do primeiro' };
  const semLimite = String(form.limite_total ?? '').trim() === '';
  const limite = semLimite ? null : inteiro(form.limite_total);
  if (!semLimite && !(limite >= 1)) return { error: 'Limite de usos: número inteiro, 1 ou mais (vazio = sem limite)' };
  return { data: { codigo, titulo, percentual, minimo, inicio, fim, limite_total: limite, ativo: !!form.ativo } };
}

export function montarRecompensa(form) {
  if (!form.product_id) return { error: 'Escolha o produto da recompensa' };
  const pontos = inteiro(form.pontos);
  if (!(pontos >= 10 && pontos <= 500)) return { error: 'Pontos: número inteiro de 10 a 500' };
  const dinheiro = parseMoney(form.dinheiro) ?? 0;
  if (!(dinheiro >= 0)) return { error: 'Valor em dinheiro inválido, ex.: 20,00 (vazio = grátis)' };
  return { data: { product_id: form.product_id, pontos, dinheiro, ativo: !!form.ativo } };
}

// A lista pode vir solta ou dentro de uma chave.
export const lista = (data, chave) => (Array.isArray(data) ? data : data?.[chave] || []);
