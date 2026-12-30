import { chaveDaNota, lerValor, pareceNota } from './notaCompra';

const CHAVE = '35260537866791000147650020000717961837664556';

test('reconhece o QR da nota e a chave digitada', () => {
  expect(pareceNota(`https://www.nfce.fazenda.sp.gov.br/qrcode?p=${CHAVE}|3|1`)).toBe(true);
  expect(pareceNota(`https://www.nfce.fazenda.sp.gov.br/qrcode?p=${CHAVE}%7C3%7C1`)).toBe(true);
  expect(chaveDaNota('3526 0537 8667 9100 0147 6500 2000 0717 9618 3766 4556')).toBe(CHAVE);
  expect(chaveDaNota(`https://x.br/qrcode?p=${CHAVE}|3|1`)).toBe(CHAVE);
});

test('ignora Pix, código de barras de produto e outros links', () => {
  ['00020126580014br.gov.bcb.pix0136abc', '7891000100103', 'https://gestorresto.com.br/pedir', ''].forEach((t) => {
    expect(pareceNota(t)).toBe(false);
  });
});

test('lê valor no jeito brasileiro', () => {
  expect(lerValor('1.234,56')).toBe(1234.56);
  expect(lerValor('300')).toBe(300);
  expect(lerValor('R$ 89,9')).toBe(89.9);
  expect(lerValor('89.90')).toBe(89.9);
  expect(lerValor('1.234')).toBe(1234);
  expect(lerValor('abc')).toBeNaN();
});
