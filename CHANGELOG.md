# Changelog

Mudanças do Gestor Restô, da mais recente para a mais antiga. Montado a partir do histórico do git da `main`. Commits automáticos da plataforma de desenvolvimento usada no início (mensagens "auto-commit" e "Auto-generated changes") foram agrupados por período.

## [Não lançado]

### Adicionado (histórico de pedidos)
- Tela Histórico de pedidos, para caixa e gerente: todos os pedidos fechados (site, salão, 99, iFood e NostFood), com filtro por data, tipo e origem. Abre em hoje e ontem.
- Busca por código (EM-0011), nome, telefone ou rua, em todos os dias.
- Ao abrir o pedido: endereço completo, Google Maps, ligar, WhatsApp, itens, pagamento, quem marcou a saída e quem fechou, com horários. Só consulta.
- Reimprimir comanda e etiqueta de entrega.

### Corrigido (fechamento de pedidos)
- Pedido que outro caixa já fechou mostra "Já fechado por Carla às 21:43", inclusive quando os dois clicam juntos.
- Dois caixas confirmando juntos a volta do motoboy, ou finalizando o mesmo pedido de aplicativo, baixavam o estoque em dobro.
- Fechar o pedido agora entrega os itens. Antes o item podia ficar "em preparo" para sempre (EM-0011).
- No Caixa e no painel Entregas, o código EM-0011 é o número grande do card.

### Adicionado (bot: modo alta demanda)
- Bot EMAÚS › Modo alta demanda: em dia cheio, "tá demorando" e "não chegou" recebem o status real do pedido com texto pronto, em vez de calar o bot. Cancelamento, alergia, item errado ou faltando seguem para a equipe.
- O bot avisa quando o pedido sai para entrega, se prometeu avisar.
- Pedido com 90 min ou mais, terceira pergunta, entregue ou cancelado: a equipe é chamada.
- "Cadê meu pedido?" acha também pedidos da 99 e do iFood, pelo telefone ou pelo número do pedido.

### Corrigido (bot)
- O status vinha do pedido, que só muda no fechamento: o bot dizia "aguardando o preparo" até o caixa fechar. Agora vem dos itens da cozinha.

### Adicionado (estoque automático)
- Pedido do iFood e da 99 baixa o estoque pelo nome do item, mesmo sem ligação com o cardápio. Antes nenhum item do delivery baixava. A cozinha e o bar não mudam.
- Combo: sai um refri em lata, o citado na observação ou o padrão da casa.
- Bebida do salão cujo estoque não estava ligado ao cardápio baixa a de mesmo nome.
- Estoque › O que cada venda baixa: mostra o que sai em cada item vendido e deixa definir (ex.: 1 carne + 1 pão).
- Estoque › Dar entrada: fale ou escreva o que comprou; a lista é conferida antes de somar. Dá para desfazer.
- Nota de compra: os itens dão entrada no estoque e atualizam o custo médio. O sistema aprende o nome da nota e quantas unidades vêm em cada pacote.

### Adicionado (notas de compra e lucro)
- Financeiro › Notas: escanear o QR da nota com a câmera preenche valor, loja, data e itens; a pessoa escolhe a categoria (carne, pão, mercado e outras) e escreve do que é o gasto. Também dá para digitar a chave ou lançar sem nota.
- A mesma nota não entra duas vezes. Foto da nota é opcional. Loja já usada volta com o nome e a categoria da última compra.
- Se a SEFAZ não responder, a nota é lançada com o valor digitado.
- Financeiro › Lucro: responde se o mês está dando lucro, pelo CMV e pelas compras, com os avisos do que falta lançar.

### Melhorado (Bot EMAÚS)
- "Quanto custa o Josué?" responde só esse lanche: preço do site, descrição curta e link do cardápio.
- O bot responde cupons ativos, endereço com Google Maps, opção vegana e entrega por bairro com a taxa, tudo lido do Gestor.
- Bebida citada ("quanto custa a coca?") responde nome e preço, e não mais o cardápio de lanches.
- "Entregam em quanto tempo?" responde o tempo estimado dos bairros do Gestor, sem prometer horário.
- Josué e Daniel têm referência com o texto do dono; o Combo Amós usa a do Amós. Baurus e Piscina de cheddar saíram dos pendentes: o bot responde só a descrição.
- Os nomes do cardápio com subtítulo ou sem acento ("Sansao - A Forca Bruta") encontram a referência certa. Quem não está na lista continua sem referência.
- Sem link salvo na tela do bot, vale `https://emausburguer.com.br/cardapio`.

### Adicionado (domínio do cliente)
- `emausburguer.com.br` é o endereço da loja, direto na raiz: o cardápio em `/` e o pedido em `/acompanhar/...`. Nenhuma tela do Gestor abre ali, e `www` leva para o domínio sem `www`.
- `gestorresto.com.br` continua com a equipe, e os links antigos em `/pedir` seguem valendo.
- Link do pedido (caixa, mensagem do WhatsApp e página de acompanhar) e prévia do link usam `https://emausburguer.com.br`.
- `npm run build:loja` gera o site só da loja, para o segundo site estático no Render.

### Alterado (assinatura)
- Rodapé do site de pedidos: "Desenvolvido por Tecno Dias". Rodapé e login do Gestor: "Gestor Restô · Desenvolvido por Tecno Dias".

### Corrigido (HTML do /pedir em produção)
- O Render entregava o HTML do Gestor em `/pedir` e o do EMAÚS só em `/pedir/`. Agora quem cai no HTML errado vai para o certo.

### Corrigido (app do EMAÚS no iPhone)
- "Adicionar à Tela de Início" no `/pedir` criava um ícone que abria o login do Gestor. O HTML do `/pedir` agora já sai do servidor com o manifesto, o nome e o ícone do EMAÚS.
- Link do `/pedir` no WhatsApp e nas redes mostra "EMAÚS Hamburgueria – Peça online" com imagem própria, no lugar de "Gestor Restô".

### Adicionado (app do EMAÚS)
- Quem instala pelo `/pedir` ou pela página do pedido ganha o app "EMAÚS", com ícone próprio, que abre o cardápio. Antes vinha o "Gestor Restô", que abria o login. O app do Gestor não muda.
- Ícone do hambúrguer com "EMAÚS" no app e no favicon das páginas públicas, com tela de abertura no mesmo laranja (#C2410C).
- "Instalar o app" no fim do Início do site. No iPhone, mostra o caminho: Compartilhar › Adicionar à Tela de Início.
- Celular com sessão vencida do Gestor não sai mais do `/pedir` para o login, e a tela de erro do site não oferece mais "Ir para Login".
- Depois de um deploy, abrir ou recarregar o site e o Gestor confere sempre a versão no servidor, mesmo que o navegador tenha a página guardada.

### Adicionado (endereço e dados na sacola do site)
- A rua acha o bairro: com 3 letras aparecem as ruas de São Carlos (ViaCEP) com bairro e CEP; o toque preenche rua, CEP, bairro e taxa. O CEP também preenche tudo. Se o ViaCEP não responder, o endereço é preenchido à mão.
- O bairro do CEP é comparado com os bairros de entrega sem acento e com as abreviações abertas (Jd., Vl., Pq.). Sem par na lista: "Não entregamos em ... ainda", e o cliente ainda pode escolher outro na lista.
- Número em campo próprio, obrigatório na entrega (aceita "s/n").
- Quem entrou nos pontos encontra nome e telefone da conta (telefone travado, com "Não é você? Sair") e o último endereço: "Entregar no mesmo endereço?". Sem conta, vale o último endereço do aparelho.

### Mudado (bebidas do pedido do site)
- Lata, garrafa, 2 L e água de pedido do site ficam com o caixa e não aparecem mais no bar. Suco e drink preparado continuam no bar. Salão e aplicativos não mudam.
- "PEGAR BEBIDAS: 1x Coca-Cola 350ml" no painel Entregas, no pedido aberto no Caixa e na comanda impressa.
- O "pronto" do cliente depende só do que é preparado. Pedido só com bebida simples já aparece pronto.
- Cadastro da bebida: "No pedido do site, quem pega a bebida" (automático, caixa ou bar).

### Adicionado (combo na loja online)
- "Transformar em combo" em todo lanche do site: o cliente escolhe uma bebida que está à venda na loja. Os combos que já existem no cardápio não mudam.
- A bebida entra no pedido como item próprio, com o nome "Combo Amós: + Coca-Cola lata" na sacola, na comanda e no bar, e baixa o próprio estoque.
- Cardápio > Promoções: "Desconto do combo" em reais por bebida, R$ 0,00 por padrão. Aparece no relatório de promoções.
- No mesmo lugar, "Não oferecer combo em": lista de lanches sem a opção. Já vem com a Piscina de cheddar e com produtos de nome "adicional" ou "acréscimo"; depois da primeira mudança, vale só a lista salva.

### Corrigido (pontos do site)
- Aba Pontos: não havia como criar conta sem antes fazer um pedido, e quem tentava entrar só recebia erro. Agora há "Criar conta" e "Já tenho conta"; quem erra a entrada vê "Ainda não tem cadastro? Crie em 1 minuto".
- O cadastro sem pedido fica pendente e vira conta no primeiro pedido pelo site com o mesmo telefone. A resposta não diz se o telefone já tem conta. Sem pedido, some em 30 dias.
- Pontos de pedidos feitos antes da conta entram só depois da entrega do primeiro pedido feito com a conta.
- Pedido recebido: convite "Quer ganhar pontos com este pedido?" com nome e telefone preenchidos.

### Adicionado (acompanhamento e pagamento do pedido do site)
- Página única do pedido, pelo link secreto: recebido, em preparo, pronto, saiu para entrega e entregue. Muda na hora em que a cozinha marca pronto, com aviso na tela, som e vibração.
- O cliente escolhe como pagar na entrega ou na retirada: Pix (QR na maquininha), crédito, débito, voucher (com a bandeira) ou dinheiro com troco.
- Caixa: aviso de cobrança em texto no pedido, na comanda impressa e no painel "Entregas", com saída, volta e acerto do motoboy por forma de pagamento.
- Gancho do WhatsApp "seu pedido está pronto", desligado por padrão (`WHATSAPP_AVISO_PRONTO`).

### Mudado (acompanhamento do pedido do site)
- "Entregue" não aparece mais para o cliente quando a cozinha entrega ao motoboy. O endereço antigo de confirmação leva à página do pedido. Limite de consultas: 600 a cada 10 min por IP.

### Mudado (telas da cozinha e do bar)
- Endereços fixos `/kds/kitchen`, `/kds/grill` e `/kds/bar`. Um aparelho do setor Cozinha abre as duas primeiras ao mesmo tempo, com a mesma sessão; o código é digitado em uma janela só.
- Sem conexão, a tela mostra "Reconectando..." em letras grandes, mantém os últimos pedidos e volta sozinha. Não vai mais para o login quando o backend cai com a sessão por renovar.
- Aparelho fixo: a renovação perdida numa queda do backend não derruba mais a sessão. O token anterior vale até o primeiro uso do novo, ou no máximo 24 h.
- Aparelhos: botão "Desconectar" com texto e confirmação; os desconectados mostram quem gerou o código, quando ativou, último uso e quem desconectou.
- "Sair deste aparelho" na própria tela de pedidos, com o PIN de um administrador.
- Ativar um aparelho num navegador em que alguém está logado agora avisa antes. As outras abas viram a tela do aparelho; antes a tela Aparelhos seguia aberta, mas "Desconectar" dava 403.
- `scripts/kds/abrir-telas.sh` e `docs/kds-aparelho-fixo.md`: abrir as telas ao ligar o computador (Linux Mint).

### Adicionado (loja online)
- Site novo em `/pedir`: Início, Cardápio, Cupons, Pontos e Sacola, com barra de abas.
- Cupons de desconto e pontos, desligados por padrão (Cardápio > Cupons e pontos; o gerente também abre).
- Botão "Enviar foto" no produto; dias "Só delivery" em Funcionamento.

### Mudado (caixa)
- Pedido do próprio site fecha pelo caixa, com a forma de pagamento real, e entra no fechamento. iFood, 99 e NostFood continuam como repasse.

### Mudado (Cartas aos de EMAÚS)
- Prazo único de 25/12/2026 a 15/01/2027 para as cartas e para o bônus do post. O bônus sai na hora do registro, 1 por CPF; a rota `/cartas/bonus/retirar` deixou de existir.

### Adicionado (Cartas aos de EMAÚS)
- API: telefone e nome opcionais no registro da carta e do post, guardados só com o aceite do cliente, em `cartas_contatos` (sem CPF), para divulgação do delivery. Não impede o drink. Admin lista e remove contatos; o resumo mostra a quantidade.
- Tela "Cartas EMAÚS" (`/cartas`) para superadmin, admin, caixa, garçom e bar: lê o QR com a câmera ou o código digitado e registra 1 drink por carta e por CPF. Admin desfaz resgate e anula ou reativa faixas.
- Página pública `/carta/:codigo`, aberta pelo QR da carta sem login. Sessão vencida no aparelho não manda o cliente para o login.

### Mudado (autorização com PIN)
- Cancelar item ou comanda, estorno, cortesia, desconto acima de 10%, sangria, exceção de limite, estorno de consumo e "Não recebido" pedem só motivo e o PIN de um administrador. Admin logado informa só o motivo. Cortesia e sangria antes não pediam autorização.
- Cada admin cria o próprio PIN ao entrar (4 a 6 números, único). 5 erros bloqueiam o aparelho por 5 minutos e avisam o superadmin, que pode zerar o PIN em Usuários.
- E-mail e senha do administrador valem só até o primeiro PIN ser criado.
- Caixa passa a estornar consumo de funcionário e a marcar "Não recebido", com o PIN.
- Sangria recusa valor zero ou negativo. Comanda fechada não vira mais cortesia.
- `backend/scripts/listar_admins_sem_pin.py`: lista quem ainda não tem PIN, sem alterar o banco.

### Adicionado (relatórios)
- Relatórios › Consumo de funcionários (só admin): filtros por período e funcionário, cada item consumido com data, hora, desconto, total, quem lançou e código do lançamento, resumo por funcionário (consumido, pago e saldo devedor de hoje), itens mais consumidos e "Exportar planilha" em `.xlsx` com 3 abas.

### Corrigido (cozinha)
- Cronômetro da Cozinha, Bar e Churrasqueira conta por envio: item novo numa mesa já aberta ganha cartão próprio e começa do zero (antes herdava o tempo da abertura da mesa ou comanda, e já chegava atrasado). O horário é gravado pelo servidor (`sent_to_kitchen_at`). Pedido de plataforma conta da entrada no Gestor, e o cartão mostra também a hora em que o cliente pediu no app.
- O servidor grava a hora em que cada item ficou pronto (`ready_at`), para um futuro relatório de tempo de preparo.

### Corrigido (Cardápio)
- Preço de venda e custo aceitam vírgula: "38,90" salva R$ 38,90 (antes virava R$ 38). Valor inválido, preço zero ou custo negativo mostram aviso e não salvam. A janela de editar produto rola no celular, para o botão Salvar ficar ao alcance.

### Corrigido (loja online)
- Entrega e Retirada sempre visíveis na sacola quando a entrega está ligada, com aviso de bairro não atendido, tempo por bairro, pedido mínimo e maior troco (Configurações › Entrega). Endereço, pagamento e troco aparecem no caixa e na pré-conta.
- `/pedir` em seções por categoria, com barra fixa que acompanha a rolagem, card enxuto e folha do produto nova (adicionais com + e −, mínimo e máximo). Ordem das categorias no Cardápio do Gestor.
- Cartão "Seu pedido em andamento" no topo do `/pedir` e botão "Copiar link" na confirmação. O link de acompanhar agora segue os itens da cozinha (antes ficava em "Recebido" até o fechamento).
- Promoção ativa do cardápio próprio aparece no `/pedir` com preço riscado (antes só era descontada no pedido).
- Telefone obrigatório e válido no pedido online, com máscara. Caixa e admin veem no pedido e abrem o WhatsApp do cliente. `/privacidade` ganhou a seção de pedidos online.
- `GET /orders/open`, `/orders/{id}`, `/orders/table/{id}` e `/tables/{id}/tabs` não entregam mais telefone, endereço e troco para garçom, cozinha, bar e churrasqueira (antes só a tela escondia).
- Telefone mascarado nos logs.
- Chave "Mostrar na loja online" por produto no Cardápio, com filtro "Só o que aparece na loja". Adicionais e escolhas não aparecem mais sozinhos no `/pedir`, só dentro do lanche, e categoria sem produto na loja não vira aba.
- `backend/scripts/diagnostico_cardapio_site.py`: lista adicionais, itens de teste, duplicados e nomes sem acento, sem alterar o banco.
- Telefone e endereço dos pedidos online são apagados sozinhos 90 dias depois do pedido; nas reservas, nome, telefone e observações, 90 dias depois da data (`backend/retencao.py`).
- Caixa avisa na hora, com som e cartão na tela, quando chega pedido do site ou de plataforma. Se a conexão cair, a lista é buscada de novo ao reconectar.

### Adicionado (caixa)
- Dinheiro na entrega (pedido do site): "Saiu para entrega" tira o troco da gaveta e "Motoboy voltou" recebe o dinheiro e fecha o pedido como venda em dinheiro. O troco que ainda está na rua aparece no fechamento e sai do esperado na gaveta. Cancelar a comanda com o motoboy na rua devolve o troco; o valor do pedido não muda até ele voltar.
- Fechamento pede o dinheiro contado na gaveta; diferença pede justificativa. Histórico dos últimos fechamentos com esperado, contado e diferença.
- O caixa tira os 10% de uma comanda sem chamar gerente, com motivo; a lista do que foi retirado sai no fechamento.

### Privacidade (LGPD)
- O site e o sistema não enviam mais dados de navegação para terceiros: saíram o PostHog, os scripts e o plugin "visual-edits" da plataforma de desenvolvimento usada no início e o Google Fonts (fontes agora embutidas com `@fontsource`).

### Adicionado (loja online: base do pedido direto)
- Preço no site (delivery próprio) por produto: o site e o pedido do site usam esse preço; salão, garçom e caixa, o preço de venda. "Acompanha no site": a batata 100 g entra a R$ 0,00 em cada lanche do pedido direto, baixa no estoque e aparece na cozinha; o site escreve "Acompanha batata 100 g". Cardápio e CMV mostram os dois preços, e a margem Web/WhatsApp considera o preço do site e o custo da batata.
- Adicionais e escolhas por produto (Cardápio › Escolhas): grupos obrigatórios ou opcionais, acréscimo em R$, grupo que só aparece com uma opção, produto que baixa no estoque. Modelos "Lanche com batata" (bebida opcional a R$ 6,00) e "Como você quer?" (só o lanche / + batata / + batata + refri, como na 99 e no iFood) com o refrigerante escolhido do cadastro; refri sem saldo não aparece no site. No site, a folha do produto pede as escolhas e a observação para a cozinha; o servidor confere e calcula o preço. Cozinha, bar, churrasqueira, caixa e a pré-conta mostram as escolhas.
- Configurações › Entrega: bairros atendidos e a taxa de cada um. No site, a entrega pede o bairro e cobra a taxa dele; sem bairro cadastrado, só retirada. O pedido guarda cópia do bairro e da taxa.
- Site: depois de confirmar o pedido, o cliente vai para a tela de confirmação (antes podia voltar para o cardápio ao esvaziar a sacola). O status dos itens na confirmação aparece em português.
- Configuração pública sem dados fixos no código (WhatsApp, taxa de entrega e nome da loja só das Configurações). Sem WhatsApp da loja, a confirmação do pedido não mostra o botão do WhatsApp.
- Configurações › Funcionamento: um só horário da loja para o pedido pelo site e para as reservas, com datas fechadas e a situação escrita ("Aberto agora · fecha…" / "Fechado agora · abre…"). Fora do horário o site avisa e não recebe pedido. O horário que já estava nas reservas foi aproveitado; a tela Reservas passa a só mostrá-lo.

### Segurança (pedido do site)
- Acompanhar pedido só pelo link secreto (aleatório); o código `EM-0001` deixou de mostrar itens e total de qualquer pedido. Link antigo mostra "Peça o link do seu pedido pelo WhatsApp."
- Cardápio público só com os campos do site (sem campos internos).
- Limite de requisições por IP para criar e acompanhar pedido.
- Caixa: botão "Copiar link do pedido" no pedido do site; a mensagem pronta para o WhatsApp da loja leva o link de acompanhar.

### Adicionado (reservas públicas)
- Página pública de reservas `/reservar` (link da bio): pedido pendente com nome, WhatsApp, pessoas, ambiente (Salão, Área externa, Calçada), data e horário de funcionamento (das configurações), tolerância de atraso escrita, consentimento e botão "Avisar no WhatsApp do EMAÚS". Visual vermelho e mostarda com a fonte Archivo embutida. Limite por IP, campo isca e tempo mínimo de preenchimento; a rota pública não expõe nenhuma reserva nem ocupação.
- Reservas: status Pendente e Recusada, aprovação com escolha da mesa, capacidade por ambiente (Área externa 20), ocupação por ambiente e horário, filtro e aviso de pendentes, noite de operação (madrugada junto da noite anterior), configurações de horário, datas fechadas, tolerância e capacidades, e ambiente nas mesas.
- `/privacidade` e `docs/comercial/politica-de-privacidade.md` (rascunho para o jurídico).
- Configurações › Restaurante: campo "WhatsApp da loja (com DDD)", usado no botão da página de reservas.

### Corrigido
- CMV: custo vem da receita, senão do item de estoque do produto, senão do custo manual, com a origem na tela. Produto sem custo não aparece mais com "margem 100%" nem entra nas médias.
- Receita: unidade por ingrediente (g, kg, ml, L, un) com conversão para a unidade do insumo, no custo e na baixa de estoque. Receitas antigas sem unidade continuam iguais.
- Estoque: custo unitário com 4 casas (antes arredondava custo por grama para zero).
- Falta de saldo nunca bloqueia venda, pedido, KDS nem fechamento: a baixa acontece, o saldo pode ficar negativo e aparece em "Saldo negativo" no Estoque. Ao lançar, só avisa (`stock_warnings`).
- Falhas de baixa (insumo inexistente, excluído ou com unidade incompatível; erro inesperado no fechamento) ficam registradas e aparecem no painel "Falhas de baixa" do Estoque, com "Marcar resolvido". A baixa é parcial: só o insumo com problema deixa de baixar.
- Estoque aceita a unidade Mililitro.

### Alterado
- Excluir produto ou item de estoque virou exclusão lógica com motivo, autor, data, histórico e restauração (antes apagava do banco).
- Nova tela de CMV: por categoria, margem por canal (Salão, Web/WhatsApp, 99, iFood), selos "sem custo" e "receita incompleta", custo manual editável e receita na própria linha, filtros e versão para celular.

### Adicionado
- Reservas: agenda interna (tela Reservas para admin, caixa e garçom), com conflito de mesa por janela configurável (padrão 90 min), forçar com motivo (admin e caixa), "Chegou" que abre a mesa, cancelar e "Não compareceu" só admin e caixa, histórico de tudo e aviso discreto na tela de Mesas para reservas nas próximas 2 horas.
- `docs/lgpd/inventario-de-dados.md`: inventário de dados pessoais por funcionalidade, começando pelas reservas (retenção sugerida: anonimizar 90 dias após a data).
- `LICENSE` proprietário e `AUTHORS.md`: criado e desenvolvido por Ygor Dias, Tecno Dias; primeiro restaurante: EMAÚS (São Carlos/SP).
- `GET /api/versao`: sistema, versão, autor, empresa e hash do commit em execução.
- Rodapé de autoria discreto no painel interno e na tela de login.
- Campo `author` no `frontend/package.json` e constantes de autoria em `backend/sobre.py`.
- Documentação em `docs/`: arquitetura, API, OpenAPI exportado, regras de negócio, integração NostFood, preparação para o iFood, operação e segurança/LGPD.
- `backend/scripts/exportar_openapi.py`: gera `docs/openapi.json` sem subir servidor e sem banco.

## [1.0.0] - 2026-11-21

Primeira versão numerada: estado da `main` em produção no EMAÚS.

### Corrigido
- Comandas físicas de **200 a 291**, configuráveis por `PHYSICAL_TAB_MIN` e `PHYSICAL_TAB_MAX`; frontend lê a faixa do servidor (PR #6).

## 2026-11-12 - Segurança e caixa (PR #3)

### Segurança
- Fim do cadastro público; contas só por admin. Primeiro superadmin por variáveis de ambiente.
- `SECRET_KEY` obrigatória, sem valor padrão; rotas que estavam abertas passam a exigir perfil.
- Conta desativada perde o acesso na hora; proteção do superadmin; `PUT /users` só aceita campos permitidos.
- Credenciais removidas do repositório.

### Corrigido
- Fechamento de comanda validado, atômico (transação) e idempotente: troco só do dinheiro, total sempre do banco.

### Adicionado
- Scripts de diagnóstico e regularização do caixa travado (simulação por padrão).

## 2026-10-28 a 2026-11-01 - Módulos financeiro e operacional

### Adicionado
- Relatório semanal da taxa de serviço (10%).
- Crédito interno de funcionários: limite mensal, desconto, acerto manual e estorno.
- Tarefas operacionais com comprovação por foto (GridFS) e aprovação; rotas v2.
- Histórico de notas paginado e relatório avançado por período, canal e forma de pagamento.

### Corrigido
- 10% e consumo de funcionários.

## 2026-10-20 a 2026-10-27 - Caixa e pedidos online

### Adicionado
- Prévia do fechamento do caixa, com impressão e token de conferência.
- Formas de pagamento separadas no fechamento (dinheiro, Pix, crédito, débito, voucher).
- Pedidos online sinalizados no fechamento e finalizados como repasse pendente.

### Corrigido
- Botões de prévia e fechamento do caixa; atualização de pedidos online; comandas aparecendo no bar.

## 2026-10-12 a 2026-10-17 - Comandas físicas e KDS

### Adicionado
- Comandas físicas individuais (inicialmente 200 a 230), com pagamentos separados e cadastro automático.
- Busca rápida de mesas por número.
- Painel da cozinha agrupado por comanda, com cronômetro e navegação por teclado.
- Painel da chapa sincronizado com a cozinha, em tela cheia.
- Menu lateral retrátil em todos os painéis.
- Impressão térmica de pré-conta; faturamento oculto no PDV.

### Corrigido
- Não libera nem limpa mesa com comanda aberta; rolagem automática no bar.

## 2026-09-12 a 2026-10-01 - Estabilidade e cancelamento de item

### Adicionado
- Cancelamento de item (total ou parcial) com senha de admin e escolha de devolver ou não o estoque.
- Exportação de relatórios em planilha.

### Corrigido
- Tela branca e redirecionamentos em queda de rede: `ErrorBoundary`, sessão mantida em erro de rede, reconexão sem limite do Socket.IO, `/api/health` leve.
- Alerta de estoque para itens independentes; ajuste de permissões.

## 2026-07-22 a 2026-08-29 - Deploy próprio e correções

### Adicionado
- Cadastro de mesas.

### Corrigido
- Estoque que não baixava quando a comanda era fechada sem passar por "entregue" (marca `stock_deducted`).
- Dependências do backend e do frontend simplificadas para o deploy no Render; dependência privada da plataforma removida.

## 2026-01-09 a 2026-06-30 - Primeiras versões

Desenvolvimento inicial: autenticação JWT por perfil, mesas, pedidos, cozinha e bar em tempo real (Socket.IO), caixa, cardápio, estoque com alertas, ficha técnica, receitas e CMV, produção, relatórios, notas (simuladas), PWA e cardápio público do cliente com código `EM-0001`.
