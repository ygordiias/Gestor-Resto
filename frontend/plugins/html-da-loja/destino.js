// Vai inteira para dentro do HTML (toString) e roda antes de tudo: só ES5 e nada de fora da função.
// Devolve para onde a página deve ir com navegação completa, ou null para ficar onde está.
// A troca pelo React não serve: o iPhone ficaria com o HTML do Gestor.
function destino(local, dominio, htmlDoGestor) {
  var caminho = local.pathname;
  var resto = local.search + local.hash;
  var www = local.hostname === 'www.' + dominio;
  if (www || local.hostname === dominio) {
    var novo = caminho + resto;
    if (/^\/cliente(\/|$)/i.test(caminho)) novo = '/pedir' + caminho.slice('/cliente'.length) + resto;
    else if (caminho === '/') novo = '/pedir' + resto;
    // Páginas do cliente que não são a loja continuam abrindo: carta do QR, reservas e privacidade.
    else if (!/^\/(pedir|carta|reservar|privacidade)(\/|$)/i.test(caminho)) novo = '/pedir';
    if (www) return 'https://' + dominio + novo;
    if (novo !== caminho + resto) return novo;
  }
  // Sem a regra do Render, "/pedir" recebe o HTML do Gestor; "/pedir/" recebe o arquivo certo.
  if (htmlDoGestor && caminho === '/pedir') return '/pedir/' + resto;
  return null;
}

module.exports = destino;
