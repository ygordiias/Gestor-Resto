import { whatsappLink, whatsappMessage, nightLabel, isValidPhone } from './whatsapp';

const res = { name: 'Maria Souza', date: '2026-12-11', time: '00:00', people: 4, areaLabel: 'Área externa' };

test('mensagem começa com a saudação e traz nome, noite, horário, pessoas e ambiente na linha de baixo', () => {
  expect(whatsappMessage(res)).toBe(
    'Paz! Acabei de realizar uma reserva.\nMaria Souza, sexta, 11/12 às 00:00, 4 pessoas, Área externa.');
  expect(whatsappMessage({ ...res, people: 1 })).toContain('1 pessoa,');
});

test('link wa.me usa só os dígitos do número da loja e codifica o texto', () => {
  const link = whatsappLink('(16) 98888-7777', res);
  expect(link.startsWith('https://wa.me/16988887777?text=')).toBe(true);
  expect(decodeURIComponent(link.split('?text=')[1])).toBe(whatsappMessage(res));
});

test('sem número da loja não há link', () => {
  expect(whatsappLink('', res)).toBeNull();
  expect(whatsappLink(null, res)).toBeNull();
});

test('rótulo da noite', () => {
  expect(nightLabel('2026-12-09')).toBe('quarta, 09/12');
});

test('telefone com DDD: 10 a 13 dígitos', () => {
  expect(isValidPhone('(16) 99999-9999')).toBe(true);
  expect(isValidPhone('(16) 3333-4444')).toBe(true);
  expect(isValidPhone('+55 16 99999-9999')).toBe(true);
  expect(isValidPhone('99999-9999')).toBe(false);
  expect(isValidPhone('55 16 99999-99999')).toBe(false);
  expect(isValidPhone('')).toBe(false);
});
