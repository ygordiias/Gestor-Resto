# Inventário de dados pessoais

Registro, por funcionalidade, dos dados pessoais que o Gestor guarda: o quê, onde, para quê, quem acessa e por quanto tempo. O inventário geral do sistema (pedidos online, notas, usuários, crédito de funcionários, tarefas) está em [`docs/seguranca-lgpd.md`](../seguranca-lgpd.md); este arquivo começa pelas funcionalidades novas e deve ganhar uma seção a cada funcionalidade que tocar em dado pessoal.

> Este documento descreve o sistema. Não é parecer jurídico. Base legal e prazos de retenção são **sugestões** a confirmar com o jurídico **[confirmar]**.

## Navegação no site e no sistema (`frontend/public/index.html`)

| Item | Detalhe |
|---|---|
| Situação | **O site e o sistema não enviam mais dados de navegação para terceiros** (desde a loja online, a1) |
| O que saiu | PostHog (análise de navegação com gravação de sessão, enviava páginas, cliques e dados do aparelho para `us.i.posthog.com`), scripts da plataforma de desenvolvimento usada no início (`assets.emergent.sh`, inclusive o plugin "visual-edits" do servidor de desenvolvimento) e o Google Fonts (`fonts.googleapis.com`, que recebia o IP de cada visitante) |
| Como ficou | As fontes vêm embutidas no próprio build (`@fontsource`), como na `/reservar`. Nenhuma página carrega script, fonte ou imagem de outro domínio além do backend do Gestor e das fotos do cardápio cadastradas pelo restaurante |
| Para manter assim | Ferramenta nova de análise, chat, pixel de anúncio ou fonte externa só entra com registro aqui (o que coleta, para quê, base legal) e aviso na política de privacidade |

## Reservas (`backend/reservations.py`)

| Item | Detalhe |
|---|---|
| Titular | Cliente que reserva mesa, pela equipe ou pela página pública `/reservar` |
| Dados pessoais | Nome (`reservations.customer_name`, obrigatório) e telefone/WhatsApp (`reservations.customer_phone`, só dígitos; obrigatório na página pública, opcional na agenda interna) |
| Outros campos | Data, hora, pessoas, ambiente, mesa, observação (`note`, texto livre: a página e a política pedem para não escrever dado sensível), origem (`origin`: `online` ou `interna`) |
| Consentimento | Na página pública, caixa obrigatória com link para `/privacidade`; a reserva guarda `consent: {at, policy_version}` |
| Origem | Página pública (o próprio cliente) ou equipe (admin, caixa, garçom) a partir de ligação, WhatsApp ou balcão |
| Finalidade | **Gerenciar a reserva**: confirmar, avisar mudança ou atraso, organizar o salão. Não usar para marketing |
| Base legal sugerida | Procedimentos preliminares de contrato a pedido do titular (LGPD art. 7º, V) **[confirmar]** |
| Quem acessa | admin, caixa e garçom pela API (`GET /api/reservations`). Cozinha e bar não acessam. Aviso da tela de Mesas sem telefone. Socket `reservations_updated` sem dados. **A rota pública não devolve nenhuma reserva** (só configuração) |
| Dado técnico | Hash do IP (SHA-256 com a chave do servidor) em `public_rate_limits`, para o limite de 5 pedidos por hora. O IP não é guardado. Retenção: some sozinho em 1 h (índice TTL) |
| Autoria | Cada criação, pedido, edição, aprovação, recusa e mudança de status guarda quem fez e quando (`history`) |
| Compartilhamento | Nenhum hoje. O botão "Avisar no WhatsApp" abre o WhatsApp do próprio cliente com a mensagem montada no navegador. Quando o aviso automático (#21) entrar, o WhatsApp oficial vira operador: atualizar aqui |
| Retenção | **90 dias depois da data da reserva**, automática (`backend/retencao.py`): `customer_name` → "Anonimizado"; `customer_phone`, `note` e os textos e valores antigos do `history` são apagados. Mantém data, hora, pessoas, ambiente, mesa e status para estatística |
| Política | Rascunho em [`docs/comercial/politica-de-privacidade.md`](../comercial/politica-de-privacidade.md), publicado em `/privacidade` **[revisar com o jurídico]** |
| Como apagar a pedido do titular | Hoje só direto no banco (coleção `reservations`, filtro por telefone). **Pendente:** rota ou script |

### Pendências

- Atender pedido de acesso ou exclusão do titular pela tela, sem mexer no banco.
- Revisão jurídica da política e da base legal.

## Cartas aos de EMAÚS (`backend/cartas_emaus.py`)

| Item | Detalhe |
|---|---|
| Titular | Cliente que retira o drink da carta ou registra o bônus do post |
| Dados pessoais | CPF, pedido na loja. **O número completo não é gravado, logado nem devolvido**: ficam o HMAC-SHA256 (`cpf_hash`) e a máscara `***.456.789-**`, em `cartas_resgates` e `cartas_bonus`; em `cartas_estornos`, só a máscara |
| Finalidade | Garantir 1 drink da carta e 1 bônus por CPF |
| Quem acessa | superadmin, admin, caixa, garçom e bar veem só a máscara. A rota pública não devolve nada sobre CPF |
| Cuidado | A chave do HMAC fica em `cartas_config`, no mesmo banco: quem tiver cópia do banco inteiro consegue testar CPFs. Não apagar essa coleção durante a promoção |
| Retenção | Sem limpeza automática. **Pendente:** definir quando apagar depois de 15/01/2027 |

### Contatos para divulgação (`cartas_contatos`)

| Item | Detalhe |
|---|---|
| Titular | Cliente que retirou o drink (carta ou post) e aceitou receber divulgação |
| Dados pessoais | Telefone (só dígitos, único) e nome (opcional, até 60). Também `origem` (`carta` ou `post`), `aceito_em` e quem da equipe registrou |
| Separação do CPF | Sem CPF, hash de CPF ou número de carta. Mas o horário e o atendente são parecidos com os do resgate: quem tiver acesso direto ao banco pode cruzar os dois registros |
| Finalidade | **Enviar divulgação de pedidos de delivery do EMAÚS** |
| Base legal sugerida | Consentimento (LGPD art. 7º, I) **[confirmar]**. Opcional, não é condição para o drink. Sem o sim do cliente, nada é guardado |
| Quem acessa | Lista e remoção: superadmin e admin. A equipe das cartas vê só a quantidade. O telefone não vai para o log |
| Como sair | A pedido do cliente, um admin remove pela rota `POST /api/cartas/contatos/remover`; o registro é apagado |
| Retenção | Até o cliente pedir para sair. Sem limpeza automática. **Pendente:** definir prazo |
