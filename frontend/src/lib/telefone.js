// Telefone brasileiro: máscara, validação e link do WhatsApp (mesmas regras de backend/telefone.py).

const DDDS = new Set(('11 12 13 14 15 16 17 18 19 21 22 24 27 28 31 32 33 34 35 37 38 41 42 43 44 45 46 47 48 49 '
  + '51 53 54 55 61 62 63 64 65 66 67 68 69 71 73 74 75 77 79 81 82 83 84 85 86 87 88 89 91 92 93 94 95 96 97 98 99').split(' '));
// Celular: 9 dígitos começando com 9. Fixo: 8 dígitos começando de 2 a 5.
const NUMERO = /^(9\d{8}|[2-5]\d{7})$/;

export const MSG_OBRIGATORIO = 'Informe seu WhatsApp ou telefone com DDD, ex.: (16) 99999-9999';
export const MSG_INVALIDO = 'Confira o telefone: use o DDD e o número, ex.: (16) 99999-9999';

// Só os dígitos, com DDD. Tira o 55 de número colado ou preenchido pelo aparelho ("+55 16 ...");
// valor que começa com "(" já veio da máscara: ali 55 é o DDD.
function digitos(valor) {
  const texto = String(valor ?? '').trim();
  const d = texto.replace(/\D/g, '');
  return (d.length === 12 || d.length === 13) && d.startsWith('55') && !texto.startsWith('(') ? d.slice(2) : d;
}

// Máscara enquanto digita: "(16) 99999-9999" ou, no fixo, "(16) 3333-4444".
export function formatarTelefone(valor) {
  const d = digitos(valor).slice(0, 11);
  if (d.length <= 2) return d && `(${d}`;
  const numero = d.slice(2);
  const corte = numero.startsWith('9') || numero.length > 8 ? 5 : 4;
  return `(${d.slice(0, 2)}) ${numero.slice(0, corte)}${numero.length > corte ? `-${numero.slice(corte)}` : ''}`;
}

export function telefoneValido(valor) {
  const d = digitos(valor);
  return DDDS.has(d.slice(0, 2)) && NUMERO.test(d.slice(2));
}

// Mensagem para o cliente, ou null se está certo.
export function problemaTelefone(valor) {
  if (!digitos(valor)) return MSG_OBRIGATORIO;
  return telefoneValido(valor) ? null : MSG_INVALIDO;
}

// wa.me do cliente, com o começo da conversa pronto; null se o número não serve (ex.: 0800 do iFood).
export function whatsappDoCliente(order) {
  if (!telefoneValido(order?.customer_phone)) return null;
  const nome = (order.customer_name || '').trim().split(/\s+/)[0];
  const codigo = order.order_code ? ` ${order.order_code}` : '';
  const texto = `Olá${nome ? `, ${nome}` : ''}! É sobre o seu pedido${codigo}.`;
  return `https://wa.me/55${digitos(order.customer_phone)}?text=${encodeURIComponent(texto)}`;
}
