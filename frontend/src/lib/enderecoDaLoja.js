// Endereço público da loja, num lugar só: links do pedido, prévia do link e rotas do cliente.
// CommonJS porque o build (plugins/html-da-loja) também lê este arquivo.
//
// No domínio do cliente a loja fica na raiz ("/", "/acompanhar/..."). No da equipe, em "/pedir".
// REACT_APP_LOJA_URL (opcional, no build) muda só os links. Pode ter caminho: https://site/pedir.
const DOMINIO_DO_CLIENTE = 'emausburguer.com.br';
const URL_DA_LOJA = (process.env.REACT_APP_LOJA_URL || `https://${DOMINIO_DO_CLIENTE}`).replace(/\/+$/, '');

// "npm run build:loja": site estático só do cliente. Vale em qualquer host, inclusive o .onrender.com.
const SITE_SO_DA_LOJA = process.env.REACT_APP_SITE_DA_LOJA === '1';

const lojaNaRaiz = (host = window.location.hostname) => SITE_SO_DA_LOJA
  || host === DOMINIO_DO_CLIENTE || host === `www.${DOMINIO_DO_CLIENTE}`;

module.exports = { DOMINIO_DO_CLIENTE, URL_DA_LOJA, SITE_SO_DA_LOJA, lojaNaRaiz };
