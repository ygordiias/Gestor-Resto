# API

Referência das rotas do backend na `main`. A especificação completa (modelos, parâmetros e respostas) está em [openapi.json](openapi.json), exportada direto do FastAPI.

Para atualizar o `openapi.json` depois de mudar rotas (não sobe servidor e não acessa banco):

```bash
python backend/scripts/exportar_openapi.py
```

## Convenções

- **Base:** todas as rotas ficam em `/api`, menos `GET /health`.
- **Autenticação:** `Authorization: Bearer <token>`. O token sai de `POST /api/auth/login` (usuário curto, como `ana.emaus`, ou e-mail; maiúsculas e acentos não importam), vale 12 horas e é invalidado na hora se a conta for desativada, se a senha ou o perfil mudar ou se o admin usar "Desconectar telas".
- **Sessão que não cai** (todos os perfis): o login devolve também um `refresh_token`. `POST /api/auth/refresh` troca esse token por um par novo; o anterior ainda vale por 1 minuto (duas abas renovando juntas), sem estender. Vence após 30 dias sem uso. Ver `backend/kiosk_sessions.py` e `frontend/src/lib/session.js`.
- **Limite de tentativas no login:** 5 por conta e IP em 15 minutos, 30 por conta e 50 por IP; depois, 429 com o tempo de espera. Acertar a senha zera a conta. Ver `backend/limite_login.py`.
- **Aparelho fixo** (tablet da Cozinha, Bar ou Churrasqueira): entra com um código do superadmin, não vence e só abre as rotas da tela do setor; o resto responde 403. Ver [Aparelhos](#aparelhos).
- **Erros:** `{"detail": "mensagem"}`. Códigos usados: 400 (dado inválido), 401 (sem token, token inválido ou conta desativada), 403 (perfil sem permissão), 404, 409 (conflito de estado: comanda em uso, pedido já fechado, caixa com pendência), 422 (validação), 503 (banco indisponível ou sem transação).
- **Datas:** ISO 8601 em UTC. Relatórios por dia usam o fuso `America/Sao_Paulo`.
- **Dinheiro:** reais com duas casas no JSON. O caixa e os relatórios novos calculam em centavos inteiros para não errar arredondamento.

### Legenda de permissões

| Sigla | Quem passa |
|---|---|
| público | Qualquer um, sem token |
| logado | Qualquer conta ativa |
| equipe | admin, garçom, caixa, cozinha, bar |
| caixa | admin e caixa |
| mesa | admin, garçom e caixa |
| status | admin, cozinha, bar e garçom |
| admin | só admin |
| PIN | Admin logado passa direto; os outros perfis indicados mandam `{pin, device_id}` no corpo, com o PIN de um admin. Só enquanto nenhum admin tem PIN, vale `{admin_email, admin_password}`. Erros: 403 (PIN errado ou faltando), 428 (admin logado sem PIN criado), 429 (bloqueado por 5 minutos) |

O **superadmin passa em todas**. As regras são aplicadas no backend; o frontend só esconde telas.

> **Desde o PR 3 (permissões por tela):** quem decide é o código da tela, não o perfil. A tabela que vale é `backend/rotas_permissoes.py` (rota → códigos), conferida a cada pedido. A coluna "Permissão" abaixo mostra o perfil de cada rota antes do PR 3; a diferença é que o gerente (`admin`) não tem mais Configurações, Financeiro, Exportar, Bot, cadastro de mesas e Aparelhos. Veja [arquitetura.md](arquitetura.md#permissões-códigos-por-tela-modelos-e-cargo).

## Sistema

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/health` | público | Readiness: faz ping no MongoDB; 503 se o banco não responder |
| GET | `/api/health` | público | Liveness: 200 sempre que o processo estiver vivo, sem consultar o banco |
| GET | `/api/ping` | público | `pong` com horário |
| GET | `/api/versao` | público | Sistema, versão, autor, empresa e hash do commit em execução |
| GET | `/api/` | público | Mensagem de identificação da API |

Exemplo de `GET /api/versao`:

```json
{
  "sistema": "Gestor Restô",
  "versao": "1.0.0",
  "autor": "Ygor Dias",
  "empresa": "Tecno Dias",
  "commit": "4bf940a..."
}
```

O commit vem de `RENDER_GIT_COMMIT` (o Render define em cada deploy), depois de `GIT_COMMIT`, depois de `git rev-parse HEAD`; sem nenhum deles, `desconhecido`.

## Autenticação e usuários

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| POST | `/api/auth/login` | público | `{login, password}` (`login`: usuário curto ou e-mail; `{email, password}` continua valendo) → `{access_token, token_type, user, refresh_token, expires_in}`. Usuário ou senha errados: 401 "Usuário ou senha incorretos". Conta desativada recebe 403 (só quem acertou a senha). Muitas tentativas: 429 |
| POST | `/api/auth/refresh` | público (com `refresh_token`) | `{refresh_token}` → par novo. 401 se vencido, revogado ou usuário desativado |
| POST | `/api/auth/logout` | público (com `refresh_token`) | Encerra a sessão (aceita também o token anterior, no minuto de folga) |
| POST | `/api/login` | público | Mesmo que `/api/auth/login` |
| GET | `/api/auth/me` | logado | Dados da conta logada, sem a senha |
| GET | `/api/authorization/mode` | logado | `{mode}`: `pin` ou, só na transição, `password` |
| PUT | `/api/auth/pin` | admin | Cria ou troca o próprio PIN `{pin, password}` (senha da conta). 409 se outro admin já usa o PIN |
| DELETE | `/api/users/{id}/pin` | superadmin | Zera o PIN de um admin |
| GET | `/api/security-alerts` | superadmin | Bloqueios por erro de PIN ainda não vistos |
| POST | `/api/security-alerts/seen` | superadmin | Marca os avisos como vistos |
| GET | `/api/users` | admin | Lista contas (sem senha nem PIN; admins trazem `has_pin`) |
| POST | `/api/users` | admin | Cria conta com `username` (ex.: `ana.emaus`: letras, números e pontos, 3 a 40) e/ou `email`; pelo menos um dos dois. 409 se já usado. Senha com pelo menos 8 caracteres. Só superadmin cria superadmin |
| PUT | `/api/users/{id}` | `usuarios` | Altera só `name`, `username`, `email`, `role` (modelo), `liberados`, `retirados`, `password`, `is_active`. Trocar o modelo sem mandar os ajustes zera os ajustes. `username` ou `email` vazio (`null`) apaga, mas a conta fica com pelo menos um. Ninguém muda as próprias telas nem se desativa. O gerente só mexe em contas e modelos da equipe e só em códigos de Salão, Caixa e Produção (403 com o motivo). Mudança de permissão vai para o histórico e derruba o tempo real da pessoa |
| GET | `/api/users/{id}/historico` | `usuarios` | Últimas 30 mudanças de permissão: `acao`, `por_name`, `em`, `antes` e `depois` (`role`, `liberados`, `retirados`, `codigos`) |
| GET | `/api/permissoes/catalogo` | `usuarios` | Áreas, códigos e modelos para a tela de usuário; `posso_liberar` (o que quem está logado pode marcar) e `posso_dar_cargo` |
| DELETE | `/api/users/{id}` | admin | **Desativa** a conta (não apaga), para preservar o histórico |
| POST | `/api/users/{id}/revoke-sessions` | admin | "Desconectar telas": derruba todas as sessões e conexões em tempo real do usuário. Trocar a senha pelo `PUT` faz o mesmo |

Não existe cadastro público.

## Aparelhos

Tablet fixo da Cozinha, do Bar ou da Churrasqueira, sem login de pessoa (`backend/aparelhos.py`). O token do aparelho tem `sub` `device:<id>` e só abre `GET /api/auth/me`, `GET /api/orders/open`, `PUT /api/orders/{id}/item/{item_id}/status`, a confirmação de observação, `GET /api/integrations/nostfood/kds/cancelados`, a confirmação de cancelado e `POST /api/devices/sair`. Qualquer outra rota responde 403 "Este aparelho só abre a tela do setor".

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/devices` | superadmin | Aparelhos com setor, último uso, se espera ativar, quem gerou o código usado (`activated_by_name`) e, nos desconectados, quando e por quem (`revoked_at`, `revoked_by_name`) |
| POST | `/api/devices` | superadmin | `{name, sector}` (`kitchen`, `bar` ou `grill`) → aparelho e `code` (só agora), que vale 10 minutos e uma vez |
| POST | `/api/devices/{id}/code` | superadmin | Código novo para o mesmo aparelho. Derruba a sessão atual. 409 se desconectado |
| DELETE | `/api/devices/{id}` | superadmin | Desconecta na hora: token, renovação e tempo real. Não tem volta. O registro fica como histórico |
| POST | `/api/devices/sair` | o próprio aparelho | `{pin, device_id}`: sai com o PIN de um admin ou superadmin. Mesmo limite de erros das outras autorizações (5 erros, 5 minutos). 403 se nenhum PIN foi criado |
| POST | `/api/devices/activate` | público | `{code}` (traço e maiúsculas não importam) → mesma resposta do login, com `user.is_device`. 401 se inválido, usado ou vencido; mesmo limite de tentativas do login (429) |

A sessão do aparelho se renova como a das pessoas, mas não vence parada. O token de renovação imediatamente anterior continua aceito até o aparelho usar o token novo pela primeira vez, ou por no máximo 24 h depois da troca, o que vier primeiro (nas pessoas, 1 minuto): o backend pode cair logo depois da troca. O aparelho do setor Cozinha abre duas telas, `/kds/kitchen` e `/kds/grill`, com a mesma sessão; o do Bar abre `/kds/bar`. Passo a passo em [kds-aparelho-fixo.md](kds-aparelho-fixo.md).

## Estoque automático

| Método | Rota | Código | Descrição |
|---|---|---|---|
| GET | `/api/estoque/consumo?dias=30` | estoque | O que cada nome vendido tira do estoque |
| PUT | `/api/estoque/consumo` | estoque | `{nome, partes: [{stock_item_id, quantidade}], refri}` |
| PUT | `/api/estoque/refri-padrao` | estoque | `{stock_item_id}` |
| POST | `/api/estoque/entradas/interpretar` | estoque ou financeiro | `{texto}` ou `{itens}` → linhas para conferir. Não grava |
| POST | `/api/estoque/entradas` | estoque ou financeiro | `{request_id, origem, despesa_id?, linhas}`. Repetir o `request_id` não soma de novo |
| GET | `/api/estoque/entradas` | estoque ou financeiro | Últimas entradas |
| POST | `/api/estoque/entradas/{id}/desfazer` | estoque ou financeiro | Tira do estoque o que a entrada somou |

## Financeiro: notas de compra e lucro

Todas pedem o código `financeiro`.

| Método | Rota | Descrição |
|---|---|---|
| POST | `/api/finance/purchases/scan` | `{codigo}` (texto do QR ou chave de 44 posições) → chave, número, valor, data, fornecedor, itens, `tipo_sugerido` e `ja_lancada`. Não grava. 422 se não for nota |
| POST | `/api/finance/purchases` | `{tipo, descricao, valor, data_compra, fornecedor?, chave?, itens?, pago, data_vencimento?, forma_pagamento?}`. 409 se a nota já foi lançada |
| GET | `/api/finance/purchases?mes=AAAA-MM` | Notas do mês (com itens) e total por categoria |
| GET | `/api/finance/reports/result?mes=AAAA-MM` | Resultado do mês pelo CMV e pelas compras: `situacao` (`lucro`, `prejuizo`, `atencao`, `sem_dados`), valores e avisos |

## Cardápio

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/categories` | equipe | Lista categorias |
| POST / PUT / DELETE | `/api/categories[/{id}]` | admin | Cria, altera, apaga |
| GET | `/api/products` | equipe | Lista produtos (sem os excluídos). Bebida pode ter `site_drink_by`: `caixa`, `bar` ou null (automático pelo nome), quem pega no pedido do site |
| GET | `/api/products/{id}` | equipe | Um produto (também excluído, para relatórios antigos) |
| POST / PUT | `/api/products[/{id}]` | admin | Cria, altera. O PUT ignora os campos de exclusão e valida `cost` (≥ 0). `site_price` (preço no site; vazio = preço de venda) e `site_side_product_id` (acompanhamento incluso no site) são validados (422). `option_groups` (adicionais e escolhas) é validado: 422 com a mensagem (grupo sem opção, acréscimo faltando, condição inválida, produto ligado que não existe) |
| POST | `/api/products/imagem` | admin | `{dados: "data:image/webp;base64,..."}` (WebP, JPEG ou PNG, conferido pela assinatura, até 500 KB) → 201 `{id}`. A foto fica em `/api/public/imagens/{id}`. 400 inválida, 413 grande |
| DELETE | `/api/products/{id}` | admin | Exclusão lógica: `{reason}` obrigatório (3 a 300). Nada é apagado; 409 se já excluído |
| POST | `/api/products/{id}/restore` | admin | Restaura: `{reason?}`. 409 se não está excluído |
| GET | `/api/products/deleted` | admin | Excluídos, com motivo, autor, data e `deletion_history` |

## Mesas e comandas físicas

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/tables` | equipe | Lista mesas |
| POST | `/api/tables` | admin | Cria mesa (número único) |
| PUT | `/api/tables/{id}` | mesa | Admin altera `status`, `capacity`, `table_type`, `note`; garçom e caixa só `status`. Não libera nem limpa mesa com pedido aberto (409) |
| PUT | `/api/tables/{id}/status` | mesa | Só o status, com a mesma trava |
| POST | `/api/tables/{id}/request-cleaning` | mesa | Põe em limpeza se não houver pedido aberto |
| DELETE | `/api/tables/{id}` | admin | Apaga mesa |
| GET | `/api/tabs` | logado | Lista as comandas físicas e o vínculo atual |
| GET | `/api/tabs/config` | logado | Faixa das comandas: `{min, max}` (padrão 200 a 291) |
| POST | `/api/tabs/range` | admin | Cadastra comandas de `start` a `end` dentro da faixa (só as que faltam) |
| GET | `/api/tables/{id}/tabs` | logado | Pedidos abertos da mesa que têm comanda física |
| POST | `/api/tables/{id}/tabs` | logado | Vincula a comanda `{tab_number}` à mesa e cria o pedido vazio. 409 se a comanda já estiver em uso |
| POST | `/api/tables/{id}/transfer` | caixa, admin, garçom | `{to_table_id}`. Leva todas as comandas da mesa para uma mesa livre |
| POST | `/api/tables/{id}/merge` | caixa | `{to_table_id}`. Junta a mesa numa mesa ocupada (comandas físicas continuam separadas) |

## Pedidos

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/order-history` | caixa | Pedidos fechados, 50 por página, só leitura. Filtros: `start` e `end` (dia de operação; padrão hoje e ontem), `kind` (`entrega`, `retirada`, `salao`), `origin` (`site`, `salao`, `99`, `ifood`, `nostfood`, `outros`), `q` (código, nome, telefone ou rua; ignora as datas) e `page` |
| GET | `/api/order-history/{order_id}` | caixa | Um pedido fechado: endereço em partes, pagamentos e quem fez cada passo. Pedido aberto dá 404 |
| GET | `/api/orders` | admin | Lista com filtros `status` e `is_closed` |
| GET | `/api/orders/open` | equipe | Todos os pedidos abertos (sem limite), do mais antigo para o mais novo. Pedido do site traz `pick_drinks` ("PEGAR BEBIDAS: …" ou null): bebidas simples que o caixa põe na embalagem |
| GET | `/api/orders/table/{table_id}` | equipe | Pedido aberto da mesa |
| GET | `/api/orders/{id}` | equipe | Um pedido |
| POST | `/api/orders` | logado | Lança itens. Com `tab_number`, soma na comanda já vinculada; sem, usa o pedido sem comanda da mesa. Aplica a promoção ativa do salão e recalcula subtotal, 10% e total |
| PUT | `/api/orders/{id}/item/{item_id}/status` | status | `{status}`. Ao virar `delivered` pela primeira vez, dá baixa no estoque |
| PATCH | `/api/orders/{id}/item/{item_id}/courtesy` | caixa + PIN | `{is_courtesy, reason, quantity?}`. Cortesia de `quantity` unidades (divide a linha); desmarcar devolve o preço guardado |
| PATCH | `/api/orders/{id}/item/{item_id}/discount` | caixa | `{type: percent\|value, value, reason, quantity?}`. Desconto por item; acima de 10%, com PIN. Pode devolver `warning` (não acumula com promoção) |
| DELETE | `/api/orders/{id}/item/{item_id}/discount` | caixa | Tira o desconto manual do item |
| POST | `/api/orders/{id}/partial-payments` | caixa | `{payments, amount}`, `{payments, items: [{item_id, quantity}]}` ou `{payments, split_part}`. Recebe parte da conta; devolve `order`, `partial_payment`, `change` e `remaining` |
| POST | `/api/orders/{id}/items` | caixa | `{items: [{product_id, quantity, notes?}]}`. Caixa lança itens numa mesa ou comanda (preço do cadastro) |
| POST | `/api/orders/counter` | caixa | `{items: [...]}`. Venda avulsa de balcão, sem mesa, sem 10%, com Nº do pedido |
| POST / DELETE | `/api/orders/{id}/split` | caixa | `{people}` (2 a 50). Divide o que falta pagar em partes iguais / desfaz |
| POST | `/api/orders/{id}/merge` | caixa | `{target_order_id}`. Junta esta comanda em outra (itens e pagamentos vão junto) |
| POST | `/api/orders/{id}/partial-payments/{pid}/reverse` | caixa + PIN | `{reason}`. Estorna um pagamento parcial |
| PATCH | `/api/orders/{id}/item/{item_id}/cancel` | admin, caixa ou garçom + PIN | `{quantity, reason, restore_stock}`. Cancela total ou parcial |
| PATCH | `/api/orders/{id}/cancel` | admin, caixa ou garçom + PIN | `{reason}`. Cancela a comanda inteira e libera mesa e comanda |
| POST | `/api/orders/{id}/cancel-quick` | admin | `{reason}`. Cancela se nenhum item saiu de `pending` |
| PATCH | `/api/orders/{id}/comp` | caixa + PIN | `{is_comp, comp_reason}`. Marca o pedido aberto como cortesia ou permuta |
| POST | `/api/orders/{id}/close` | caixa | `{payments: [{method, amount}]}`. Fecha a comanda do salão e o **pedido do próprio site** (`origin: web`; exige caixa aberto, 409 sem ele) (veja [regras-de-negocio.md](regras-de-negocio.md#fechamento-da-comanda)) |
| POST | `/api/orders/{id}/delivery/dispatch` | caixa | "Saiu para entrega" do pedido do site. Em dinheiro, tira o troco da gaveta; nas outras formas só registra a saída |
| POST | `/api/orders/{id}/delivery/return` | caixa | "Motoboy voltou": recebe e fecha o pedido. `{method}` opcional, se o cliente pagou de outra forma. O valor é sempre calculado no servidor |
| GET | `/api/deliveries/settlement` | código `caixa` | Entregas do site: para sair, na rua, falta receber e recebido no caixa aberto, por forma (voucher por bandeira). Pedido do site traz `pick_drinks` ("PEGAR BEBIDAS: …" ou null): bebidas simples que o caixa põe na embalagem |
| POST | `/api/orders/online` | caixa | Lança pedido do iFood, 99Food ou outro: `{platform, external_order_number, delivery_type, items}` |
| POST | `/api/orders/{id}/complete-online` | caixa | Finaliza pedido de plataforma sem pagamento no caixa (aguardando repasse). Pedido do próprio site: 409, use `close` |

Para quem tem o código `caixa` ou `pedidos_online`, o pedido do site traz `charge: {text, amount, collect}`: o aviso de cobrança pronto, calculado no servidor (`backend/cobranca.py`).

Formas de pagamento aceitas: `cash`, `pix`, `credit`, `debit`, `voucher` e `card` (só para histórico antigo).

## Caixa

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/cash-register/current` | caixa | Caixa aberto (ou `null`) |
| POST | `/api/cash-register/open` | caixa | `{initial_amount}`. Um caixa aberto por vez. O operador vem do token |
| POST | `/api/cash-register/withdrawal` | caixa + PIN | Sangria `{amount, reason}` |
| POST | `/api/cash-register/deposit` | caixa | Reforço `{amount, reason}` |
| GET | `/api/cash-register/preview` | caixa | Prévia do fechamento (somente leitura) com `preview_token` válido por 10 minutos |
| POST | `/api/cash-register/close` | caixa | `{preview_token, printed_confirmed: true}`. Fecha o caixa se nada mudou desde a prévia |
| GET | `/api/cash-register/last-closed/report` | caixa | Relatório do último fechamento |
| GET | `/api/cash-register/{id}/closing-report` | caixa | Relatório de um fechamento |

## Estoque, ficha técnica, CMV e produção

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/stock` | admin | Lista (filtro `stock_type`) |
| POST | `/api/stock` | admin | Cria item: precisa de `product_id` ou `name` |
| PUT | `/api/stock/{id}` | admin | Altera. `unit_cost` com até 4 casas (POST também); ignora os campos de exclusão |
| GET | `/api/stock/{id}/usage` | admin | Produtos que usam o insumo na receita (`recipe_products`) ou como estoque próprio (`own_products`) |
| DELETE | `/api/stock/{id}` | admin | Exclusão lógica: `{reason, confirm}`. Insumo usado em receita sem `confirm=true`: 409 com `recipe_products` |
| POST | `/api/stock/{id}/restore` | admin | Restaura: `{reason?}` |
| GET | `/api/stock/deleted` | admin | Itens excluídos, com histórico |
| GET | `/api/stock/deduction-failures` | admin | Falhas de baixa/devolução pendentes (`include_resolved=true` traz as resolvidas), agrupadas por produto + insumo + tipo, com `occurrences`, `last_orders` e `last_order` (Nº do pedido) |
| POST | `/api/stock/deduction-failures/{id}/resolve` | admin | Marca o grupo como resolvido. 404 se não existe ou já resolvido |
| GET | `/api/stock/alerts` | admin | Itens no mínimo ou abaixo |
| GET | `/api/stock/risk-alerts` | admin | Risco de falta pelo consumo médio dos últimos 7 dias |
| GET | `/api/recipes` | logado | Receitas de custo |
| GET | `/api/recipes/{id}` e `/api/recipes/by-product/{product_id}` | logado | Receita com custo por ingrediente |
| POST / PUT / DELETE | `/api/recipes[/{id}]` | admin | Uma receita por produto. Ingrediente: `{stock_item_id, quantity, unit?}` com `unit` em g, kg, ml, L ou un; unidade incompatível com o insumo ou insumo inexistente: 422 |
| — | `POST /api/orders`, `/orders/{id}/items`, `/orders/counter`, `/orders/online` | — | A resposta traz `stock_warnings` (lista de textos) quando falta saldo; o pedido nunca é recusado por estoque |
| GET | `/api/recipes/unit-check` | admin | Ingredientes sem unidade com quantidade suspeita (ex.: 150 num insumo em kg). Só lista |
| GET | `/api/products/{id}/cmv` | logado | Mesma linha do relatório para um produto |
| GET | `/api/cmv/report` | admin | CMV dos produtos não excluídos: `cost` (ou `null`), `cost_source` (`receita`, `estoque`, `manual` ou `null`), `incomplete_ingredients`, `channels` (salao, site_whatsapp, 99food, ifood: taxa, lucro e margem), categoria |
| GET | `/api/technical-sheets`, `/{id}`, `/by-product/{product_id}` | logado | Fichas técnicas de montagem |
| POST / PUT / DELETE | `/api/technical-sheets[/{id}]` | admin | Uma ficha por produto |
| GET | `/api/production-recipes`, `/{id}`, `/by-stock/{stock_id}` | logado | Fórmulas de produção |
| POST / PUT / DELETE | `/api/production-recipes[/{id}]` | admin | Uma fórmula por item produzido |
| POST | `/api/productions` | admin | Registra produção: por fórmula (`production_recipe_id`, `batches`) ou direta |
| GET | `/api/productions` | admin | Histórico |
| GET | `/api/productions/dashboard` | admin | Produzido, consumido, saldo e custo |

## Relatórios

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/reports/sales?period=daily\|weekly\|monthly` | admin | Total, número de pedidos, ticket médio, concedido nos itens (`item_promo_total`, `item_discount_total`, `item_courtesy_total`) e 10 produtos mais vendidos (sem cortesia) |
| GET | `/api/reports/promotions?start=AAAA-MM-DD&end=AAAA-MM-DD` | admin | Total concedido por promoção e por dia, separado do desconto manual e da cortesia (padrão: hoje) |
| GET | `/api/reports/profit?period=` | admin | Estimativa simplificada: custo fixo de 35% das vendas |
| GET | `/api/reports/sales-by-table?period=` | caixa | Consumo por mesa, separando cortesia |
| GET | `/api/reports/service-fees/weekly?week=AAAA-MM-DD` | admin | Taxa de serviço por dia na semana (segunda a domingo), só pedidos do salão conciliados |
| GET | `/api/reports/advanced?start=&end=&channel=&payment=&group_by=&search=` | admin | Período de até 366 dias, por dia, semana ou mês, canal salão ou online, formas de pagamento e 20 produtos mais vendidos |

## Notas

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/invoices` | caixa | Lista as notas (até 500). O CPF sai mascarado (`***.456.***-**`) |
| POST | `/api/invoices` | caixa | Registra nota `{order_id, customer_name, customer_cpf}` com status `mock` (não há emissor fiscal) |
| GET | `/api/invoices/history` | caixa | Histórico paginado com filtros, **sem** o CPF |

## Consumo de funcionários

Regras em `docs/regras-de-negocio.md` (Consumo de funcionários). Datas `start`/`end` são do dia de operação (AAAA-MM-DD); sem elas, do dia 1º do mês até hoje.

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/employee-credit/overview?start=&end=` | caixa | Todos os funcionários: limite, usado e disponível do mês, em aberto, aviso de prazo, bloqueio e totais do período |
| GET | `/api/employee-credit/employees` | caixa | O mesmo que `overview` sem período (compatibilidade) |
| GET | `/api/employee-credit/employees/{id}/statement?start=&end=` | caixa | Extrato do período: saldo anterior, lançamentos com saldo corrido e totais |
| POST | `/api/employee-credit/purchases` | caixa | Lança consumo `{employee_id, request_id, items, exception?: {reason, admin_email?, admin_password?}}`. Bloqueio: 409 com `detail = {code: limit\|overdue\|exception_cap\|inactive, message, limit, used, available, attempt, exception_room, can_exception}` |
| POST | `/api/employee-credit/employees/{id}/settlements` | caixa (folha: admin) | Quitação `{request_id, amount, method: cash\|pix\|card\|payroll, note}` |
| POST | `/api/employee-credit/employees` | admin | Cadastra `{name, monthly_limit, discount_pct}` |
| PUT | `/api/employee-credit/employees/{id}` | admin | Altera limite, desconto e ativo |
| POST | `/api/employee-credit/employees/{id}/void-purchase` | caixa + PIN | Estorna um consumo `{request_id, purchase_id, note}` |
| GET | `/api/employee-credit/report?start=&end=&employee_id=` | admin | Relatório: `rows` (uma linha por item), `by_employee`, `by_item` e `totals`. Estornos vêm com `voided: true` e fora dos totais |
| GET | `/api/employee-credit/report.xlsx?start=&end=&employee_id=` | admin | A mesma consulta em planilha, com 3 abas |
| GET / PUT | `/api/employee-credit/settings` | caixa lê, admin altera | `{settle_day, exception_cap}` |

O fechamento do caixa (`/api/cash-register/preview` e `/close`) traz `site_sales: {orders, gross}` (pedidos do site, já somados em `total_sales`) e `employee_receipts: {cash, pix, card, total}`; `expected_cash` inclui só `cash`.

## Tarefas operacionais

**v2 (com foto, usada pela tela `/tasks`):**

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/operations/v2/photo-status` | equipe | Confirma que o backend aceita foto (até 6 MiB, GridFS, exige aprovação) |
| GET | `/api/operations/v2/assignees` | admin | Contas que podem receber tarefa |
| GET | `/api/operations/v2/tasks?sector=&state=` | equipe | Tarefas visíveis para o perfil |
| POST | `/api/operations/v2/tasks` | admin | Cria tarefa |
| PUT | `/api/operations/v2/tasks/{id}` | admin | Edita |
| POST | `/api/operations/v2/tasks/{id}/complete` | equipe | Conclusão sem foto (compatibilidade) |
| POST | `/api/operations/v2/tasks/{id}/complete-photo` | equipe | Envia foto (multipart) para aprovação |
| GET | `/api/operations/v2/tasks/{id}/photos/{photo_id}` | equipe | Baixa a foto |
| POST | `/api/operations/v2/tasks/{id}/review` | admin | Aprova ou reprova a foto |
| POST | `/api/operations/v2/tasks/{id}/blocker` | equipe | Registra impedimento |
| GET | `/api/operations/v2/tasks/{id}/history` | equipe | Histórico de eventos |

**v1 (legado, coleção `operations_tasks`):** `GET /api/operations/tasks` (logado), `POST`, `PUT`/`PATCH`, `DELETE /api/operations/tasks[/{id}]` (admin) e `PATCH /api/operations/tasks/{id}/complete` (logado).

## Configurações

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/settings` | admin | `{restaurant, operations, fiscal}`. Em `fiscal` a chave da API nunca volta: só `taxApiKeyConfigured` (true/false) |
| PUT | `/api/settings` | admin | Salva os blocos enviados. Nome, endereço e CNPJ também vão para a configuração pública. Em `fiscal`, `taxApiKey` vazio mantém a chave salva e `taxApiKeyClear: true` a remove |
| GET | `/api/settings/store-hours` | admin | Horário único da loja `{schedule, closed_dates, delivery_only_days, status}`. `status`: `{configured, is_open, label, closes_at, next_open}` |
| PUT | `/api/settings/store-hours` | admin | Salva `{schedule, closed_dates, delivery_only_days}` (`delivery_only_days`: 1 = segunda a 7; sem o campo, mantém o salvo) (também nas configurações de reservas). 400 com a mensagem se inválido |
| GET | `/api/delivery-zones` | admin | Bairros de entrega `{id, name, fee, is_active}`, em ordem alfabética |
| POST | `/api/delivery-zones` | admin | Cria `{name, fee, is_active?}`. 409 "Esse bairro já está cadastrado" (sem acento e caixa) |
| PUT | `/api/delivery-zones/{id}` | admin | Altera nome, taxa ou situação (campos não enviados ficam). Pedidos antigos não mudam |
| DELETE | `/api/delivery-zones/{id}` | admin | Exclui o bairro. Pedidos antigos guardam cópia do bairro e da taxa |
| GET | `/api/delivery-settings` | `configuracoes`, `entrega_ligar` | Entrega ligada, pedido mínimo e maior troco |
| PUT | `/api/delivery-settings` | `configuracoes` | Salva as regras da entrega. Ligar ou desligar por aqui também vai para o registro |
| PUT | `/api/delivery-settings/ativa` | `configuracoes`, `entrega_ligar` | Botão do Caixa: só `{enabled: true\|false}` (qualquer outro campo: 400). Grava em `delivery_audit` quem ligou ou desligou, quando e de que tela |
| GET | `/api/delivery-settings/historico` | `configuracoes`, `entrega_ligar` | Últimas 20 vezes que a entrega foi ligada ou desligada |

## Reservas

Fonte: `reservations.py`, `server.py` (`/api/reservations`, `/api/public/reservas`). Ver [regras](regras-de-negocio.md#reservas).

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/reservations?date=AAAA-MM-DD&status=` | mesa | Reservas da **noite de operação** `date` (sem data: hoje), com a madrugada junto (`after_midnight`), em ordem de horário, com `table_number`, `status_label`, `area_label`, `night` e `history`. `status=pending` sem data: todos os pedidos pendentes, de qualquer dia |
| GET | `/api/reservations/occupancy?date=` | mesa | Pessoas por ambiente em cada horário da noite (`areas[{area, label, capacity, slots[{time, date, people}]}]`). Só equipe |
| GET | `/api/reservations/upcoming?hours=2` | mesa | Confirmadas com mesa entre a tolerância atrás e daqui a `hours` (1 a 12). Só `id, table_id, date, time, people, customer_name` (sem telefone) |
| POST | `/api/reservations` | mesa | `{customer_name, customer_phone?, date, time, people, area, table_id?, note?, force_reason?}` → 201 (confirmada, `origin: interna`). Data passada: 400. Conflito de mesa ou falta de lugar no ambiente: 409 com `detail = {message, can_force, window_minutes, conflicts, capacity}`. `force_reason`: admin e caixa salvam (`forced_conflict` / `forced_capacity` no `history`), garçom 403 |
| PUT | `/api/reservations/{id}` | mesa | Mesmo corpo. Só pendente ou confirmada (senão 409). Pendente não recebe mesa por aqui (é na aprovação) |
| PATCH | `/api/reservations/{id}/status` | mesa / caixa | `{status, note?, table_id?, force_reason?}`. `confirmed` (aprovar, caixa, só de `pending`, `table_id` obrigatório, com checagem de conflito e capacidade); `rejected` (caixa, só de `pending`, `note` obrigatório); `arrived` (mesa, só de `confirmed`, abre a mesa se ela não tiver comanda aberta; devolve `table` e `table_had_open_order`); `cancelled` e `no_show` (caixa, só de `confirmed`). Status de origem errado: 409 |
| GET | `/api/reservations/settings` | mesa | Configuração completa (horário, datas fechadas, tolerância, janela, intervalo, último horário, capacidades, reservas online e limites) + `areas` |
| PUT | `/api/reservations/settings` | admin | Qualquer parte da configuração; o que não vier fica como está |
| PUT | `/api/tables/{id}` | admin | Agora aceita `area` (`salao`, `externa`, `calcada` ou `null`) |
| PUT | `/api/settings` | admin | `restaurant.whatsapp`: WhatsApp da loja, 10 a 13 dígitos com DDD (sem o 55, ele é acrescentado; vazio apaga; inválido: 400 e nada é salvo). Copiado para `public_config.whatsapp`, de onde a página `/reservar` lê |
| GET | `/api/public/reservas/config` | público | Só `{enabled, message, tolerance_minutes, max_people, areas[{key, label}], days[{date, times}], whatsapp, privacy_policy_version, form_token}`. **Nenhuma** reserva, mesa, contagem, capacidade ou ocupação. `whatsapp` só se estiver salvo em `public_config` |
| POST | `/api/public/reservas` | público | `{customer_name, customer_phone, people, area, date (noite), time, note?, consent: true, form_token, website: ""}` → 201 `{ok: true}` (pendente, `origin: online`). 400 validação/token; 409 ambiente lotado ("Não temos lugar na <ambiente> nesse horário…" ou "Para um grupo maior, escolha o salão.", sem números); 429 mais de 5 pedidos por hora no mesmo IP ou 2 pendentes no mesmo telefone. `website` preenchido (campo isca): 201 falso, nada gravado |

## Cartas aos de EMAÚS

Fonte: `cartas_emaus.py`. 300 cartas, 1 drink por carta e por CPF, retirada de 25/12/2026 a 15/01/2027. Bônus do post feito na loja, com localização e marcação: 1 drink na hora por CPF, no mesmo prazo.
Equipe: quem tem o código `cartas` (superadmin, gerente, caixa, garçom e bar). Linhas "admin": código `cartas_gerir`. Erros: `detail = {codigo, mensagem}`. Tablet fixo do Bar não acessa (só a tela do setor).

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/public/cartas/{codigo}` | público | `{numero, status, inicio, fim}`. `status`: `aguardando`, `valida`, `usada`, `anulada`, `encerrada`. 404 `CARTA_NAO_EXISTE`. Nada sobre CPF |
| POST | `/api/cartas/resgatar` | equipe das cartas | `{codigo, cpf, drink?, telefone?, nome?, aceita_contato?}`. Resposta com `contato_salvo`. 409 `CARTA_USADA`, `CPF_JA_USOU`, `CARTA_ANULADA`, `FORA_DO_PERIODO`; 422 `CPF_INVALIDO`, `TELEFONE_INVALIDO` |
| GET | `/api/cartas/resumo` | equipe das cartas | Totais, bônus, `contatos` (quantidade) e os 20 últimos resgates (CPF mascarado) |
| POST | `/api/cartas/bonus/registrar` | equipe das cartas | `{cpf, drink?, telefone?, nome?, aceita_contato?}`. Registra e libera 1 drink na hora. Resposta com `contato_salvo`. 409 `BONUS_JA_USADO`, `FORA_DO_PERIODO`; 422 `CPF_INVALIDO`, `TELEFONE_INVALIDO` |
| POST | `/api/cartas/bonus/estornar` | admin | `{cpf, motivo}`. Desfaz o drink do post; o CPF pode ganhar de novo |
| POST | `/api/cartas/estornar` | admin | `{numero, motivo}`. Desfaz o resgate; carta e CPF voltam a valer |
| POST | `/api/cartas/anular`, `/api/cartas/reativar` | admin | `{de, ate, motivo}`. Faixa de cartas; não toca nas já usadas |
| GET | `/api/cartas/contatos` | admin | `{total, contatos: [{telefone, nome, origem, aceito_em}]}`, mais novo primeiro. `origem`: `carta` ou `post` |
| POST | `/api/cartas/contatos/remover` | admin | `{telefone}`, em qualquer formato. 404 `CONTATO_NAO_EXISTE`; 422 `TELEFONE_INVALIDO` |

Contato: opcional, nunca impede o drink. Só é guardado com `aceita_contato: true` (booleano); sem aceite, o telefone é ignorado. Com aceite e telefone inválido, 422 antes de gastar carta, bônus ou CPF. A gravação vem depois do drink liberado: se falhar, a resposta continua 200, com `contato_salvo: false`. O mesmo telefone atualiza nome e data, sem duplicar.

## Promoções

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/promotions` | admin | Lista com `status` (ativa, agendada, encerrada, desligada), `applies_now` e `history` |
| GET | `/api/promotions/active?channel=salao\|balcao\|cardapio` | equipe | Promoções valendo agora no canal (prévia na tela de lançamento) |
| POST | `/api/promotions` | admin | `{name, discount_type: percent\|value, discount_value, category_ids, product_ids, start_date, end_date, weekdays?, start_time?, end_time?, channels}` |
| GET/PUT | `/api/promotions/combo` | admin | `{discount, excluded_product_ids}`; o PUT muda só o que vier. `discount`: desconto em reais na bebida do combo do site, de 0 a 100 (padrão 0). `excluded_product_ids`: lanches que não oferecem combo (sem lista salva: Piscina de cheddar e nomes com "adicional" ou "acréscimo"). A resposta traz também `snacks` (`id, name`), os lanches que podem entrar na lista. Pedido já feito não muda |
| PUT | `/api/promotions/{id}` | admin | Edita (itens já lançados não mudam) |
| PATCH | `/api/promotions/{id}/active` | admin | `{is_active}`. Liga ou desliga sem apagar o histórico |

## Fidelidade do site (cupons e pontos)

Fonte: `fidelidade.py`. As rotas do Gestor pedem o código `cardapio` (aba Cardápio › Cupons e pontos). Nasce desligada (`settings/fidelidade`). Desligada, os campos `cupom` e `recompensa_id` do pedido são ignorados e nada muda. Sessão do cliente: cabeçalho `X-Loja-Token` (30 dias). Erros em português no `detail`; as rotas públicas têm limite por IP (429).

| Método | Rota | Permissão | Descrição |
|---|---|---|---|
| GET | `/api/public/fidelidade` | público | `{cupons_ativo, pontos_ativo, pontos_por_real, cupons[{codigo, titulo, percentual, minimo, fim}], recompensas[{id, nome, image_url, pontos, dinheiro, preco}]}`. Só o que vale agora e está à venda |
| POST | `/api/public/cupom/validar` | público | `{codigo, subtotal, telefone?}` → `{ok, codigo, titulo, percentual, minimo}` ou 400. O desconto final é o do pedido |
| POST | `/api/public/pontos/conta` | público | `{tracking_token, pin (6 números), nome?}` → `{token, telefone_mascarado, nome, saldo}`. O telefone é o do pedido. 404 sem pedido do site; 409 se já tem conta, ou se o PIN foi zerado e o pedido é anterior |
| POST | `/api/public/pontos/cadastro` | público | `{nome, telefone, pin (6 números)}` → `{token, telefone_mascarado, nome, saldo: 0, confirmada: false}`. Mesma resposta para telefone com ou sem conta. Fica pendente (30 dias) e vira conta no primeiro `POST /public/pedido` com esse `X-Loja-Token` e esse telefone. 10 por hora por IP |
| POST | `/api/public/pontos/entrar` | público | `{telefone, pin}` → igual. 401 errado (mesma resposta para telefone sem conta); 5 erros: 429 por 15 min |
| GET | `/api/public/pontos/eu` | `X-Loja-Token` | `{telefone, telefone_mascarado, nome, saldo, ultimo_endereco {address, delivery_zone_id} ou null, extrato[{tipo, pontos, em, descricao}]}` (20 últimos). `ultimo_endereco`: da última entrega pedida com a sessão da conta, ou do pedido que criou a conta; nunca de antes de o PIN ser zerado. `tipo`: `ganho`, `troca`, `devolucao`, `estorno`. 401 sessão vencida |
| POST | `/api/public/pontos/sair` | `X-Loja-Token` | Encerra a sessão |
| POST | `/api/public/pedido` | público | Aceita também `cupom?` e `recompensa_id?` (com `X-Loja-Token`, e o telefone do pedido igual ao da conta). Com algo ligado, a resposta ganha `desconto_cupom` e `pontos_usados`. 409 se o cupom ou os pontos acabaram no meio |
| GET, PUT | `/api/fidelidade/config` | admin | `{cupons_ativo, pontos_ativo, pontos_por_real (0,01 a 10)}`. 503 ao ligar se os índices únicos não existem |
| GET, POST | `/api/fidelidade/cupons` | admin | `{codigo, titulo, percentual (1 a 90), minimo, inicio, fim, limite_total, ativo}`; a lista traz `usos`. 409 código repetido |
| PUT | `/api/fidelidade/cupons/{id}` | admin | Qualquer campo do cupom. `usos` não muda por aqui |
| GET, POST | `/api/fidelidade/recompensas` | admin | `{product_id, pontos (10 a 500), dinheiro, ativo}`; a lista traz `nome` e `problema` (por que não aparece no site, ou `null`) |
| PUT | `/api/fidelidade/recompensas/{id}` | admin | Qualquer campo da recompensa |
| POST | `/api/fidelidade/exemplos` | admin | Cria as recompensas de exemplo, inativas. `{criadas, ignoradas[{nome, motivo}]}` |
| GET | `/api/fidelidade/contas?telefone=` | admin | `{contas: [{telefone, nome, saldo, criada_em, bloqueada_ate, tem_pin}]}` (0 ou 1) |
| POST | `/api/fidelidade/contas/{telefone}/zerar-pin` | admin | Apaga o PIN e encerra as sessões. O saldo fica; PIN novo exige outro pedido no site |

- **Cupom:** percentual sobre o preço da unidade com os acréscimos, arredondado por unidade (meio centavo para cima) e vezes a quantidade. Pula item em promoção e o item da troca. O mínimo é a soma dos produtos já com promoção, sem entrega e sem a troca; o mínimo da entrega é conferido depois do desconto. Datas inclusive, pelo dia do calendário em São Paulo (01h já é o dia seguinte).
- **Troca:** no máximo 1 por pedido e com pelo menos 1 item pago. Produto com escolha obrigatória não pode ser recompensa.
- **Ganho:** só pedido do site criado com os pontos ligados, depois de fechado, sobre os produtos cobrados (sem entrega), para baixo. Pedido feito antes da conta só credita depois da entrega de um pedido feito com a conta (o que a criou, ou um com a sessão dela: `fidelidade.com_conta`); conta sem `pedido_origem` (anterior a esta regra) não tem essa espera. Crédito e devolução saem ao consultar o saldo e a cada 10 min. Pedido cancelado devolve pontos e cupom; cancelar só o item da troca devolve os pontos.
- **No item:** `promo_id` é `cupom:<id>` ou `pontos:<id>`, então o valor entra no relatório de promoções.

## Cardápio público (cliente)

Sem autenticação. Usadas por `/cliente`.

| Método | Rota | Descrição |
|---|---|---|
| GET | `/api/public/config` | Só o que vem das Configurações, nada fixo no código: `restaurant_name`, `whatsapp`, `address` (vazios se não preenchidos), `delivery_zones` (bairros ativos: `id`, `name`, `fee`), `delivery_enabled` (falso sem bairro: só retirada), `pickup_enabled` (falso na noite só de delivery) `store_status` (aberto/fechado com o texto) e `online_pix_enabled` (falso até o Pix online existir e ser ligado) |
| GET | `/api/public/cardapio` | Só o que aparece na loja: chave "Mostrar na loja online" ligada (`site_visible`), disponível e que não seja adicional (ligado a uma escolha de outro produto ou em categoria de adicionais). Categorias só as que têm produto na loja. Produtos com `id, name, description, price, image_url, category_id, is_available, option_groups, accompaniment` (`price` é o preço do site, se preenchido; `accompaniment` = "batata 100 g" ou null) e categorias só com `id, name, icon`. Nas escolhas, só `id, name, required, max, show_if` e as opções com `id, name, price` (sem produto ligado nem estoque); opção ligada a produto sem saldo não aparece. Nenhum campo interno (custo, receita, tempo de preparo, item de balcão, histórico). Cada produto traz `combo` (o lanche pode virar combo) e a resposta traz `combo: {discount, drinks: [{id, name, menu_price, price, on_promo}]}`, com `price` já com o desconto do combo |
| GET | `/api/public/imagens/{id}` | Bytes da foto do produto, com `nosniff` e cache de 1 ano (o conteúdo de um id nunca muda). 404 se não existe |
| GET | `/api/public/cardapio/categorias` | Categorias (`id, name, icon`) |
| POST | `/api/public/pedido` | Cria pedido online `{customer_name, customer_phone, delivery_type ("retirada" ou "delivery"), address, delivery_zone_id, payment_method, voucher_brand, change_for, items}`; `payment_method`: `pix` (na maquininha), `credit`, `debit`, `voucher` (com `voucher_brand`: `alelo`, `pluxee`, `vr` ou `ticket`) ou `cash`; `card` só de páginas antigas; `pix_online` é recusado enquanto a chave estiver desligada. Cada item pode levar `choices` (`{group_id: [option_id]}`) `notes` (até 140) e `combo_drink_id` (bebida do "Transformar em combo": vira um item próprio com `combo: {item_id, name}`; 400 se a bebida saiu da loja ou o produto não vira combo). Escolha obrigatória faltando, a mais, inválida ou de opção que acabou: 400 com a mensagem. Entrega exige endereço e bairro ativo; a taxa é a do bairro (400 com a mensagem). Retirada em noite só de delivery: 409. Loja fechada: 409 "Fechado agora · abre …" e devolve `order_code` (`EM-0001`, para falar do pedido) e `tracking_token` (código secreto do link de acompanhar). Até 10 pedidos por hora por IP (429) |
| GET | `/api/public/pedido/{tracking_token}` | Pedido pelo código secreto: número, itens, total, forma de pagamento (`payment`) e etapa (`pending`, `preparing`, `ready`, `out_for_delivery`, `delivered`, `cancelled`), sem dados do cliente. O código `EM-0001` e qualquer outro código recebem 404 "Peça o link do seu pedido pelo WhatsApp.", sem dizer se o pedido existe. Até 600 consultas a cada 10 min por IP (429) |
| Socket.IO | namespace `/acompanhar` | O cliente conecta com `{codigo: tracking_token}` e só entra na sala do próprio pedido. Recebe o evento `mudou`, sem dados; a página busca o pedido de novo pela rota acima |

## Bot EMAÚS (teste)

Só admin. Veja [bot.md](bot.md). O WhatsApp está na seção seguinte.

| Método | Rota | Descrição |
|---|---|---|
| POST | `/api/bot/conversar` | `{mensagem, nome?, telefone?, tratamento?: irmao\|irma}`. Devolve `{texto, intencao, lanche, encaminhar_humano, ia}` |
| GET | `/api/bot/config` | Link da loja, categorias que contam como lanche (`padrao: true` = ainda não salvas), IA (`ia_ativa`, chave configurada, modelo) |
| PUT | `/api/bot/config` | `{link_loja, categorias_lanche, ia_ativa}`. Link vazio ou `http(s)://` |
| GET | `/api/bot/status` | `lanches_sem_referencia`, `referencias_nao_revisadas`, `referencias_fora_do_cardapio` |

## WhatsApp oficial (5B)

Veja [whatsapp.md](whatsapp.md). Webhook desligado por padrão (`WHATSAPP_BOT_ENABLED`).

| Método | Rota | Quem | Descrição |
|---|---|---|---|
| GET | `/api/whatsapp/webhook` | Meta | Verificação (`hub.mode`, `hub.verify_token`, `hub.challenge`). 403 token errado ou não configurado. Funciona com o bot desligado |
| POST | `/api/whatsapp/webhook` | Meta | Mensagens e status. Exige `X-Hub-Signature-256` válida (401). Bot desligado: 200 `{"ligado": false}`, sem guardar nem responder |
| POST | `/api/whatsapp/simular` | admin | `{telefone, nome?, texto?, tipo: text\|audio\|image}`. Mesmo caminho do webhook, sem enviar nada. Funciona desligado |
| GET | `/api/whatsapp/status` | admin, caixa | `config` (só o que está configurado, sem valores), `aguardando`, `retencao_dias` |
| GET | `/api/whatsapp/conversas` | admin, caixa | Quem espera atendente primeiro. Inclui `janela_aberta` (24 h da Meta) |
| GET | `/api/whatsapp/conversas/{id}/mensagens` | admin, caixa | Mensagens da conversa. Zera as não lidas |
| POST | `/api/whatsapp/conversas/{id}/assumir` | admin, caixa | Modo humano com o usuário logado como atendente |
| POST | `/api/whatsapp/conversas/{id}/responder` | admin, caixa | `{texto}`. Assume se preciso. 409 fora da janela de 24 h, 502 se a Meta recusar |
| POST | `/api/whatsapp/conversas/{id}/devolver` | admin, caixa | Volta ao bot |
| POST | `/api/whatsapp/conversas/{id}/encerrar` | admin, caixa | Volta ao bot e registra quem encerrou |

Socket.IO: `whatsapp_update` `{conversa_id, aguardando}`, só para admin e caixa.

## Pendente em outras branches

- **`feat/integracao-nostfood`:** rotas em `/api/integrations/nostfood/*` (webhook, status, simulação, ligação de produtos, não recebido, observações, cancelados no KDS, perdas). Veja [integracoes/nostfood.md](integracoes/nostfood.md).
- **`fix/cors-socket` (PR #4):** `CORS_ORIGINS` obrigatório e Socket.IO com token.
- **`fix/estoque-cmv` (PR #5):** unidade na receita, falhas de baixa visíveis e CMV com indicador de incompleto.
