# WhatsApp oficial (Fase 5B)

O bot EMAÚS ([bot.md](bot.md)) atende pelo WhatsApp oficial (Cloud API da Meta). Quando precisa, passa a conversa para a equipe no Gestor, na tela **Atendimento WhatsApp** (`/atendimento`).

**Desligado por padrão** (`WHATSAPP_BOT_ENABLED=false`). Desligado, o webhook ainda aceita a verificação da Meta (para cadastrar a URL antes de ligar) e responde 200 às mensagens com assinatura válida, mas não guarda nem responde nada. A **simulação** (admin) funciona mesmo assim.

## Arquivos

| Arquivo | O que faz |
|---|---|
| `backend/whatsapp/meta.py` | Configuração por variável de ambiente, assinatura `X-Hub-Signature-256`, leitura do webhook da Meta, envio de texto |
| `backend/whatsapp/atendimento.py` | Processa a mensagem, cuida da fila humana, do aviso de espera e da limpeza das conversas antigas, e define as rotas |
| `backend/whatsapp/privacidade.py` | LGPD: tira cartão e CPF do texto e guarda só o primeiro nome |
| `backend/bot/telefone.py` | Compara telefones em formatos diferentes |
| `frontend/src/pages/WhatsAppPage.js` | Tela de atendimento (admin e caixa) e simulação (admin) |

## Configuração (`backend/.env`)

| Variável | Para quê |
|---|---|
| `WHATSAPP_BOT_ENABLED` | `true` liga o bot: guarda as mensagens recebidas e envia respostas. Padrão: `false` |
| `WHATSAPP_TOKEN` | Token de acesso da Meta |
| `WHATSAPP_PHONE_NUMBER_ID` | Id do número na Meta |
| `WHATSAPP_APP_SECRET` | Segredo do app. Confere a assinatura de cada chamada do webhook |
| `WHATSAPP_VERIFY_TOKEN` | Texto combinado na verificação do webhook |
| `WHATSAPP_API_VERSION` | Versão da Graph API. Padrão: `v25.0` |
| `WHATSAPP_AVISO_PRONTO` | `true` manda "seu pedido está pronto" quando a cozinha marca PRONTO. Só funciona com o bot ligado e para quem falou com ele nas últimas 24 h (regra da Meta). Padrão: `false` |
| `WHATSAPP_RETENCAO_DIAS` | Dias que conversas e mensagens ficam guardadas. Padrão: `30` |

No painel da Meta, a URL do webhook é `https://<backend>/api/whatsapp/webhook`, com o campo `messages` assinado.

## Regras

- **Quem atende:** admin e caixa.
- **Bot ou humano:** cada conversa está num de dois modos.
  - Pedido de atendente (reclamação, cancelamento, alergia, atraso, "falar com atendente") passa a conversa para **humano** e ela entra na fila ("Esperando atendente").
  - Em humano, **o bot fica calado** até alguém clicar em **Devolver ao bot** ou **Encerrar**.
  - Ao responder pela tela, o atendente assume a conversa.
- **Aviso de espera:** se ninguém assumir em 5 min, o bot manda **uma única vez por espera** "Nossa equipe já vai te responder 🙏".
  - Com a loja fechada (pelo horário da loja, no relógio de São Paulo), esse aviso usa o texto de loja fechada: a mensagem fica na fila e a equipe responde quando abrir.
  - Depois de devolvida ao bot, um novo pedido de atendente abre uma nova espera, com novo aviso.
- **Loja fechada:** o bot continua respondendo. O pedido de atendente fica na fila, com o aviso "respondemos quando abrirmos".
- **Status do pedido** ("cadê meu pedido?", "meu pedido já saiu?"):
  - procura os pedidos online do **site e do WhatsApp** com o **mesmo telefone** feitos nas **últimas 24 h**, e responde o mais recente;
  - a resposta tem **só o status e o Nº** (ex.: "Seu pedido EM-0042 (Nº 12) está em preparo 🙏"), **nunca endereço nem itens**;
  - o telefone é comparado só pelos números: com ou sem +55, com ou sem o 9º dígito, com ou sem DDD.
- **Áudio, foto e outros:** "Por enquanto só consigo ler mensagens de texto 🙏" e oferece um atendente.
- **Janela de 24 h da Meta:** o atendente só responde até 24 h depois da última mensagem do cliente. Fora disso a tela bloqueia e a API devolve 409.
- **Mensagens iniciadas pelo restaurante** (modelos da Meta) ficam **fora** da 5B.
- **Mensagem repetida** (a Meta reenvia): é ignorada pelo id da mensagem.
- **Aviso no Gestor:** quando um cliente entra na fila, admin e caixa recebem um som e a mensagem "Um cliente espera atendente no WhatsApp", em qualquer tela com menu (confere a cada 15 s), além do contador no menu.
- A tela de atendimento é atualizada em tempo real pelo evento `whatsapp_update`. Ele só vai para admin e caixa e leva só o id da conversa e o total na fila, sem texto.

## Simulação

Em **Atendimento WhatsApp** (admin), o painel de cima envia uma mensagem "como se fosse" o cliente: telefone, nome, tipo (texto, áudio ou foto) e mensagem.

- O caminho é o mesmo do webhook: bot, fila, status do pedido.
- Nada vai para a Meta: as respostas ficam com status `simulada`, e a conversa recebe a marca "simulada".
- Rota: `POST /api/whatsapp/simular`.

## Dados guardados

| Coleção | O que guarda |
|---|---|
| `whatsapp_conversas` | Número (`wa_id`), primeiro nome do perfil do WhatsApp, modo, fila, atendente, horários, não lidas, se é simulada |
| `whatsapp_mensagens` | Texto de cada mensagem (cliente, bot e atendente), tipo, status de envio, intenção, quem respondeu e ids da Meta |

As duas coleções são **apagadas depois de 30 dias** (`WHATSAPP_RETENCAO_DIAS`). Número de cartão e CPF escritos pelo cliente são trocados por "[cartão removido]" e "[CPF removido]" antes de gravar. `bot_sessoes` (hash do telefone, para saudar uma vez por dia) some em 2 dias. A tarefa de fundo roda a limpeza 1 vez por hora e o aviso de espera a cada minuto.

Com a IA do bot ligada ([bot.md](bot.md)), só as mensagens fora das regras ("fora do escopo") vão para o Claude.
