# Design aprovado: Loja online EMAÚS

Aprovado por Ygor Dias em 10/12/2026. Origem: design "Loja online EMAÚS · layout" (Claude Design).

Os arquivos em `telas/` são o desenho de referência (HTML de protótipo, não é código de produção).
Textos entre colchetes, como [PREÇO] e [SALDO], são lugares que devem vir do cadastro do Gestor.

## Telas
- Main.dc.html: início no celular (cardápio, destaques em carrossel, Entrega/Retirar, busca, categorias, cards com a referência bíblica de cada lanche, botão fixo "Ver sacola")
- InicioB.dc.html: variação do início
- Produto.dc.html: lanche/combo com escolhas obrigatórias (carne, refrigerante), adicionais, observação para a cozinha, quantidade
- Sacola.dc.html: itens, batata 100 g de cortesia, celular (WhatsApp) com código de confirmação, nome, endereço, pagamento na entrega (Pix, cartão, dinheiro com troco), cupom, totais, pontos que o pedido rende
- Acompanhar.dc.html: número do pedido e etapas (Recebido, Em preparo, Saiu para entrega, Entregue), botão do WhatsApp
- Pontos.dc.html: saldo, como funciona, recompensas para trocar, histórico
- Resgate.dc.html: código do resgate para mostrar no balcão
- CaixaPontos.dc.html: tela interna do caixa para dar baixa no resgate / somar pontos pelo celular
- Desktop.dc.html e DesktopProduto.dc.html: versão de computador

## Identidade
- Cor de destaque #C2410C, fundo #FFFAF5, texto #1D1B19, bordas #EADFD3, apoio #FFE3D6
- Fontes: Bricolage Grotesque (títulos) e Inter (texto)
- Tom: "Paz do Senhor!", cordial; bebidas 0% álcool
- Status sempre escritos, não só em cor (há usuários daltônicos)

## Regras de negócio que o design já mostra
- Batata 100 g de cortesia em todo pedido direto (site/WhatsApp); não vale para iFood/99
- 1 ponto a cada R$ 1 em pedido direto; pontos entram quando o pedido é entregue; iFood/99 não somam
- No salão/balcão, o cliente informa o celular no caixa para somar pontos
- Resgate gera um código que o caixa confere no balcão
