# Inventário de dados pessoais

Registro, por funcionalidade, dos dados pessoais que o Gestor guarda: o quê, onde, para quê, quem acessa e por quanto tempo. O inventário geral do sistema (pedidos online, notas, usuários, crédito de funcionários, tarefas) está em [`docs/seguranca-lgpd.md`](../seguranca-lgpd.md); este arquivo começa pelas funcionalidades novas e deve ganhar uma seção a cada funcionalidade que tocar em dado pessoal.

> Este documento descreve o sistema. Não é parecer jurídico. Base legal e prazos de retenção são **sugestões** a confirmar com o jurídico **[confirmar]**.

## Reservas (`backend/reservations.py`)

| Item | Detalhe |
|---|---|
| Titular | Cliente que reserva mesa |
| Dados pessoais | Nome (`reservations.customer_name`, obrigatório) e telefone (`reservations.customer_phone`, opcional, só dígitos) |
| Outros campos | Data, hora, nº de pessoas, mesa, observação (`note`, texto livre: orientar a equipe a não registrar dado sensível, como saúde ou religião) |
| Origem | Digitado pela equipe (admin, caixa ou garçom) na tela Reservas, a partir de ligação, WhatsApp ou balcão |
| Finalidade | Organizar o salão, guardar a mesa e contatar o cliente sobre a própria reserva (confirmar, avisar atraso ou cancelamento). Não usar para marketing |
| Base legal sugerida | Procedimentos preliminares de contrato a pedido do titular (LGPD art. 7º, V) **[confirmar]** |
| Quem acessa | admin, caixa e garçom pela API (`GET /api/reservations`). Cozinha e bar não acessam. O aviso da tela de Mesas (`GET /api/reservations/upcoming`) mostra nome e nº de pessoas, **sem telefone**. O evento Socket.IO `reservations_updated` não leva dados (só avisa para recarregar) |
| Autoria | Cada criação, edição e mudança de status guarda quem fez e quando (`history`, `created_by_*`, `updated_by_*`) |
| Compartilhamento | Nenhum. Não sai do Gestor |
| Retenção atual | Indefinida: nada é apagado sozinho |
| Retenção sugerida | **Anonimizar 90 dias depois da data da reserva**: trocar `customer_name` por "Anonimizado", limpar `customer_phone` e `note` e limpar `reason`/`note` do `history`. Mantém data, hora, pessoas, mesa e status para estatística (ocupação, não comparecimento) |
| Como apagar a pedido do titular | Hoje só direto no banco (coleção `reservations`, filtro por telefone ou nome). **Pendente:** rota ou script de anonimização |

### Pendências

- Script ou rotina que aplique a anonimização de 90 dias (ex.: `backend/scripts/anonimizar_reservas.py`, simulação por padrão, como os outros scripts).
- Atender pedido de acesso ou exclusão do titular pela tela, sem mexer no banco.
