# Regras de negócio

Regras como estão implementadas na `main` (commit `4bf940a`), com o arquivo e a função de onde saem. Onde o comportamento atual difere do que já foi decidido, ou parece um problema, há um **Ponto de atenção**. Esta documentação não muda nada no sistema.

## Comandas físicas (200 a 291)

Fonte: `backend/physical_tabs.py`, `server.py` (`link_physical_tab`, `create_order`, `release_physical_tab`, `refresh_table_after_order`).

- A faixa vale de **200 a 291**, inclusive. Pode ser trocada por `PHYSICAL_TAB_MIN` e `PHYSICAL_TAB_MAX`. Valor inválido (não inteiro, menor que 1 ou máximo menor que mínimo) volta para 200 a 291.
- O frontend lê a faixa em `GET /api/tabs/config`: nenhum número fica fixo na tela.
- No startup, o servidor cadastra as comandas da faixa que ainda não existem. Nunca altera nem apaga uma comanda existente nem o vínculo dela. O script `backend/scripts/criar_comandas_faltantes.py` faz o mesmo sob demanda.
- **Uma comanda, um pedido aberto.** O vínculo com a mesa é atômico: se duas pessoas tentam abrir a mesma comanda ao mesmo tempo, só uma consegue; a outra recebe 409 "Comanda já está em uso".
- Não dá para abrir comanda em mesa em limpeza, nem número fora da faixa.
- Pedido com comanda física nunca é misturado com outra comanda. Para lançar itens, a comanda precisa estar vinculada à mesa antes (409 caso contrário).
- Se a mesa tem alguma comanda física aberta, não dá para lançar item "solto" na mesa: o garçom precisa escolher a comanda (409).
- Ao fechar ou cancelar o pedido, a comanda é liberada (`active_order_id` e `table_id` voltam a vazio).
- A mesa só volta a **disponível** quando não sobra nenhum pedido aberto nela. Também não dá para liberar, reservar ou pôr em limpeza pela tela uma mesa com pedido aberto (409).

**Ponto de atenção:** o evento Socket.IO `request_cleaning` põe a mesa em limpeza sem essa checagem (a rota HTTP `POST /api/tables/{id}/request-cleaning` checa).

## Número do pedido (Nº do Gestor)

- Todo pedido criado recebe `order_number` (1, 2, 3…) e `business_date`: mesa/comanda, balcão, online lançado no caixa, site (que continua com o `EM-0001`) e NostFood (`backend/order_numbers.py`).
- A numeração é por **dia de operação**, não por dia do calendário: o contador recomeça às **05:00** (São Paulo). Pedidos entre 00:00 e 04:59 continuam a numeração da noite anterior. O horário fica em Configurações › Operação (`business_day_start_hour`, de 0 a 23).
- O contador é atômico e o par (data de operação, número) é único. Se a criação falhar depois de pegar o número, ele é pulado. Pedido da NostFood já importado nunca pega número de novo: o Gestor confere se ele existe antes de pegar o número.
- Nas telas (`frontend/src/lib/orderIdentity.js`, `OrderHeader`):
  - mesa/comanda, balcão e site: **Nº 152** grande; embaixo "Mesa 5 · COMANDA 210" (ou Balcão/Delivery/Retirada); site mostra também o `EM-0001`;
  - NostFood, iFood e 99: o código curto da plataforma grande ("99 #252001"); o número completo (`external_order_number`) menor embaixo; depois o Nº do Gestor. Sem código curto, o número completo é o grande;
  - o nome do cliente vem sempre embaixo e nunca substitui o número;
  - pedido aberto antes deste campo existir mostra `#` + 6 primeiros caracteres do id.
- O primeiro pedido do iFood que chegar pela NostFood vai para o log (uma vez só, sem nome, telefone nem endereço), para conferir qual campo é o número do tablet.

## Taxa de serviço (10%) só no salão

Fonte: `server.py` (`Order`, `create_order`, `create_online_order`, `create_public_order`), `financial_modules.py`.

- Pedido do salão nasce com `service_fee_percentage = 10`. `service_fee = subtotal × 10%` e `total = subtotal + service_fee`.
- Pedido online **não tem 10%**: o lançamento manual (iFood, 99Food, outro), o cardápio público e a NostFood gravam `service_fee_percentage = 0`.
- A cada item lançado, cancelado, marcado como cortesia ou com desconto, subtotal, taxa e total são recalculados no servidor (`order_billing.totals`). No fechamento, o valor cobrado é sempre o total gravado no banco, nunca o enviado pelo navegador.
- **Os 10% saem do valor cobrado**: já sem cortesias, descontos manuais e promoções. Delivery, pedido online e NostFood nunca têm 10%. Item cancelado não soma.
- **Item de balcão não paga os 10%**, mesmo lançado numa mesa ou comanda (`order_billing.fee_base_cents`). A venda avulsa de balcão nunca tem 10%.
- O relatório semanal (`GET /api/reports/service-fees/weekly`) mostra a taxa por dia, de segunda a domingo no horário de São Paulo, só com pedidos do salão fechados, não cancelados, não cortesia e com pagamento conciliado. Ele **não** calcula lucro nem divide a gorjeta entre a equipe.
- O relatório avançado separa `service_fee` das vendas de produto e considera taxa zero no online.

**Cliente que recusa a taxa:** admin ou caixa tira os 10% da comanda aberta, com motivo, e pode devolver enquanto ela não fecha (`backend/taxa_servico.py`). A lista sai no fechamento do caixa.

## Fechamento da comanda

Fonte: `server.py` (`close_order`, `_validate_close_payments`).

- Só admin e caixa fecham. Pedido online não usa esta rota (409): usa "Finalizar pedido online".
- Formas aceitas: `cash` (dinheiro), `pix`, `credit`, `debit`, `voucher` e `card` (antiga, mantida para histórico). Linhas de R$ 0,00 são ignoradas.
- Validação, em centavos, **antes** de gravar qualquer coisa (422 se falhar):
  - total maior que zero exige pelo menos um pagamento;
  - o pago não pode ser menor que o total;
  - **troco só sai do dinheiro**: o que passar do total não pode ser maior que o valor pago em dinheiro.
- Pedido em cortesia/permuta não exige pagamento.
- Fechamento, pagamentos e soma no caixa aberto (`total_sales`) acontecem numa **transação**: tudo ou nada. Se o banco não aceitar transação, a rota devolve 503 e não grava nada. Duplo clique ou outra aba: só o primeiro fecha, o segundo recebe 409.
- **Com pagamento parcial, o fechamento cobra só o que falta** (`total − paid_amount`) e só esse restante soma no `total_sales`. Comanda já zerada fecha sem pagamento novo.
- **O pagamento que fecha entra no pedido igual aos parciais**: soma em `paid_amount` e vai para `partial_payments` com `kind = "final"` (forma, valor já sem o troco, troco, autor, horário e `register_id`). Pedido fechado fica com Falta pagar = 0. Vale para mesa, comanda física e NostFood "Receber na entrega" (mesmo fechamento). Cortesia/permuta fechada não é pagamento e não mexe em `paid_amount`.
- O fechamento é condicionado à `billing_version` lida: se entrou item, desconto, cortesia ou pagamento parcial depois que a tela carregou, devolve 409 e não grava nada.
- Todo fechamento grava `closed_by_id` e `closed_by_name`. Quem tenta de novo recebe "Já fechado por <nome> às HH:MM" (`backend/fechamento.py`), e o estoque só baixa para quem ganhou o fechamento.
- **Fechar entrega os itens:** os que não estavam cancelados viram `delivered`, e o status que a cozinha tinha deixado fica em `status_before_close`. `ready_at` não é inventado. Pedido fechado não aceita mais mudança de status pela cozinha (409).
- **Histórico de pedidos** (`backend/historico_pedidos.py`): consulta dos fechados, sem editar nem reabrir. Telefone e endereço de pedido online somem depois de 90 dias.
- Cada pagamento grava `register_id` do caixa aberto, quem lançou e `kind` (`final` no fechamento, `partial` no pagamento parcial).
- Depois de confirmado: baixa de estoque dos itens que ainda não tiveram baixa (cortesia também), libera a comanda e a mesa e avisa as telas.

## Caixa

Fonte: `server.py` (`open_register`, `preview_cash_register`, `close_register`, `register_withdrawal`, `register_deposit`).

- **Um caixa aberto por vez.** O operador gravado é o usuário logado, não um nome digitado.
- Sangria (`withdrawal`) e reforço (`deposit`) exigem caixa aberto e motivo. A sangria pede também o [PIN de um administrador](#autorização-com-pin) e valor maior que zero; o movimento grava quem pediu e quem autorizou.
- **Dinheiro esperado na gaveta** = valor inicial + dinheiro recebido (já descontado o troco) + reforços − sangrias − troco que saiu com o motoboy e ainda não voltou.
- **Contagem da gaveta** obrigatória no fechamento; diferença pede justificativa (`backend/gaveta.py`).
- **Prévia** (`GET /api/cash-register/preview`): só leitura. Considera os pedidos fechados desde a abertura. Cancelados e cortesias ficam fora; pedidos online vão para um bloco separado por plataforma. Pagamento inconsistente vira aviso. Devolve um `preview_token` válido por 10 minutos, preso ao caixa, ao operador e ao conteúdo da prévia.
- **Fechamento** (`POST /api/cash-register/close`) só acontece se:
  - não houver nenhuma comanda do salão aberta;
  - o operador confirmar que imprimiu e conferiu a prévia (`printed_confirmed`);
  - o token da prévia for válido, do mesmo caixa e do mesmo operador;
  - os valores recalculados forem **idênticos** aos da prévia (qualquer venda, pagamento, sangria, reforço ou pedido online novo exige imprimir de novo);
  - não houver comanda sem pagamento ou com pagamento inconsistente.
- O relatório final (`closing_report`) fica gravado no caixa: formas de pagamento, vendas do salão, online por plataforma, total de todos os canais, quantidade de fechadas, canceladas e cortesias, valor das cortesias, troco, sangrias, reforços e dinheiro esperado.
- Prévia e relatório final trazem, **separados**, o concedido nos itens das vendas: `item_promo_total` (com `item_promo_by_name`), `item_discount_total` (desconto manual) e `item_courtesy_total` (cortesia de item). A cortesia do pedido inteiro continua em `courtesy_amount`.
- A prévia mostra em `open_partial_payments` quanto já foi pago em comandas ainda abertas (só informativo: com comanda aberta o caixa não fecha). Esse valor já somou no `total_sales` do caixa na hora do pagamento e entra nas formas de pagamento da conferência quando a comanda fechar.
- Pedidos online abertos **não** impedem o fechamento do caixa.
- Para destravar um caixa com comanda inconsistente há scripts com simulação por padrão: `diagnostico_caixa.py` (só leitura), `corrigir_comandas_caixa.py` e `ajustar_excesso_pagamento.py`.

## Repasse x caixa (pedidos online)

Fonte: `server.py` (`create_online_order`, `create_public_order`, `complete_online_order`, `preview_cash_register`, `close_register`).

O dinheiro do pedido de **plataforma** (iFood, 99, NostFood pago online) **não entra na gaveta**: vem depois, por repasse. O pedido do **próprio site** (`origin = "web"`, sem `external_source`) é pago à loja: fecha por `POST /api/orders/{id}/close`, com o caixa aberto e a forma de pagamento, sem 10%, e entra em `total_sales` (`settlement_status = "paid_at_register"`). Os do site fechados antes disso continuam como repasse (`pending_platform`). Nos relatórios ele segue no canal online/site.

Entrega do site (`backend/troco_delivery.py`, `backend/cobranca.py`), no painel **Entregas** do Caixa:

- "Saiu para entrega" registra a saída e, em dinheiro, tira o troco da gaveta. "Motoboy voltou" recebe e fecha o pedido na forma escolhida, ou em outra se o cliente mudou na porta.
- O aviso de cobrança é sempre **texto**, igual no Caixa, na comanda impressa e no painel: "COBRAR R$ 37,00 — crédito na maquininha", "COBRAR R$ 37,00 — voucher Alelo", "COBRAR R$ 37,00 — dinheiro, levar troco para R$ 100,00 (troco R$ 63,00)".
- O valor a cobrar é o total menos o já pago, calculado no servidor. Ninguém digita.
- O acerto do motoboy separa cada forma, e o voucher por bandeira. No fechamento do caixa, os vouchers somam num total só.

- Pedidos online ficam na mesma coleção `orders`, com `source = "online"` e `platform`/`origin` (`ifood`, `99food`, `other` ou `web` para o cardápio público).
- O caixa finaliza o de plataforma com `POST /api/orders/{id}/complete-online`, que:
  - recusa pedido do próprio site;
  - recusa pedido cancelado, cortesia ou que já tenha pagamento no caixa;
  - dá baixa no estoque dos itens;
  - fecha o pedido com `settlement_status = "pending_platform"`, `settlement_gross = total` e `settlement_net = null`.
- No caixa, o online aparece separado (`online_completed` e `online_open` por plataforma) e soma só no `gross_total_all_channels`. Não entra em `total_sales` nem no dinheiro esperado.
- O relatório avançado avisa que valor online é "pedido concluído", não "repasse recebido".

**Pontos de atenção:**
- Não existe rota para registrar o repasse recebido (`settlement_net` fica sempre `null`) nem conciliação com o extrato das plataformas.
- A branch `feat/integracao-nostfood` trata isso para a NostFood ("cobrar na entrega" entra pelo fechamento normal e "Não recebido" vira perda).

## Autorização com PIN

Fonte: `backend/autorizacao.py`. Tela: `components/Autorizacao.js` e `components/PinAdmin.js`.

- **Pedem motivo e PIN:** cancelar item, cancelar comanda, estornar pagamento parcial, cortesia (item ou comanda inteira), desconto acima de 10%, sangria, exceção de limite de funcionário, estorno de consumo de funcionário e "Não recebido". Desfazer cortesia e tirar os 10% não pedem.
- **Admin ou superadmin logado não digita PIN:** só o motivo. Mas precisa já ter criado o dele (senão a rota devolve 428 e a tela abre a criação).
- **PIN:** 4 a 6 números, sem repetição (0000) nem sequência (1234), único entre os admins ativos. Cada um cria o seu com a senha da própria conta. É obrigatório criar ao entrar; quem já estava logado vê o aviso "Crie seu PIN de autorização".
- **5 erros bloqueiam o aparelho por 5 minutos** e avisam o superadmin na tela. Trocar de aparelho não resolve: 10 erros na mesma conta também bloqueiam por 5 minutos. Acertar zera a contagem.
- **Só o superadmin zera o PIN** de um admin (Usuários › PIN › Zerar). Rebaixar, desativar ou reativar a conta também apaga o PIN.
- **Transição:** enquanto nenhum admin ativo tem PIN, a autorização aceita e-mail e senha de um admin. O primeiro PIN criado desliga isso de vez (`settings`, `_id: authorization`), mesmo que ele seja zerado depois.
- Trocar a `SECRET_KEY` do servidor invalida todos os PINs: cada admin precisa trocar o seu em Usuários.

## Cancelamento

Fonte: `server.py` (`cancel_order_item`, `cancel_order`, `quick_cancel_order`).

| Tipo | Rota | Quem autoriza | Regra de estoque |
|---|---|---|---|
| Item (total ou parcial) | `PATCH /api/orders/{id}/item/{item}/cancel` | PIN de um admin, mais motivo (admin, caixa ou garçom pede) | Se o item ainda não teve baixa, nada a devolver. Se já teve, o operador escolhe: `restore_stock = true` devolve só a quantidade cancelada; `false` mantém a baixa (perda) |
| Comanda inteira | `PATCH /api/orders/{id}/cancel` | PIN de um admin, mais motivo (admin, caixa ou garçom pede) | Itens sem baixa nunca terão baixa. Itens já entregues **não** são devolvidos |
| Rápido | `POST /api/orders/{id}/cancel-quick` | Perfil admin, com motivo | Só se todos os itens ainda estão `pending` (nenhum entrou em preparo), então não há baixa |

- Só pedido **aberto** pode ser cancelado: comanda fechada é somente leitura.
- Unidade já paga (pagamento parcial por itens) não é cancelada, e a comanda com qualquer valor pago não é cancelada nem vira cortesia/permuta inteira: estorne o pagamento antes (409). O total nunca fica abaixo do que já foi pago.
- Cancelamento parcial divide a linha: a original fica com a quantidade restante e uma nova linha `cancelled` guarda a parte cancelada, com motivo, preço original, quem autorizou, quem operou, data e se o estoque foi devolvido.
- Cancelamento de comanda inteira grava `cancelled_by_*` (admin que autorizou), `cancelled_by_cashier_*` (quem operou) e `cancellation_reason`, e libera comanda e mesa.
- Pedido cancelado fica fora das vendas do caixa (contado em `cancelled_orders`), da taxa semanal e do relatório avançado.

**Pontos de atenção:**
- O cancelamento rápido não pede motivo nem grava quem cancelou.
- `GET /api/reports/sales`, `GET /api/reports/profit` e `GET /api/reports/sales-by-table` **contam pedidos cancelados** (estão fechados). A correção de `sales` e `profit` está na branch `feat/integracao-nostfood` (commit `f534d3b`).

## Cortesia

Fonte: `order_billing.py` (`mark_courtesy`, `unmark_courtesy`, `merge_back`), `server.py` (`mark_item_courtesy`).

- **Cortesia de item:** admin, ou caixa com o PIN de um admin, com motivo obrigatório, em comanda aberta. Grava quem marcou (`courtesy_by_*`) e quem autorizou (`courtesy_approved_by_*`). Desfazer não pede PIN. O preço vai a zero e os totais são recalculados (os 10% caem junto). O item **continua consumindo estoque**.
- **Por quantidade:** `quantity` escolhe quantas unidades. Em 3 lanches, marcar 1 divide a linha em 2 cobrados + 1 cortesia (a linha nova guarda `split_from`). Sem `quantity`, vale a linha inteira.
- Grava `courtesy_original_price` (o preço que seria cobrado), `courtesy_reason`, `courtesy_by_id/name` e `courtesy_at`.
- **Desmarcar** devolve o preço guardado (regra do PR #8; sem preço guardado, usa o cadastro) e junta a linha de volta na de origem quando as duas ficaram iguais (2 + 1 volta a 3).
- Item com desconto manual que vira cortesia: o desconto sai e a cortesia guarda o preço sem ele (o cheio, ou o da promoção).
- Unidade já paga não vira cortesia.
- Cortesia de item tem total próprio no pedido (`item_courtesy_total`), separado do desconto e da promoção. O relatório avançado não conta item em cortesia nos produtos mais vendidos.

## Desconto por item

Fonte: `order_billing.py` (`apply_discount`, `remove_discount`), `server.py` (`apply_item_discount`, `remove_item_discount`).

- `PATCH /api/orders/{id}/item/{item}/discount` com `type` (`percent` ou `value`, que é R$ por unidade), `value`, `reason` (obrigatório) e `quantity` opcional (divide a linha como na cortesia). Só comanda/mesa do salão aberta.
- **Caixa dá até 10%.** Acima disso, só admin: admin logado, ou o PIN de um admin. O item grava quem deu (`discount_by_*`), quando (`discount_at`), o % equivalente e quem autorizou (`discount_approved_by_*`).
- 100% ou mais é recusado: isso é cortesia.
- `DELETE` na mesma rota tira o desconto (volta ao preço cheio, ou ao da promoção) e junta a linha de volta. Linha com unidade paga não perde o desconto sem estorno.
- `unit_price` é sempre o preço **cobrado**; o preço cheio fica em `discount_original_price`. Total próprio no pedido: `item_discount_total`.

## Pagamento parcial

Fonte: `order_billing.py` (`items_share_cents`, `settle_change`), `server.py` (`create_partial_payment`, `reverse_partial_payment`).

- `POST /api/orders/{id}/partial-payments`: recebe **parte** da conta, por valor (`amount`) ou por itens (`items: [{item_id, quantity}]`, valor dos itens + 10%), em uma ou várias formas (`payments`). Só salão, com caixa aberto, valor maior que zero e no máximo o que falta pagar. As formas seguem a regra do fechamento (troco só do dinheiro); o troco sai da linha em dinheiro, então os pagamentos gravados somam exatamente o valor recebido.
- A comanda fica aberta com `paid_amount` ("Pago") e "Falta pagar" (`total − paid_amount`) até zerar. Cada pagamento entra em `partial_payments` do pedido e em `db.payments` (`kind = "partial"`, forma, valor, autor, horário e `register_id`) e soma no `total_sales` do caixa **na hora**, tudo numa transação.
- Por itens: a unidade paga fica em `paid_quantity` e não pode ser paga de novo, cancelada, nem receber desconto ou cortesia. Os últimos itens levam o resto exato (sem sobrar centavo do arredondamento dos 10%).
- **Estorno** (`POST .../partial-payments/{pid}/reverse`): só admin (logado ou com o PIN), motivo obrigatório, só com a comanda aberta. Os pagamentos saem de `db.payments` para `db.payment_reversals` (com motivo, autor e horário), o valor sai do `total_sales` e do `paid_amount`, e as unidades pagas voltam a ficar livres. A entrada no pedido fica marcada `reversed` (histórico).
- Mesa com várias comandas: cada comanda tem seu próprio pago e falta pagar.
- Toda mudança de cobrança (item novo, cortesia, desconto, cancelamento de item, parcial, estorno, fechamento) grava condicionada à `billing_version` do pedido: se outra pessoa mudou a comanda no meio, devolve 409 e nada é gravado.

## Caixa: balcão, dividir a conta, calculadora, juntar e transferir

Fonte: `server.py` (`cashier_add_items`, `create_counter_sale`, `split_bill`, `merge_order`, `transfer_table`, `merge_table`), `order_billing.py` (`fee_base_cents`, `split_parts`), `order_moves.py`. Regras definidas pelo dono em 06/12/2026.

- **Item de balcão** (cadastro do produto, "Item de balcão"): água, trufa e afins. Já nasce entregue, não aparece em Cozinha, Bar nem Churrasqueira e não paga os 10%. A marca vem sempre do cadastro, também nos pedidos do garçom, do online e do site. A baixa de estoque acontece no fechamento, como nos demais itens.
- **Caixa lança itens** numa mesa ou comanda aberta (`POST /api/orders/{id}/items`): nome, preço e tipo vêm do cadastro, com as promoções do salão. Itens comuns vão para as telas de preparo; cada item guarda quem lançou (`added_by`).
- **Venda avulsa de balcão** (`POST /api/orders/counter`): sem mesa e sem comanda, sem 10%, com Nº do pedido e promoções do canal "balcão". Exige caixa aberto; a tela abre a cobrança na hora e ela fecha pelo fluxo normal.
- **Dividir em N pessoas** (`POST /api/orders/{id}/split`): divide o que **falta pagar** (já com os 10%) em partes iguais; o centavo que sobra vai para a 1ª parte (100,01 em 3 = 33,35 + 33,33 + 33,33). A divisão fica gravada na comanda. Cada parte é paga como pagamento parcial (`split_part`), em uma ou mais formas; parte paga não pode ser paga de novo; a última parte vai para o fechamento normal. Se a conta mudar depois da divisão (item novo, desconto...), o caixa precisa dividir de novo. O estorno de uma parte a devolve para "a pagar".
- **Calculadora** no caixa (botão ou F2) e campo **"Recebido em dinheiro"**, que mostra o troco. O valor registrado no caixa continua sendo o devido.
- **Juntar comandas** (`POST /api/orders/{id}/merge`, caixa e admin): itens e pagamentos parciais vão para a comanda de destino, marcando de onde vieram (`moved_from`); os pagamentos em `db.payments` passam a apontar para o destino. Vale o Nº da comanda de destino. A comanda de origem sai de `orders` (não conta em venda, fechamento nem relatório), fica arquivada em `merged_orders` e libera a comanda física. **Taxas diferentes** (uma com 10% e outra sem) bloqueiam até igualar. Tudo numa transação.
- **Transferir mesa** (`POST /api/tables/{id}/transfer`, caixa, admin e garçom): todas as comandas da mesa vão para uma mesa **livre**; a mesa de origem fica livre. Fica registrado em `table_moves`.
- **Juntar mesas** (`POST /api/tables/{id}/merge`, caixa e admin): os pedidos vão para uma mesa ocupada. Comandas físicas continuam separadas; pedidos sem comanda viram um só (com a mesma regra de taxa). Uma mesa não mistura comanda física com pedido sem comanda.

## Promoção gerencial

Fonte: `promotions.py`, `server.py` (`/api/promotions`, `_apply_launch_promotions`, `promotions_report`).

- **Só admin** cria, edita, liga e desliga (Configurações › Promoções). Campos: nome, desconto em % ou R$ por unidade, o que pega (categorias e/ou produtos), período (início e fim, inclusive), opcionalmente dias da semana e faixa de horário (pode passar da meia-noite: 01h de quarta ainda é a faixa de terça), e canais: salão, balcão (pedido "Outro" lançado no caixa) e cardápio próprio.
- **Nunca vale para NostFood, iFood ou 99:** o preço vem da plataforma.
- Vale para o item **no lançamento**: o item guarda `promo_original_price`, `promo_price` e `promo_name`, e mantém o desconto mesmo que a promoção acabe ou seja desligada depois. Editar a promoção também não muda item já lançado.
- Horário e dia da semana são os do restaurante (America/Sao_Paulo).
- Mais de uma promoção para o mesmo item: vale a de **maior desconto** (não acumula).
- **Desconto manual não acumula com promoção:** se a promoção já dá desconto igual ou maior, o desconto é recusado com aviso (vale a promoção); se o manual for maior, ele substitui a promoção na linha, com aviso. Tirar o desconto volta ao preço da promoção.
- Ligar/desligar não apaga nada: cada criação, edição e mudança de status vai para o `history` da promoção. Status: ativa (dentro do período), agendada, encerrada ou desligada.
- Os 10% são calculados sobre o valor cobrado, já com a promoção.
- Relatórios: total próprio no pedido (`item_promo_total`), separado do desconto manual e da cortesia; `GET /api/reports/promotions?start=&end=` dá o total concedido por promoção e por dia.

## Reservas

Fonte: `reservations.py`, `server.py` (`/api/reservations`, `/api/public/reservas`), telas Reservas (`ReservationsPage.js`) e `/reservar` (`reservar/ReservarPage.js`).

- **Agenda interna:** a equipe registra nome, telefone (opcional, com DDD: 10 a 13 dígitos), data, hora, pessoas, **ambiente** (Salão, Área externa, Calçada; obrigatório), mesa (opcional) e observação. Não dá para reservar em data passada.
- **Página pública `/reservar`** (link da bio): sem login. Nome, telefone (WhatsApp, obrigatório, 10 a 13 dígitos), pessoas, ambiente, data e horário (só dias e horários de funcionamento), observações e consentimento. O cliente escolhe o ambiente, nunca a mesa. Entra como **Pendente**. A página mostra a tolerância acima do botão e, depois de salvar, "Reserva enviada! Lembre-se: tolerância de N minutos. Vamos confirmar pelo WhatsApp." e o botão "Avisar no WhatsApp do EMAÚS" (número das Configurações; sem número salvo, o botão não aparece).
- **Horário de funcionamento:** é o horário único da loja (Configurações › Funcionamento, só admin), o mesmo do pedido pelo site; nunca vem do código. A tela Reservas só o mostra. Fechamento depois da meia-noite pertence à mesma noite (sexta 19h–01h). Horários oferecidos a cada `slot_interval_minutes` (padrão 30), da abertura até `last_slot_before_close_minutes` antes de fechar (padrão 60). Datas fechadas ficam numa lista. Pelo site: até 30 dias à frente, 2 h de antecedência e até 30 pessoas (configurável). Sem horário salvo, a página fica fechada.
- **Noite de operação:** a lista da equipe agrupa a madrugada com a noite anterior (a reserva de sábado 00h00 aparece na sexta, marcada "madrugada").
- **Quem faz o quê:** admin, caixa e garçom criam, editam e marcam **Chegou**. **Aprovar**, **Recusar**, **Cancelar** e **Não compareceu** só admin e caixa (garçom 403).
- **Status:** Pendente → Confirmada (aprovar, escolhendo a mesa) ou Recusada (motivo obrigatório). Confirmada → Chegou, Cancelada ou Não compareceu. Recusada, Chegou, Cancelada e Não compareceu são finais. Na tela o status aparece sempre escrito, com ícone.
- **Conflito de mesa:** outra reserva Confirmada ou Chegou na mesma mesa a menos da **janela** (padrão 90 min, configurável) dá 409. Pendente não tem mesa e não entra.
- **Capacidade do ambiente:** soma as pessoas das reservas Pendente, Confirmada e Chegou do mesmo ambiente a menos da janela (inclusive na virada do dia). Passou da capacidade: "Não temos lugar na <ambiente> nesse horário. Escolha outro ambiente ou horário." Grupo maior que a capacidade: "Para um grupo maior, escolha o salão." As mensagens nunca dizem quantos lugares restam. Capacidades configuráveis; padrão: Área externa 20, Salão e Calçada sem limite. Vale ao criar (site e equipe), editar e aprovar.
- **Forçar:** admin e caixa podem salvar ou aprovar com conflito de mesa ou acima da capacidade informando um motivo (`forced_conflict` / `forced_capacity` no `history`). Garçom não pode.
- **Chegou abre a mesa:** a mesa passa a Ocupada e o garçom vai para o lançamento. Mesa com comanda aberta fica como está, com aviso. Sem mudança automática por horário.
- **Aviso na tela de Mesas:** reserva confirmada nas próximas 2 horas (ou atrasada dentro da tolerância) mostra "Reserva 20:00" no cartão. Não bloqueia nada.
- **Tela Reservas:** filtro por status, faixa "N pedidos de reserva aguardando aprovação", ocupação por ambiente e horário (ex.: "20:00: 14 de 20") e configurações (admin), incluindo o ambiente de cada mesa (na aprovação, as mesas do ambiente pedido vêm primeiro).
- **Proteção da página pública:** só cria pedido pendente e não lista, não conta e não expõe nenhuma reserva, mesa ou ocupação. Limite de 5 pedidos por hora por IP (só o hash do IP vai para o banco, por 1 h), no máximo 2 pendentes por telefone, campo isca e tempo mínimo de 4 s de preenchimento (token assinado).
- **Aviso por WhatsApp** para operador e cliente: depois do PR do WhatsApp oficial (#21), em `reservations_notify.py`.
- Nada é apagado: tudo fica no `history` com quem fez e quando. Nome e telefone são dados pessoais: ver [`lgpd/inventario-de-dados.md`](lgpd/inventario-de-dados.md).

## Cortesia ou permuta do pedido inteiro

Fonte: `server.py` (`mark_order_comp`).

- `PATCH /api/orders/{id}/comp` com `is_comp` e `comp_reason` (obrigatório). Admin, ou caixa com o PIN de um admin. Grava `comp_by_*` e `comp_approved_by_*`.
- **Cortesia** e **permuta** usam a mesma marca (`is_comp`). A diferença fica só no texto do motivo (ex.: "Permuta: fotos do evento").
- Pedido `is_comp` não entra no faturamento: fica fora de `total_sales`, das vendas do relatório, da taxa semanal e do relatório avançado. No fechamento do caixa aparece em `courtesy_orders` e `courtesy_amount`.
- Não exige pagamento no fechamento, mas o estoque é baixado normalmente.
- Comanda com pagamento parcial não vira cortesia/permuta inteira: estorne antes.

- Só com a comanda aberta: pedido fechado é recusado (409), para não mudar relatórios do passado.

## Estoque

Fonte: `server.py` (`validate_stock`, `deduct_stock`, `restore_stock`, `check_stock_alert`, `create_production`).

### Tipos de item

`stock_type`: `raw_material` (matéria-prima), `semi_finished` (semiacabado, ex.: hambúrguer porcionado) e `finished_product` (produto pronto, ex.: lata de refrigerante). O item pode ter `name` próprio ou apontar para um produto do cardápio (`product_id`, modelo antigo). Unidades: `unit`, `kg`, `liter`, `gram`, `ml`.

### Quando a baixa acontece

A baixa acontece **uma vez por item** (marca `stock_deducted`), no primeiro destes eventos:

1. o item muda para `delivered` no KDS;
2. a comanda é fechada no caixa (itens que ainda não tiveram baixa, inclusive cortesia);
3. o pedido online é finalizado.

Itens cancelados antes da baixa nunca têm baixa.

### Como a baixa é calculada

- Produto **com receita** (`recipes`): baixa de cada ingrediente, quantidade da receita × quantidade vendida, somando ingredientes repetidos. Todos os saldos são conferidos antes; se faltar algum, nenhum é baixado.
- **Unidade do ingrediente** (opcional: g, kg, ml, L, un): a quantidade é convertida para a unidade do insumo (150 g num insumo em kg baixa 0,15). Sem unidade (receitas antigas), vale a unidade do insumo, como antes. A receita só é salva com unidade compatível com o insumo. A mesma conversão vale no custo e na devolução.
- Produto **sem receita**, mas com item de estoque ligado por `product_id`: baixa do próprio item.
- Produto sem receita e sem estoque: nada acontece.
- **Escolhas do item** (ex.: "+ batata + refri"): cada opção ligada a um produto do cadastro baixa esse produto do mesmo jeito (receita ou estoque próprio), na mesma quantidade do item. Ex.: 2 Amós "+ batata + refri" com Coca baixam 2 lanches, 2 batatas individuais e 2 Cocas. Cancelar o item com devolução devolve tudo.
- Item de estoque **excluído** não recebe baixa nem devolução e não gera alerta.

### Saldo insuficiente: nunca bloqueia

- Falta de saldo **nunca impede** venda, pedido, entrega no KDS ou fechamento. A baixa acontece mesmo assim e o estoque pode ficar **negativo**.
- Ao **lançar** (garçom, caixa, venda de balcão, pedido online manual), `validate_stock` só confere e devolve avisos em `stock_warnings` na resposta, somando o consumo de todos os itens (receita e estoque próprio). As telas mostram o aviso; o pedido do site só registra no log.
- Item de estoque com saldo negativo aparece na tela de Estoque no quadro **"Saldo negativo"** e com selo no cartão.
- **Falhas de baixa** (`stock_deduction_failures`): insumo inexistente, excluído ou com unidade incompatível não baixa (só aquele insumo; os outros da receita baixam). A falha é registrada com produto, insumo, tipo, operação (baixa ou devolução) e os últimos 10 pedidos, agrupada por produto + insumo + tipo enquanto não for resolvida. A tela de Estoque mostra o painel "Falhas de baixa" com contagem, último pedido e "Marcar resolvido".
- Falta de saldo **não** é falha (a baixa acontece). Produto sem receita e sem estoque também não gera falha: aparece como "sem custo" no CMV.
- Erro inesperado na baixa ao fechar a comanda fica registrado como `erro_inesperado` e nunca impede o fechamento; o item fica sem baixa.
- No lançamento, insumo com problema vira aviso em `stock_warnings` (sem registrar falha).
- Pedidos NostFood: a falta de saldo também baixa e deixa negativo; `stock_pending` fica só para item sem ligação ou erro inesperado.

### Baixa automática pelo nome (`estoque_auto.py`, `estoque_nomes.py`)

Roda junto com a baixa normal e só acrescenta o que ela não cobre; nada baixa duas vezes. O que saiu fica em `stock_auto` no item, por unidade, e a devolução usa esse registro.

- Item da NostFood sem ligação: acha o produto pelo nome e baixa a receita dele. Sem produto nem regra, continua pendente. Não muda estação nem nome do item.
- Bebida sem estoque ligado: baixa o produto acabado de mesmo nome (tamanho e "zero" precisam bater). Nome que serve para dois itens não baixa.
- Combo ("combo" no nome, ou marcado na tela): 1 refri em lata. A NostFood não informa o refri escolhido; vale o citado na observação ou o padrão.
- Adicional do app ("+ Batata frita + Coca-Cola lata"): cada parte baixa o seu item.
- Regra da casa (`stock_rules`): itens por unidade vendida, para salão e delivery. A receita tem prioridade no item que está nas duas. A regra não entra no CMV: o custo vem da ficha técnica.
- Entradas ficam em `stock_entries` (só inclusão, com desfazer); nomes aprendidos da nota, em `stock_aliases`.

### Exclusão lógica (cardápio e estoque)

- Só admin e superadmin (pelo token). Motivo obrigatório. Nada é apagado: o documento ganha `deleted`, `deleted_reason`, `deleted_by`, `deleted_at` e uma entrada em `deletion_history`; restaurar acrescenta outra entrada.
- **Loja online (`backend/site_catalog.py`):** cada produto tem a chave "Mostrar na loja online" (`site_visible`, ligada por padrão). Desligado, sai do `/pedir` e continua no salão e no caixa.
  - Produto ligado a uma escolha de outro produto, ou em categoria com nome de adicionais ("Adicionais", "Acréscimos", "Extras", "Complementos"), **nunca aparece sozinho**, mesmo com a chave ligada: só dentro do lanche. Vale também para bebida ligada como opção de combo.
  - O pedido do site recusa esses itens avulsos.
  - `scripts/diagnostico_cardapio_site.py` (só leitura) lista adicionais, prováveis itens de teste, duplicados e nomes sem acento.
- **Loja em seções:** a ordem vem de Cardápio › Categorias (setas; `sort_order`), categoria sem produto na loja não aparece. Promoção ativa do canal "cardápio próprio" aparece com selo PROMO e preço riscado, com a mesma conta do pedido.
- **Escolhas (`backend/product_options.py`):** cada grupo tem mínimo e máximo. Com máximo maior que 1, a mesma opção pode repetir (2x Bacon): soma no preço e baixa no estoque duas vezes.
- **Acompanhar pedido:** o site guarda no aparelho só o link secreto, o número e a hora dos 3 últimos pedidos. Somem 2 h depois de entregue/cancelado e, em qualquer caso, em 24 h. Enquanto o pedido está aberto, o andamento do link vem dos itens da cozinha.
- **Telefone no pedido online (`backend/telefone.py`):** obrigatório, celular (9 dígitos) ou fixo (8 dígitos) com DDD que existe; guardado só com dígitos. Caixa e admin veem no pedido, com botão do WhatsApp; garçom, cozinha, bar, churrasqueira e o link de acompanhar não recebem. Pedido antigo sem telefone continua igual.
- Produto excluído some do cardápio, do PDV, do site/bot (`/public/cardapio`), das vendas pelo caixa, do consumo de funcionários e do CMV. Pedidos antigos guardam nome e preço, então os relatórios não mudam.
- Insumo usado em receita mostra quais produtos o usam e pede confirmação. Excluído, ele sai das listas e alertas e deixa de receber baixa; as receitas continuam com o último custo dele e aparecem como "receita incompleta: <insumo> (excluído)".
- Custo unitário do estoque tem até 4 casas (R$ 0,0420 por grama).

### Alertas

- Quando um item fica **no mínimo ou abaixo** (`min_quantity`, padrão 5), o servidor emite `stock_alert` para as telas e monta uma mensagem de WhatsApp para o administrador. O envio ainda **não está integrado**: a mensagem só vai para o log.
- `GET /api/stock/risk-alerts` compara o saldo com o consumo médio dos últimos 7 dias.

### Produção

- `POST /api/productions` baixa os ingredientes e soma a quantidade produzida no item de saída. Por fórmula (`production_recipes`: rendimento × lotes) ou informando os ingredientes direto.
- Aqui a falta de saldo **bloqueia** (400): nada é baixado.
- O custo unitário do item produzido vira o **custo médio ponderado**: (saldo antigo × custo antigo + custo dos ingredientes) ÷ novo saldo.

## CMV

Fonte: `server.py` (`_compute_recipe_cost`, `get_product_cmv`, `cmv_report`).

Regras puras em `cmv.py`.

- **Origem do custo**, nesta ordem: (1) receita (`recipes`) com ingredientes; (2) senão, o item de estoque próprio do produto (`stock.product_id`), se tiver `unit_cost` > 0; (3) senão, o custo manual do cadastro (`products.cost`) > 0. O relatório mostra a origem (`receita`, `estoque`, `manual`).
- **Custo da receita** = soma de (quantidade convertida para a unidade do insumo × `unit_cost`).
- **Receita incompleta:** ingrediente com insumo excluído (mantém o último custo, nome com "(excluído)"), inexistente, com custo 0 ou unidade incompatível (esses três entram com custo 0) e aparece em `incomplete_ingredients` com o nome. Receita cujo total dá 0 fica "sem custo".
- **Sem custo:** `cost`, lucro e margens vêm `null` ("—" na tela) e o produto fica fora de CMV médio, margem média e mais lucrativo. Os cards mostram "X de N com custo". Não existe mais "margem 100%" para quem não tem custo.
- **Margem por canal** (Salão, Web/WhatsApp, 99, iFood) = preço − taxa da plataforma configurada no Financeiro − custo, em R$ e % do preço. Os 10% de serviço ficam de fora. Web/WhatsApp usa o preço do site (se preenchido) e soma o custo da batata inclusa.
- `GET /api/recipes/unit-check` lista receitas antigas com quantidade suspeita (ex.: 150 sem unidade num insumo em kg). Nada é corrigido automaticamente.
- A **ficha técnica** (`technical_sheets`, modo de montagem) é separada da **receita de custo** (`recipes`). Só a receita entra no CMV e na baixa.

**Pontos de atenção:**
- `GET /api/reports/profit` não usa o CMV: estima custo fixo de 35% das vendas.
- O custo por item dos pedidos NostFood (`nostfood_integration._item_unit_cost`) ainda usa só receita e custo manual (sem o item de estoque próprio).

## Consumo de funcionários

Fonte: `employee_credit.py`. Tela: Caixa › "Consumo de funcionários".

- Consumo de funcionário **não é venda**: não entra em vendas, nos 10% nem no faturamento, não baixa estoque e não vai para cozinha ou bar.
- Cada funcionário tem limite mensal e desconto percentual. O mês é o do **dia de operação** (virada às 05:00, igual ao Nº do pedido): um consumo à 01:00 do dia 1º conta no mês anterior.
- **Saldo do mês anterior:** há prazo até o dia 10 do mês seguinte (configurável na aba Cadastro, de 1 a 28). Dentro do prazo a tela só avisa: "saldo de novembro/2026 em aberto: R$ X, quitar até dia 10". A partir do dia seguinte ao prazo, com saldo em aberto, consumo novo é bloqueado. Saldo de dois meses atrás está sempre vencido.
- **Bloqueio por limite:** a mensagem mostra limite, usado, disponível e o valor do consumo.
- **Exceção:** consumo acima do limite ou com saldo vencido passa com liberação de um admin: o admin logado libera direto; o caixa chama um admin, que digita o PIN na hora, sem trocar de usuário. Motivo obrigatório. Teto: R$ 50,00 acima do limite no mês, por funcionário (configurável). Acima disso, só aumentando o limite no cadastro. O extrato mostra quem liberou e o motivo.
- **Quitação:** dinheiro, Pix e cartão (caixa ou admin, com caixa aberto) e desconto em folha (só admin). Quita os meses mais antigos primeiro; parcial vale. Dinheiro, Pix e cartão aparecem no fechamento do caixa em "Recebimentos de funcionários", separados por forma; só o dinheiro entra no esperado da gaveta. Desconto em folha não entra no caixa. O sistema **não** desconta do salário: o registro só anota o que foi descontado.
- **Consulta:** caixa e admin veem a visão geral de todos e o extrato de cada um, por período, com saldo corrido, impressão e CSV. Cadastro, limite, desconto e regras só o admin altera; o caixa estorna consumo com o PIN de um admin.
- **Relatório** (Relatórios › Consumo de funcionários, só admin; `employee_credit_report.py`): por período e funcionário, com uma linha por item, resumo por funcionário, itens mais consumidos e planilha `.xlsx`. Consumido e pago são do período; o saldo devedor é o de hoje, somando todos os meses. Consumo estornado aparece marcado e fica fora dos totais, mesmo que o estorno seja de outro dia (na visão geral do Caixa, o estorno é descontado no dia em que foi feito).
- Estorno de consumo preserva o histórico. Consumo e quitação são idempotentes pelo `request_id` (duplo clique não lança duas vezes).

## Pedidos online pelo cardápio público

Fonte: `server.py` (`create_public_order`, `generate_order_code`).

- Código sequencial `EM-0001`, `EM-0002`... para a equipe e para o cliente falar do pedido. Preço e nome sempre do cadastro (o que vem do navegador é ignorado).
- **Entrega ou retirada.** Entrega exige endereço e um **bairro** da lista de Configurações › Entrega (só admin cadastra, edita, desativa e exclui). A taxa de entrega é a do bairro; o valor enviado pelo navegador é ignorado. Cada bairro pode ter um tempo estimado. Na mesma tela ficam a chave da entrega, o pedido mínimo (só produtos, sem a taxa) e o maior troco que o motoboy leva; o servidor confere tudo. Entrega desligada ou sem nenhum bairro ativo, o site oferece **só retirada**, que nunca depende de bairro. Sem 10%.
- O pedido guarda uma cópia do bairro (`delivery_zone: {id, name, eta_minutes}`) e da taxa (`delivery_fee`): mudar a taxa ou excluir o bairro depois não altera pedidos feitos.
- Nome da loja, WhatsApp e endereço da `GET /api/public/config` vêm só das Configurações. Sem WhatsApp da loja, a confirmação do pedido não mostra o botão do WhatsApp (e avisa no console do navegador).
- O pedido vai direto para cozinha e bar e avisa o caixa (`new_online_order`).
- O cliente acompanha pelo **link secreto** (`tracking_token`, aleatório, 22 caracteres), que mostra número, itens, total, forma de pagamento e etapa, sem nome, telefone ou endereço. O código sequencial não abre nada: link antigo ou inventado mostra "Peça o link do seu pedido pelo WhatsApp."
- Limite por IP: 10 pedidos por hora e 600 consultas do acompanhar a cada 10 min (só o hash do IP vai para o banco, por até 1 h).
- O cardápio público só devolve nome, descrição, preço, foto, categoria, disponibilidade e as escolhas (nome e acréscimo de cada opção).

### Acompanhamento e forma de pagamento

Fonte: `backend/andamento.py`, `backend/cobranca.py`, `backend/avisos_pedido.py`, `frontend/src/cliente/pages/AcompanharPage.js`.

- **Etapas:** recebido → em preparo → pronto (retirada: "Pronto para retirar") → saiu para entrega → entregue, ou cancelado. Na entrega, "Entregue" só vem da volta do motoboy ou do fechamento, nunca do KDS.
- A página muda na hora, pelo Socket.IO, e consulta a cada 15 s como reserva. Em "pronto", "saiu para entrega" e "cancelado" ela avisa com destaque, som e vibração. Com o celular bloqueado ou a aba em segundo plano, o navegador pode calar o aviso; o iPhone não vibra pelo navegador.
- **Pagamento na entrega ou na retirada:** Pix com QR na maquininha ("COBRAR R$ X — Pix na maquininha"), crédito, débito, voucher (Alelo, Pluxee/Sodexo, VR ou Ticket) ou dinheiro, com troco até o máximo de Configurações › Entrega. Nenhuma forma vem marcada. Não há cartão online. O Pix online fica escondido até existir e ser ligado, e não substitui o Pix na maquininha ([plano](integracoes/mercadopago-pix.md)).
- **WhatsApp "seu pedido está pronto":** desligado por chave (`WHATSAPP_AVISO_PRONTO`), veja [whatsapp.md](whatsapp.md).

### Adicionais e escolhas do produto

Fonte: `product_options.py`. Editor: Cardápio › botão **Escolhas** de cada produto (só admin).

- Cada produto pode ter grupos de escolha. O grupo tem nome, se é **obrigatório**, quantas opções o cliente pode marcar ("escolhe até") e, se quiser, a opção de um grupo anterior que o faz **aparecer** (o grupo "Refrigerante" só aparece com "+ batata + refri").
- Cada opção tem nome, **acréscimo em R$** (0,00 se não muda o preço), e o produto que ela **baixa no estoque** (opcional).
- Dois modelos prontos:
  - **"Lanche com batata"** (site): um grupo opcional "Quer bebida?" com as bebidas do cadastro a R$ 6,00 cada (o admin apaga as que não são refrigerante e ajusta os valores). A batata vem inclusa no lanche (ver "Preço do site e batata inclusa").
  - **"Como você quer?"** (como na 99 e no iFood): "Só o lanche / + batata / + batata + refri" e o grupo "Refrigerante". Os acréscimos ficam em branco para o admin preencher; as batatas são ligadas ao produto da batata individual.
- "+ Bebida do cadastro" acrescenta uma bebida ligada ao produto, com o acréscimo da última bebida do grupo. "Copiar de outro produto" repete as escolhas em outro hambúrguer.
- **Refrigerante do estoque:** opção ligada a produto que controla estoque próprio (sem receita) e está com saldo zero ou negativo some do site. Se todas as opções de um grupo obrigatório somem, some também a opção que faz o grupo aparecer (sem refri com saldo, o site oferece só "Só o lanche" e "+ batata"). Grupo obrigatório sem nenhuma opção e sem condição tira o produto do site.
- **Preço:** produto + acréscimos, sempre do cadastro. Promoção do cardápio vale para o preço do produto; os acréscimos somam por cima.
- O servidor confere tudo de novo: obrigatório sem escolha, escolha a mais, opção que acabou e escolha em grupo que não aparece são recusados com a mensagem escrita (ex.: "Escolha uma opção em “Refrigerante” (Amós)").
- **Observação para a cozinha:** até 140 letras por item, no site.
- O item do pedido guarda a cópia das escolhas (`options`: grupo, opção, acréscimo, produto do estoque) e `options_total`. Mudar o cadastro depois não altera pedidos feitos.
- Cozinha, bar, churrasqueira, caixa e a pré-conta impressa mostram as escolhas por grupo ("Como você quer?: + batata + refri", "Refrigerante: Coca-Cola lata") e a observação. O acompanhar do cliente mostra os nomes das opções.
- Ainda não: escolhas no lançamento do garçom e no Caixa (o item sai sem escolhas, como antes), e o custo das opções no CMV.

### Preço do site e batata inclusa

- **Preço no site (delivery próprio)**, em Cardápio › Editar, opcional. Vazio: o site usa o preço de venda. O cardápio público, o pedido do site e o cálculo do servidor usam o preço do site; salão, garçom e caixa continuam com o preço de venda. Promoção do canal "cardápio" é calculada sobre o preço do site.
- **Acompanha no site (incluso no preço)**, em Cardápio › Editar, por produto (ex.: Batata 100 g). Em cada lanche do pedido direto, o servidor acrescenta esse produto a R$ 0,00 como "Acompanha: Batata 100 g": baixa no estoque e aparece na cozinha, na pré-conta e no acompanhar. O site escreve "Acompanha batata 100 g". Nunca nos pedidos do salão, garçom, caixa ou plataformas.
- **CMV:** o canal Web/WhatsApp usa o preço do site e soma ao custo o custo do acompanhamento incluso; se o acompanhamento não tem custo cadastrado, a margem do canal fica em branco. Os outros canais seguem com o preço de venda.


### Horário de funcionamento da loja

- Um só horário para o pedido pelo site (entrega e retirada) e para as reservas: Configurações › Funcionamento (`GET/PUT /api/settings/store-hours`, só admin). Cada dia da semana abre e fecha num horário ou fica fechado; há uma lista de datas fechadas. Fechamento depois da meia-noite pertence à mesma noite (sexta 19h–01h).
- **Dia só de delivery** (`delivery_only_days`): a loja abre no horário, mas o site não oferece nem aceita retirada, e `/reservar` não oferece nem aceita essa noite. A madrugada conta como a noite em que a loja abriu. A entrega precisa estar ligada e com bairro ativo.
- Fora do horário o site mostra, escrito, "Fechado agora · abre <dia> às <hora>" e **não recebe pedido** (`POST /api/public/pedido` responde 409 com o mesmo texto). Aberto, `GET /api/public/config` traz `store_status` com "Aberto agora · fecha <dia> às <hora>".
- Sem nenhum dia marcado, o site recebe pedidos a qualquer hora (como antes) e a página de reservas fica fechada.
- O horário que já estava nas reservas virou o horário da loja, sem precisar preencher de novo. Ao salvar, ele é gravado também nas configurações de reservas, para um rollback do deploy continuar com o mesmo horário.

## Notas de compra e lucro do mês

Fonte: `nota_compra.py`, `finance_module.py` (`/finance/purchases*`, `/finance/reports/result`), `finance_calc.month_result`.

- A nota de compra é uma despesa com `origem: "compra"`, `categoria_compra` (carne, pão, mercado...), `chave_nota` e `itens_nota`. As categorias de comida, bebida e embalagem entram em `insumos`; gás e manutenção, nas suas; limpeza e combustível, em `outros`.
- A chave da nota é única entre as despesas não canceladas (índice `expenses_chave_nota_unique`). Excluir a nota libera a chave.
- O QR normal da NFC-e não traz o valor: o servidor lê a página pública da SEFAZ-SP. O endereço é montado no servidor, nunca o que veio do QR. Sem resposta, o valor é digitado. NF-e (DANFE) e notas de outros estados trazem só a chave.
- **Lucro** = venda de produtos − taxa das plataformas − contas da casa − comida. A comida nunca é somada duas vezes: é vista pelo CMV (o que foi vendido × ficha) e, em outra conta, pelas compras (`insumos`).
- "Lucro" ou "prejuízo" só quando as contas possíveis concordam; se discordam, "no limite". O CMV precisa de 50% da venda com custo na ficha (o resto é estimado na mesma proporção); as compras precisam chegar a 15% da venda.
- Mês em andamento: vendas e compras até hoje; contas da casa na proporção dos dias. Os 10% e a taxa de entrega ficam fora.
- Os itens conferidos na nota dão entrada no estoque (`/estoque/entradas`) e o custo vira a média ponderada. Excluir a nota desfaz a entrada.

## Notas fiscais

- `POST /api/invoices` só **registra** a nota com status `mock`: não há emissor fiscal integrado (NF-e/NFC-e).
- O histórico (`/api/invoices/history`) busca o que existe no banco e não devolve o CPF.

## Tempo da cozinha (KDS)

- Cada **envio** de itens é um lote, com a hora gravada pelo servidor em cada item (`sent_to_kitchen_at`, `backend/kds_batches.py`). Cozinha e Churrasqueira mostram um cartão por lote; cor, "ATRASADO" e som usam a hora do lote. No Bar, cada bebida usa a hora do seu lote.
- Limites: 30 min para mesa e balcão, 45 min para pedido online. Atenção a partir de 70% do limite.
- Abrir a mesa ou a comanda não conta tempo. Avançar um cartão mexe só nos itens daquele envio.
- Pedido de plataforma conta de quando **entrou no Gestor**. A hora do app aparece no cartão só como informação.
- Item antigo, sem o campo: usa a hora de criação do item e, na falta dela, a do pedido, com "(estimado)" no cartão. Nada é reescrito no banco.
- Hora de **pronto** por item (`ready_at`), gravada pelo servidor na primeira vez que o item fica pronto (ou entregue, se pular essa etapa). Voltar para "em preparo" apaga a hora. O lote fica pronto com o último item (`kds_batches.batch_ready_at`). Pedido que a plataforma deu como pronto não tem a hora: não foi medido na cozinha.
- Relatório de tempo de preparo ainda não existe. Quando existir, deve usar `kds_batches.sent_at` e `ready_at`, as mesmas regras das telas.
