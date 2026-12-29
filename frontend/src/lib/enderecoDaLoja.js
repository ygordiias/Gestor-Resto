// Endereço público da loja, num lugar só: links do pedido, prévia do link e troca de domínio.
// CommonJS porque o build (plugins/html-da-loja) também lê este arquivo.
//
// DOMINIO_DO_CLIENTE: nele (e no www) só existe a loja; as rotas do Gestor vão para /pedir.
// REACT_APP_LOJA_URL (opcional, no build): muda só a URL dos links, sem mexer no domínio acima.
const DOMINIO_DO_CLIENTE = 'emausburguer.com.br';
const URL_DA_LOJA = (process.env.REACT_APP_LOJA_URL || `https://${DOMINIO_DO_CLIENTE}`).replace(/\/+$/, '');

module.exports = { DOMINIO_DO_CLIENTE, URL_DA_LOJA };
