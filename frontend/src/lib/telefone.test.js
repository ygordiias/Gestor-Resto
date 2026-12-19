import { formatarTelefone, MSG_INVALIDO, MSG_OBRIGATORIO, problemaTelefone, whatsappDoCliente } from './telefone';

test('máscara acompanha a digitação, no celular e no fixo', () => {
  const digitar = (teclas) => [...teclas].reduce((v, t) => formatarTelefone(v + t), '');
  expect(digitar('1')).toBe('(1');
  expect(digitar('16')).toBe('(16');
  expect(digitar('169')).toBe('(16) 9');
  expect(digitar('16999998888')).toBe('(16) 99999-8888');
  expect(digitar('169999988887')).toBe('(16) 99999-8888'); // dígito a mais não entra
  expect(digitar('1633712345')).toBe('(16) 3371-2345');
  expect(digitar('559991234567')).toBe('(55) 99912-3456'); // DDD 55 não é confundido com o país
});

test('apagar não trava nos parênteses', () => {
  expect(formatarTelefone('(16) ')).toBe('(16');
  expect(formatarTelefone('(1')).toBe('(1');
  expect(formatarTelefone('(')).toBe('');
  expect(formatarTelefone(undefined)).toBe('');
});

test('número colado com +55 perde o código do país', () => {
  expect(formatarTelefone('+55 16 99999-8888')).toBe('(16) 99999-8888');
  expect(formatarTelefone('551633712345')).toBe('(16) 3371-2345');
});

test('só celular ou fixo com DDD que existe', () => {
  for (const ok of ['(16) 99999-8888', '(16) 3371-2345', '+5516999998888']) expect(problemaTelefone(ok)).toBeNull();
  for (const vazio of ['', ' ', null]) expect(problemaTelefone(vazio)).toBe(MSG_OBRIGATORIO);
  for (const ruim of ['99999-8888', '(20) 99999-8888', '(16) 88888-8888', '(16) 9999-8888', '0800 123 4567']) {
    expect(problemaTelefone(ruim)).toBe(MSG_INVALIDO);
  }
});

test('link do WhatsApp com 55 e o código do pedido; sem número válido, sem link', () => {
  const link = whatsappDoCliente({ customer_phone: '16999998888', customer_name: 'Ana Souza', order_code: 'EM-0007' });
  expect(link).toMatch(/^https:\/\/wa\.me\/5516999998888\?text=/);
  expect(decodeURIComponent(link.split('text=')[1])).toBe('Olá, Ana! É sobre o seu pedido EM-0007.');
  expect(whatsappDoCliente({ customer_phone: '08001234567' })).toBeNull();
  expect(whatsappDoCliente({})).toBeNull();
  expect(whatsappDoCliente(null)).toBeNull();
});
