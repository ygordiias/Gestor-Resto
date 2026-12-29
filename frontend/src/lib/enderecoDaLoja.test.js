// Domínio do cliente (emausburguer.com.br) x domínio da equipe (gestorresto.com.br).
import { siteTrackingLink } from './siteOrderLink';

const fs = require('fs');
const path = require('path');
const { paginas } = require('../../plugins/html-da-loja');

const prontas = paginas(fs.readFileSync(path.join(__dirname, '../../public/index.html'), 'utf8'));

// Roda o script que está de fato no HTML publicado, com um endereço falso no lugar da página.
function abrir(url, pagina = 'index.html') {
  const script = prontas[pagina].match(/<head><script>([\s\S]*?)<\/script>/)[1];
  const { hostname, pathname, search, hash } = new URL(url);
  const janela = { location: { hostname, pathname, search, hash, replace: jest.fn() } };
  // eslint-disable-next-line no-new-func
  new Function('window', script)(janela);
  const [ida] = janela.location.replace.mock.calls;
  expect(Boolean(janela.__trocandoDePagina)).toBe(Boolean(ida));
  return ida ? ida[0] : null;
}

test.each(['/', '/login', '/dashboard', '/kds/kitchen', '/pedirx', '/qualquer/coisa'])('emausburguer.com.br%s vai para /pedir', (rota) => {
  expect(abrir(`https://emausburguer.com.br${rota}`)).toBe('/pedir');
  expect(abrir(`https://www.emausburguer.com.br${rota}`)).toBe('https://emausburguer.com.br/pedir');
});

test('www vai para o domínio sem www sem perder o pedido nem a campanha', () => {
  for (const pagina of ['index.html', 'pedir/index.html']) {
    expect(abrir('https://www.emausburguer.com.br/pedir/acompanhar/abc?x=1#y', pagina)).toBe('https://emausburguer.com.br/pedir/acompanhar/abc?x=1#y');
  }
  expect(abrir('https://emausburguer.com.br/?utm_source=ig')).toBe('/pedir?utm_source=ig');
});

test('no domínio do cliente, a loja, a carta e as reservas abrem; link antigo /cliente vai para /pedir', () => {
  for (const rota of ['/pedir/', '/pedir/acompanhar/abc', '/carta/ABC', '/reservar', '/privacidade']) expect(abrir(`https://emausburguer.com.br${rota}`)).toBeNull();
  expect(abrir('https://emausburguer.com.br/cliente/acompanhar/abc?x=1')).toBe('/pedir/acompanhar/abc?x=1');
});

test('gestorresto.com.br continua igual', () => {
  for (const rota of ['/', '/login', '/dashboard', '/kds/kitchen', '/cliente/x', '/carta/ABC', '/pedir/acompanhar/abc']) {
    expect(abrir(`https://gestorresto.com.br${rota}`)).toBeNull();
  }
});

test('"/pedir" que recebeu o HTML do Gestor vai para "/pedir/"; com o HTML certo fica, sem laço', () => {
  for (const site of ['https://gestorresto.com.br', 'https://emausburguer.com.br']) {
    expect(abrir(`${site}/pedir?a=1`)).toBe('/pedir/?a=1');
    expect(abrir(`${site}/pedir/`)).toBeNull();
    expect(abrir(`${site}/pedir`, 'pedir/index.html')).toBeNull();
  }
});

test('link do pedido copiado pela equipe sai no domínio do cliente', () => {
  expect(siteTrackingLink({ origin: 'web', tracking_token: 'abc' })).toBe('https://emausburguer.com.br/pedir/acompanhar/abc');
});
