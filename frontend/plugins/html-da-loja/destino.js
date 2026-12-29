// Vai inteira para dentro do HTML (toString) e roda antes de tudo: só ES5 e nada de fora da função.
// Devolve para onde a página deve ir com navegação completa, ou null para ficar onde está.
function destino(local, dominio, htmlDoGestor) {
  var resto = local.search + local.hash;
  if (local.hostname === 'www.' + dominio) return 'https://' + dominio + local.pathname + resto;
  // Sem a regra do Render, "/pedir" recebe o HTML do Gestor; "/pedir/" recebe o arquivo certo.
  // No domínio do cliente não: lá o app tira o "/pedir" do endereço.
  if (htmlDoGestor && local.hostname !== dominio && local.pathname === '/pedir') return '/pedir/' + resto;
  return null;
}

module.exports = destino;
