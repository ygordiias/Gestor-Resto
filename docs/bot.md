# Atendente virtual do EMAÚS (bot)

Fonte: `backend/bot/`. O admin testa pela tela **Bot EMAÚS** do Gestor; a ligação com o WhatsApp oficial está em [whatsapp.md](whatsapp.md), desligada por padrão.

Não confundir com a "Central IA EMAÚS v0.7" (projeto separado, Ollama local), que fica fora deste repositório.

## Arquivos

| Arquivo | O que é |
|---|---|
| `persona_emaus.md` | Personalidade e regras do atendimento. Serve de instrução para a IA quando ela for ligada. |
| `referencias_cardapio.json` | Origem do nome de cada lanche: `nome`, `origem_do_nome`, `referencia`, `resumo`, `gancho`, `revisado` e, se preciso, `outros_nomes` (como o lanche aparece no cardápio: "O Rei Davi"). `referencia: null` = o nome não vem da Bíblia (Keto). |
| `nomes.py` | Lista fixa dos lanches, normalização e busca do nome na mensagem. |
| `bairros.py` | Acha o bairro de entrega na frase. Mesmas regras do site (`frontend/src/cliente/bairros.js`). |
| `bebidas.py` | Acha a bebida citada na frase, com tamanho e sabor. |
| `cerebro.py` | `responder(mensagem, contexto, cliente, saudar)`: regras fixas, sem banco e sem IA. |
| `ia.py` | Conversa geral pela API do Claude, **desligada por padrão**. |
| `rotas.py` | Rotas `/api/bot/*` (só admin), leitura do banco e a conferência das referências. |

## Regras

- **Origem do nome do lanche sempre pelo JSON, nunca por IA.** A 1ª frase responde a origem com o resumo e a referência (ex.: "O lanche Jonas leva o nome do profeta Jonas (Jonas 1–3): profeta que..."). Só depois oferece ingredientes ou link. Nessa resposta não vai saudação antes.
- Perguntas de origem reconhecidas: "por que chama", "pq chama", "de onde vem o nome", "quem foi", "o que significa", "é da bíblia", "explica o nome", "origem", "história".
- **"O jonas é de quê?" é pergunta de ingrediente**, assim como "o que vem no", "ingredientes" e "feito de". A resposta usa a descrição do produto no Gestor e nunca a origem do nome.
- **Nomes:** compara sem acento, sem maiúsculas e ignorando parênteses ("Noé (vegano)" = "Noé").
  - Erro de uma letra só vale para nomes com 6 letras ou mais (sansao, gideao, moises, matheus).
  - Os nomes curtos precisam bater exatos, para "estar" não virar Ester nem "amanhã" virar Maná.
  - Vale o nome principal, antes de " - " ou ":" ("Josue - O Conquistador Corajoso" = "Josué"). Para Salomão, o subtítulo diz qual é: "Salomao - O Rei do Sabor" = Salomão Rei.
  - Só "Salomão" responde as duas versões, Rei e Príncipe.
- **Casos especiais da origem do nome:**
  - **Keto:** "é a nossa opção low carb, e o nome não vem da Bíblia".
  - **Lanche que não existe:** "não encontrei um lanche chamado X" e oferece o cardápio.
  - **Lanche do cardápio sem referência:** "ainda não tenho a história do nome", sem inventar.
  - **`revisado: false`:** responde normalmente e grava o aviso `[BOT] referência ainda não revisada pelo dono: X` no log.
- **Dados do Gestor:** preço, ingredientes, disponibilidade e horário vêm sempre do banco: `products`, e o horário único da loja (`settings.store_hours` e, sem ele, o das reservas), com aberto/fechado calculado no relógio de São Paulo (`bot/funcionamento.py`). Sem nenhum dia configurado, vale `settings.public_config` (`hours`, `open`).
  - Sem descrição, sem horário ou com produto indisponível, o bot diz que vai confirmar com a equipe, ou que o item está indisponível.
- **Preço de um lanche:** nome, preço, começo da descrição e link. O preço é o do site, já com a promoção que vale na hora. Sem lanche citado, vai o cardápio inteiro.
- **Cupons:** "tem cupom/desconto/promoção?" lista os cupons que valem agora, lidos do banco com a mesma regra do site (`fidelidade.cupons_publicos`): ligados, dentro da validade e não esgotados. No período da promoção de Natal, "tem promoção?" responde os dois.
- **Endereço:** o `address` do `GET /api/public/config` e um link de busca do Google Maps. Sem UF no cadastro, o bot completa com "São Carlos - SP".
- **Vegano/vegetariano:** só os lanches que têm "vegano" ou "vegetariano" no nome ou na descrição do cardápio. Alergia continua indo para humano.
- **Entrega por bairro:** bairros ativos do Gestor, sem acento e com abreviações (Jd., Vl., Pq.). Achou: "Sim" e a taxa. Nome parecido ou de vários bairros: pergunta qual é. Fora da lista: ainda não entregamos lá. Com a entrega desligada, o bot avisa.
- **Bebida citada:** "quanto custa a coca?" responde nome e preço de todas as Cocas; com tamanho ou nome completo, só a pedida. "Quanto custa o refrigerante?" lista a categoria.
- **Tempo de entrega:** vem do tempo estimado de cada bairro (Gestor, bairros de entrega). Com o bairro na pergunta, "cerca de 45 minutos"; sem ele, a faixa dos bairros ativos. Nunca um horário exato. Sem tempo cadastrado, o bot não diz número.
- **Saudação:** "Paz do Senhor, {nome}! 🙏" na 1ª mensagem do dia daquele telefone (o dia vira às 05:00) ou quando o cliente cumprimenta.
  - "irmão/irmã" só aparece com o campo `tratamento` preenchido.
- **Atendente humano:** reclamação, cancelamento, reembolso, alergia, item errado ou atrasado, pedido de atendente. A resposta vem com `encaminhar_humano: true`.
- **Cartão:** nunca pede nem aceita dados de cartão.
- **Bebidas:** 0% álcool, apresentadas como diferencial. Bebida alcoólica cadastrada por engano não entra na lista.
- **Batata de bonificação:** só em pedidos diretos (site/WhatsApp).
- **Promoção de Natal** (carta dourada, voucher, QR da carta, drink grátis, foto na loja): responde as regras só de 25/12/2026 a 15/01/2027, no relógio de São Paulo.
  - Em 25/12 cita também os 50% nos drinks. Antes, diz quando começa; depois, diz que terminou.
  - O horário vem do Gestor; sem horário configurado, usa o da promoção.
  - O bot não valida carta, não registra foto e não pede CPF: isso é com a equipe, na loja. Problema com a carta ("não aceitaram", "veio sem") vai para humano.
  - "Quais drinks tem?" continua sendo pergunta de bebida. "Tem promoção?" só cai aqui durante o período; fora dele, mostra os cupons.
- **Links:** configuráveis na tela, num campo só. Com `https://site/pedir`, o bot manda esse link para pedidos e `https://site/reservar` para reservas. Só `https://site` também funciona (vira `/pedir`). Vazio, ou com a página inicial de um dos nossos domínios, vale `https://emausburguer.com.br/cardapio` (`SITE_DA_LOJA` em `rotas.py`).
- **Não confirma nada sozinho:** pedido, pagamento e reserva nunca são confirmados pelo bot. Ele manda o link e diz que quem confirma é o site ou a equipe.
- **Falar com uma pessoa:** em várias respostas o bot lembra que basta escrever *atendente*.
- **Produto excluído** (exclusão lógica, campo `deleted` da PR #18): para o bot ele não existe. Some do cardápio, preço, recomendação, ingredientes, bebidas, do texto enviado à IA e do quadro "Lanches sem referência", e passa a contar como "fora do cardápio". Perguntar a origem do nome dele dá "Não encontrei esse lanche no nosso cardápio", sem repetir o nome. Se outro produto ativo tiver o mesmo nome, vale o ativo.
- **Status do pedido:** "cadê meu pedido?" consulta pelo telefone os pedidos online do site e do WhatsApp das últimas 24 h e responde só status e Nº. Detalhes em [whatsapp.md](whatsapp.md).
- **Fora das regras:** "Posso te mandar o cardápio ou chamar um atendente da casa". Com a IA ligada, essa é a única intenção que vai para o Claude.

## Modo alta demanda

Fonte: `backend/bot/alta_demanda.py`; os textos ficam todos em `RESPOSTAS`. Liga na tela **Bot EMAÚS** (`settings.bot.alta_demanda`).

- "Tá demorando", "não chegou", "já saiu?" ou só o número do pedido: consulta o pedido e responde o texto da etapa (fila, preparo, pronto, saiu).
- Acha pelo telefone ou pelo número, em pedidos do site, WhatsApp, iFood e 99 das últimas 24 h. Sem achar, pede o número; na segunda vez, chama a equipe.
- 45 min ou mais: pede desculpas. 90 min ou mais, 3ª pergunta, entregue ou cancelado: entra na fila da equipe. Na fila, sem ninguém assumir, o bot ainda responde o status.
- Prometeu avisar: a tarefa de fundo confere a cada minuto e avisa uma vez. Na 99 e no iFood, depende da saída marcada na NostFood.
- Desligado: atraso vai direto para a equipe, como antes.

## Categorias que contam como lanche

São editáveis na tela. Enquanto o admin não salvar, vêm marcadas as categorias com "hamb", "burger", "lanche", "especia", "artesana", "vegan", "peixe", "frango" ou "tilapia" no nome (hambúrgueres e especiais).

Elas definem:
- o quadro **"Lanches sem referência no bot"**;
- a lista do cardápio que o bot manda;
- quais lanches ele reconhece além da lista fixa.

No início do servidor, os lanches dessas categorias sem referência vão para o log como aviso.

## IA (Claude): desligada por padrão

Ela só é usada se existirem as duas coisas:
1. `ANTHROPIC_API_KEY` no `.env` do backend;
2. **IA ligada** na tela.

Para ligar, também é preciso instalar o SDK no backend (`pip install anthropic`). Ele não está no `requirements.txt` de propósito, para não mudar o deploy enquanto a IA estiver desligada.

- **Modelo:** `BOT_CLAUDE_MODEL`, com padrão `claude-opus-5-5` e esforço `low`.
- **Instrução para a IA:** a persona mais os dados do Gestor (cardápio e horário).
- **Recusa do modelo:** o pedido usa a reserva automática da API (`fallbacks: "default"`).
- **Qualquer erro, recusa ou falta do SDK:** o bot responde pela regra.

## Dados guardados

| Coleção | O que guarda |
|---|---|
| `bot_conversas` | Histórico das conversas de teste: mensagem, resposta, intenção, lanche e quem testou. **Não guarda** o telefone nem o nome do cliente; na resposta, o nome vira `{nome}`. |
| `bot_sessoes` | Hash SHA-256 do telefone e o dia da última saudação. |
| `settings._id = "bot"` | `link_loja`, `categorias_lanche` e `ia_ativa`. |

## Revisar as referências

Campos opcionais do JSON:
- `texto`: resposta pronta escrita pelo dono, usada como está (Josué e Daniel).
- `tambem_para`: outro item que usa a mesma referência (Combo Amós usa a do Amós).
- `sem_referencia_esperada` (lista no fim do arquivo): itens sem nome bíblico. Não ficam pendentes na tela, e a pergunta sobre o nome recebe só a descrição do Gestor.

Cada entrada começa com `revisado: false`. Depois de conferir a referência bíblica, mude para `true` no `referencias_cardapio.json`. A tela mostra quais faltam.
