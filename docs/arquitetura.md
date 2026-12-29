# Arquitetura

Estado descrito: branch `main` em 24/11/2026 (commit `4bf940a`). Itens de branches ainda não integradas estão marcados como **pendente**.

## Visão geral

```mermaid
flowchart LR
    subgraph Navegadores
        ADM[Painel interno<br/>admin, garçom, caixa,<br/>cozinha, bar, chapa]
        CLI[Cardápio do cliente<br/>/cliente]
    end

    subgraph Render
        FE[Frontend React<br/>build estático]
        subgraph BE[Backend ASGI - uvicorn]
            SIO[Socket.IO<br/>python-socketio]
            API[FastAPI<br/>/api/*]
        end
    end

    DB[(MongoDB Atlas<br/>+ GridFS)]
    NF[NostFood<br/>iFood e 99]

    ADM -->|HTTPS| FE
    CLI -->|HTTPS| FE
    ADM -->|REST + JWT| API
    CLI -->|REST público| API
    ADM <-->|WebSocket| SIO
    API --> DB
    API -->|emite eventos| SIO
    NF -.->|webhook + polling<br/>pendente| API
```

O backend é um único processo ASGI: `server.py` cria o `FastAPI` e o embrulha em `socketio.ASGIApp`. O objeto servido pelo uvicorn é `server:app` (o ASGIApp). O FastAPI fica em `server.app.other_asgi_app`.

## Stack

| Camada | Tecnologia | Onde |
|---|---|---|
| API HTTP | FastAPI 0.110, Starlette 0.37, Pydantic 2 | `backend/server.py` |
| Tempo real | python-socketio 5 (ASGI), socket.io-client 4 | `server.py`, `frontend/src/lib/socket.js` |
| Banco | MongoDB Atlas via Motor 3.3 (pymongo 4.5) | `server.py` |
| Arquivos | GridFS (fotos das tarefas) | `backend/operational_modules.py` |
| Autenticação | JWT HS256 (python-jose), senha com bcrypt (passlib), validade de 24 h | `server.py` |
| Frontend | React 19, CRACO, Tailwind, shadcn/ui (Radix), axios, recharts | `frontend/` |
| Planilhas | openpyxl (exportação de relatórios) | `requirements.txt` |

### Arquivos do backend

| Arquivo | Papel |
|---|---|
| `server.py` | App, modelos, autenticação, quase todas as rotas e eventos Socket.IO |
| `financial_modules.py` | Taxa de serviço semanal e crédito de funcionários |
| `operational_modules.py` | Tarefas v2 com foto, histórico de notas e relatório avançado |
| `physical_tabs.py` | Faixa das comandas físicas (padrão 200 a 291) |
| `bootstrap.py` | `SECRET_KEY` obrigatória e criação do superadmin inicial |
| `sobre.py` | Nome, versão, autoria e commit (rota `/api/versao`) |
| `scripts/` | Diagnóstico e correção do caixa, comandas, usuários, exportação do OpenAPI |

## Coleções do MongoDB

Todos os documentos usam um campo `id` (UUID em texto) como chave de negócio. O `_id` do MongoDB nunca é devolvido pela API.

| Coleção | Conteúdo | Campos principais |
|---|---|---|
| `users` | Contas internas | `id`, `name`, `email`, `password` (hash bcrypt), `role`, `is_active`, `pin_hash` (só admin), `pin_set_at`, `deactivated_at`, `deactivated_by_id` |
| `pin_attempts` | Erros de PIN por aparelho e por conta (some sozinho) | `_id`, `count`, `expires_at` |
| `security_alerts` | Bloqueios por erro de PIN (90 dias) | `id`, `type`, `action`, `user_id`, `user_name`, `seen_by[]`, `created_at` |
| `categories` | Categorias do cardápio | `id`, `name`, `type` (`food`/`drink`), `icon` |
| `products` | Produtos do cardápio | `id`, `name`, `category_id`, `price`, `cost`, `type`, `is_available`, `preparation_time`, `image_url` |
| `tables` | Mesas | `id`, `number`, `capacity`, `status` (`available`, `occupied`, `reserved`, `cleaning`), `table_type`, `note`, `current_order_id` |
| `physical_tabs` | Comandas físicas | `number`, `active_order_id`, `table_id` |
| `orders` | Pedidos do salão e online (mesma coleção) | `id`, `table_id`, `table_number`, `tab_number`, `items[]`, `status`, `subtotal`, `service_fee`, `service_fee_percentage`, `total`, `is_closed`, `closed_at`, `is_comp`, `comp_reason`, `source`, `origin`, `platform`, `settlement_*`, dados do cliente em pedidos online |
| `payments` | Pagamentos das comandas do salão | `id`, `order_id`, `amount`, `method`, `register_id`, `created_by_id` |
| `cash_registers` | Caixas (abertura e fechamento) | `id`, `opened_by`, `opened_by_id`, `initial_amount`, `deposits`, `withdrawals`, `total_sales`, `is_open`, `closed_at`, `final_amount`, `closing_report` |
| `cash_movements` | Sangrias e reforços | `id`, `register_id`, `type`, `amount`, `reason`, `created_by`, `authorized_by_id`, `authorized_by_name` |
| `stock` | Itens de estoque | `id`, `product_id` (opcional, legado), `name`, `category`, `stock_type`, `quantity`, `unit`, `min_quantity`, `max_quantity`, `unit_cost` |
| `recipes` | Receita (ficha de custo) por produto vendido | `id`, `product_id`, `ingredients[{stock_item_id, quantity}]` |
| `technical_sheets` | Ficha técnica de montagem (texto e foto) | `id`, `product_id`, `ingredients`, `assembly_steps`, `notes`, `image_url` |
| `production_recipes` | Fórmula de produção de semiacabados | `id`, `produced_stock_item_id`, `yield_quantity`, `ingredients[]` |
| `productions` | Registro de cada produção | `id`, `produced_stock_item_id`, `quantity`, `ingredients_consumed[]`, `total_cost`, `weighted_unit_cost`, `user_id` |
| `invoices` | Notas (status `mock` até haver emissor) | `id`, `order_id`, `number`, `status`, `total`, `customer_name`, `customer_cpf` |
| `settings` | Configurações (`_id` fixo): `restaurant_info`, `operations`, `fiscal`, `public_config` | dados do restaurante, operação, fiscal, configuração pública do cardápio |
| `order_counters` | Sequência do código do pedido online (`EM-0001`) | `_id: "public_order"`, `seq` |
| `employee_credit_employees` | Funcionários com crédito | `id`, `name`, `monthly_limit_cents`, `discount_pct`, `active` |
| `employee_credit_accounts` | Conta mensal do funcionário (índice único `employee_id` + `month`) | `limit_cents`, `charged_cents`, `paid_cents`, `transactions[]`, `voided_purchase_ids` |
| `operational_tasks` | Tarefas v2 (com foto) | `id`, `title`, `sector`, `task_type`, `frequency`, `due_on`, `due_time`, `assignee_id`, `events[]` |
| `operations_tasks` | Tarefas v1 (legado, sem foto) | `id`, `name`, `sector`, `status`, `completed_*` |
| `fs.files` / `fs.chunks` | GridFS: fotos das tarefas | metadados `task_id`, `submission_id`, `content_type` |

**Índices** (`backend/db_indexes.py`, criados na subida do servidor; uma falha só vai para o log):
`orders` (`id` **único**, `is_closed`+`closed_at`, `created_at`, `table_id`+`is_closed`), `payments` (`order_id`, `register_id`, `created_at`),
`invoices` (`order_id`, `created_at`, `status`+`created_at`), `cash_registers` (`id` **único**, `closed_at`) e `payment_reversals` (`order_id`).
Antes de criar um novo índice único, rode `backend/scripts/verificar_duplicados.py` (somente leitura) na produção.

**Pendente (branch `feat/integracao-nostfood`):** `nostfood_events` (TTL de 30 dias), `nostfood_product_map`, `nostfood_unlinked`, `nostfood_tombstones`, `nostfood_settings` e `stock_losses`. Veja [integracoes/nostfood.md](integracoes/nostfood.md).

**Pendente (branch `fix/estoque-cmv`, PR #5):** registro das falhas de baixa de estoque e unidade na receita.

### Estrutura de um item de pedido (`orders.items[]`)

`id`, `product_id`, `product_name`, `quantity`, `unit_price`, `notes`, `type` (`food` vai para a cozinha, `drink` para o bar), `status` (`pending`, `preparing`, `ready`, `delivered`, `cancelled`), `is_courtesy`, `courtesy_reason`, `stock_deducted` (impede baixa em dobro) e, quando cancelado, `cancelled_qty`, `cancellation_reason`, `cancelled_by_*`, `stock_was_deducted`, `stock_restored`.

## Socket.IO

Servidor em `server.py` (`socketio.AsyncServer`, modo ASGI). O cliente (`frontend/src/lib/socket.js`) conecta na mesma URL do backend e reconecta sem limite de tentativas.

Na `main`, a conexão **não exige autenticação** e os eventos vão para **todos** os clientes conectados (broadcast). A branch `fix/cors-socket` (PR #4, aberta) exige token no Socket.IO e restringe o CORS.

### Eventos emitidos pelo servidor

| Evento | Quando | Conteúdo |
|---|---|---|
| `connection_established` | Ao conectar (só para quem conectou) | `{sid}` |
| `tables_updated` | Mesa ocupada, liberada, em limpeza, comanda vinculada, comanda fechada ou cancelada | Lista de mesas |
| `kitchen_update` | Item de comida lançado ou status de item alterado | Todos os pedidos abertos |
| `bar_update` | Item de bebida lançado ou status de item alterado | Todos os pedidos abertos |
| `order_updated` | Status de item alterado ou item cancelado | Pedido completo |
| `order_closed` | Comanda fechada, cancelada ou pedido online finalizado | `{order_id}` |
| `order_cancelled` | Cancelamento rápido | `{order_id}` |
| `new_online_order` | Pedido do cardápio público ou lançado manualmente no caixa | Resumo do pedido |
| `stock_updated` | Baixa ou devolução de estoque, produção | Lista do estoque |
| `stock_alert` | Item ficou no mínimo ou abaixo | Item, quantidade e mínimo |
| `waiter_notification` | Cozinha ou bar avisou que um item está pronto | Mesa, produto e mensagem |

### Eventos recebidos do cliente

| Evento | Efeito |
|---|---|
| `join_room` / `leave_room` | Entra ou sai de uma sala (`{room}`); hoje nenhuma emissão usa salas |
| `item_ready` | Repassa `waiter_notification` para todos |
| `request_cleaning` | Põe a mesa em limpeza (`{tableId}`) sem a checagem de comanda aberta que a rota HTTP faz |

## Permissões: códigos por tela, modelos e cargo

Cada tela (aba) e algumas ações dentro dela têm um **código** (30 no total, em 5 áreas: Salão, Caixa, Produção, Gestão e Sistema). A lista, com o nome que aparece na tela, está em `backend/permissoes.py` (`CODIGOS`).

A conta guarda o **modelo** no campo `role` (o mesmo de antes do PR 3, então o código antigo ainda lê o banco) e, à parte, só os ajustes daquela pessoa: `liberados` (códigos a mais) e `retirados` (códigos a menos). Códigos da pessoa = códigos do modelo + liberados − retirados.

| Modelo (`role`) | Nome na tela | Códigos de partida |
|---|---|---|
| `superadmin` | Superadmin | Todos |
| `admin` | Gerente | Todos, menos `configuracoes`, `financeiro`, `exportar`, `bot`, `mesas_cadastro` e `aparelhos` |
| `waiter` | Garçom | `mesas`, `reservas`, `cartas`, `tarefas`, `fichas` |
| `cashier` | Caixa | `mesas`, `reservas`, `caixa`, `pedidos_online`, `entrega_ligar`, `notas`, `atendimento`, `cartas`, `tarefas`, `fichas` |
| `kitchen` | Cozinha | `cozinha`, `churrasqueira`, `tarefas`, `fichas` |
| `bar` | Bar | `bar`, `cartas`, `tarefas`, `fichas` |
| `grill` | Churrasqueira | `churrasqueira` |

Cartas EMAÚS: `cartas` registra o drink e o bônus; `cartas_gerir` (só gestão) anula, reativa, estorna e vê contatos. Cupons e pontos do site ficam em `cardapio`, como as Promoções.

O **cargo** não é código: superadmin, gerente (`admin`) ou equipe. Só o cargo autoriza com PIN (cancelar, estornar, cortesia, sangria); ter a tela não dá PIN. Quem muda permissões: o superadmin muda qualquer conta e qualquer código; o gerente (código `usuarios`) só contas da equipe, só modelos da equipe, e só liga ou desliga códigos de Salão, Caixa e Produção. Ninguém muda as próprias telas. Toda mudança fica em `user_audit` (quem, quando, antes e depois); ligar e desligar a entrega fica em `delivery_audit`.

**Servidor:** toda rota `/api` passa por `conferir_permissao` (`server.py`), que procura a rota em `backend/rotas_permissoes.py`: público, só login, cargo de gestão ou a lista de códigos que abrem a rota. Rota que não está na tabela responde 403, e o teste `tests/test_rotas_permissoes.py` falha se alguma rota ficar sem código. Os códigos são lidos a cada pedido, então uma mudança vale na hora. O tempo real (Socket.IO) entra em salas por código (`cod:<código>`, `area:gestao`, `pedidos:completa` ou `pedidos:restrita`) e é derrubado quando as permissões da pessoa mudam; a tela reconecta e relê a conta.

**Frontend:** `frontend/src/lib/permissoes.js` diz o código de cada tela e monta o menu; os códigos vêm prontos do servidor (`user.codigos`). Esconder é só conforto: quem decide é o servidor.

**Sessão que não cai**, para todos os perfis: o token de acesso vale 12 horas e se renova sozinho com o `refresh_token` enquanto a tela estiver aberta (`backend/kiosk_sessions.py`, `frontend/src/lib/session.js`). Com várias abas, só uma renova por vez (`navigator.locks` ou uma trava no `localStorage`) e as outras usam o par que ela gravou; o servidor aceita o token anterior por 1 minuto. Sair em uma aba derruba as outras. Parada por 30 dias, a sessão vence. O admin derruba as sessões em Usuários › "Desconectar telas".

Entrar: usuário curto (`ana.emaus`, `backend/contas.py`) ou e-mail, com limite de tentativas por conta e por IP (`backend/limite_login.py`).

**Aparelho fixo** (`backend/aparelhos.py`, telas `/aparelhos` e `/ativar`): o tablet da Cozinha, do Bar ou da Churrasqueira entra com um código de uso único do superadmin, não vence e só abre as rotas da tela do setor. Os códigos dele são os das telas do setor (`CODIGOS_DO_APARELHO`): a Cozinha tem duas, `cozinha` e `churrasqueira` (`/kds/kitchen` e `/kds/grill`). Ele sai pela própria tela com o PIN da gestão (`POST /api/devices/sair`). O superadmin vê o último uso e desconecta na hora.

A tabela de permissão por rota é `backend/rotas_permissoes.py` (veja a seção de permissões acima).

O primeiro superadmin é criado no startup a partir de `INITIAL_SUPERADMIN_EMAIL` e `INITIAL_SUPERADMIN_PASSWORD`, só se ainda não existir nenhum (`bootstrap.py`). Não existe cadastro público.

## Fluxo de um pedido do salão

```mermaid
sequenceDiagram
    participant G as Garçom
    participant API as Backend
    participant DB as MongoDB
    participant K as Cozinha/Bar
    participant C as Caixa

    G->>API: POST /api/tables/{mesa}/tabs (comanda 200-291)
    API->>DB: reserva physical_tabs + cria order
    G->>API: POST /api/orders (itens)
    API->>DB: soma itens, subtotal, 10%
    API-->>K: kitchen_update / bar_update
    K->>API: PUT /api/orders/{id}/item/{item}/status
    Note over API,DB: delivered = baixa de estoque (uma vez)
    C->>API: POST /api/orders/{id}/close (pagamentos)
    API->>DB: transação: fecha pedido + payments + total_sales
    API->>DB: baixa do que faltou, libera comanda e mesa
    API-->>G: tables_updated, order_closed
```

## Frontend

- `frontend/src/App.js`: rotas e `ProtectedRoute` pelos códigos (`lib/permissoes.js`). `/cliente/*` é público.
- `frontend/src/lib/api.js`: axios com `REACT_APP_BACKEND_URL` + `/api`, token JWT do `localStorage`, cache local de produtos, categorias e mesas e fila de pedidos offline.
- `frontend/src/lib/socket.js`: conexão Socket.IO e som de notificação.
- `frontend/src/components/Layout.js`: menu lateral, notificações e rodapé de autoria.
- `frontend/src/cliente/`: cardápio público do EMAÚS (tema próprio).
- `frontend/public/sw.js`: service worker (PWA).
- `emausburguer.com.br` (cliente) tem a loja na raiz, com as rotas de `cliente/RotasDoCliente.js` e o `emaus-manifest.json`; `gestorresto.com.br` (equipe) tem o Gestor e a loja em `/pedir`. `cliente/rotas.js` monta os caminhos nos dois.
- `frontend/public/manifest.json` é o app do Gestor; `pedir-manifest.json` é o do EMAÚS. O build gera `pedir/index.html` com a identidade do EMAÚS (`frontend/plugins/html-da-loja`), porque o iPhone lê o HTML inicial ao instalar e o WhatsApp lê nele a prévia do link. o domínio da loja fica em `frontend/src/lib/enderecoDaLoja.js`; `cliente/documentoDaLoja.js` troca um pelo outro enquanto a loja está na tela.
- `frontend/public/pedir-icones/`: ícones do app do EMAÚS e favicon das páginas públicas. Para trocar a arte, mantenha nomes e tamanhos; no `icon-maskable-512.png`, o desenho fica nos 80% centrais. Os SVG de origem estão em `docs/design/icones-app-emaus/` (o texto usa a fonte Anton, que precisa estar instalada para exportar).
