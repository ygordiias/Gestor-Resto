# Pix online pelo Mercado Pago (plano, ainda sem código)

> **Situação em 26/12/2026: só pesquisa e plano.** Nada aqui está programado. O site esconde a opção (`PIX_ONLINE_PRONTO = False` em `backend/cobranca.py`). As decisões do dono estão pendentes; este texto descreve o caminho recomendado. Documentação oficial lida em 26/12/2026.

O cliente paga o pedido do `/pedir` por Pix, com QR Code ou copia e cola, sem sair da página do pedido. Não há cartão online.

## API escolhida: Orders (`/v1/orders`)

O Mercado Pago tem duas APIs que criam Pix: Orders e Payments (`/v1/payments`, com `payment_method_id: "pix"`). O plano usa a **Orders**: a notificação traz o status, e cancelar e reembolsar ficam na mesma API.

## Que dados saem e entram

### Saídas: do Gestor para `https://api.mercadopago.com`

Uma única função de saída, com lista fixa de rotas e campos, como na [NostFood](nostfood.md).

| Método | Rota | Campos enviados | Quando sai |
|---|---|---|---|
| POST | `/v1/orders` | `type: "online"`, `processing_mode: "automatic"`, `external_reference` (id do pedido), `total_amount`, `transactions.payments[0]`: `amount`, `payment_method: {id: "pix", type: "bank_transfer"}`, `expiration_time: "PT30M"`; `payer.email` | Cliente confirma o pedido com Pix online |
| GET | `/v1/orders/{id}` | nenhum | Depois de cada webhook e na conferência dos pendentes |
| POST | `/v1/orders/{id}/cancel` | nenhum | Pedido cancelado, ou cliente troca a forma, antes de pagar |
| POST | `/v1/orders/{id}/refund` | vazio (total) ou `transactions: [{id, amount}]` (parcial) | Reembolso autorizado com PIN |

- Todo POST leva `X-Idempotency-Key`. A chave é gravada no banco **antes** da chamada; se a rede cair, a repetição usa a mesma chave e não cria outra cobrança.
- `external_reference` aceita até 64 caracteres, só letras, números, `-` e `_`: o id do pedido serve e não identifica o cliente.
- `payer.email` é obrigatório. Nome, telefone, endereço e itens não são enviados.

### Resposta usada

`transactions.payments[0].payment_method` traz `qr_code` (copia e cola), `qr_code_base64` (imagem) e `ticket_url`. Até o pagamento, o status é `action_required` / `waiting_transfer`.

### Entrada: `POST /api/integrations/mercadopago/webhook`

Sem login, só com assinatura válida. Evento **Order (Mercado Pago)**.

1. Lê `x-signature` (`ts=…,v1=…`), `x-request-id` e o `data.id` **da URL** (query), não do corpo.
2. Monta `id:<data.id em minúsculas>;request-id:<x-request-id>;ts:<ts>;`. Valor ausente sai do texto.
3. Calcula HMAC-SHA256 em hexadecimal com a chave secreta e compara com `v1` em tempo constante. Diferente: 401. Sem chave configurada: 503.
4. Grava o evento e responde 200. O Mercado Pago espera 22 segundos; sem resposta, repete a cada 15 minutos e, depois da terceira tentativa, com intervalo maior.
5. Em segundo plano, consulta `GET /v1/orders/{id}`. **Só essa resposta marca o pedido como pago.** O corpo do webhook nunca é usado como prova.

O pedido só vira pago se tudo bater: `status = processed`, `status_detail = accredited`, `external_reference` igual ao pedido, id igual ao gravado e valor pago igual ao cobrado. Qualquer diferença vira aviso no Caixa.

## Fluxo

```mermaid
sequenceDiagram
    participant C as Cliente (/pedir)
    participant G as Gestor
    participant MP as Mercado Pago
    participant X as Caixa e cozinha

    C->>G: pedido com pix_online
    G->>MP: POST /v1/orders (X-Idempotency-Key)
    MP-->>G: qr_code, qr_code_base64
    G-->>C: página do pedido com QR e contagem
    G-->>X: Caixa vê PIX PENDENTE (cozinha ainda não)
    C->>MP: paga no banco
    MP->>G: webhook assinado
    G-->>MP: 200
    G->>MP: GET /v1/orders/{id}
    MP-->>G: processed / accredited
    G-->>C: Pagamento confirmado
    G-->>X: som, PAGO VIA PIX, pedido entra na cozinha
```

## Status

| Mercado Pago | No Gestor | O que a equipe lê |
|---|---|---|
| `action_required` / `waiting_transfer` | `pending` | PIX PENDENTE — aguardando pagamento |
| `processed` / `accredited` | `paid` | PAGO VIA PIX — NÃO COBRAR NADA DO CLIENTE |
| `processed` / `partially_refunded` | `paid`, com o valor devolvido | PAGO VIA PIX, com a devolução no detalhe |
| `canceled` ou `failed` / `expired` | `expired` | PIX VENCIDO |
| `refunded` | `refunded` | PIX DEVOLVIDO |
| `charged_back` | `disputed` | Aviso ao admin |

## Prazos e regras oficiais

| Regra | Valor | Fonte |
|---|---|---|
| Validade do Pix | padrão 24 h, mínimo 30 min, máximo 30 dias | [Pix](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-integration/websites/pix) |
| Cancelamento | só em `action_required` | [Reembolsos e cancelamentos](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/refunds-cancellations) |
| Reembolso | até 180 dias da aprovação, total ou parcial, com saldo na conta | [Reembolsos e cancelamentos](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/refunds-cancellations) |
| Reenvio do webhook | 22 s de espera, repete a cada 15 min | [Webhooks](https://www.mercadopago.com.br/developers/pt/docs/your-integrations/notifications/webhooks) |
| Taxa do Pix | 0,99%, dinheiro na hora | [Checkout](https://www.mercadopago.com.br/ferramentas-para-vender/check-out) |

## Variáveis de ambiente (Render, backend)

| Variável | Uso |
|---|---|
| `PIX_ONLINE_ENABLED` | `true` mostra o Pix no site. Padrão: desligado |
| `MERCADOPAGO_ACCESS_TOKEN` | Credencial do servidor. Nunca no código, no log ou na resposta da API |
| `MERCADOPAGO_WEBHOOK_SECRET` | Assinatura secreta do webhook. Mesma regra |

O dono cadastra os valores no Render. Desligar a chave tira a opção do site, mas o webhook, a conferência e o reembolso continuam para os Pix já criados.

## Testes

- Com o Access Token de **teste**, `payer.first_name: "APRO"` cria a ordem em `action_required` e o Mercado Pago a aprova sozinho ([teste de Pix](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/integration-test/pix)).
- O exemplo oficial de teste volta com `qr_code_base64` vazio: a tela precisa funcionar só com o copia e cola.
- O painel do Mercado Pago simula, mostra e reenvia notificações ([notificações](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/notifications)).
- Testes automáticos usam respostas gravadas e não chamam o Mercado Pago.

## A confirmar com a conta de teste

- A página do Pix proíbe o `expiration_time` da **ordem** no modo automático, mas aceita o da **transação**. O plano usa o da transação.
- Se `payer.email` aceita um endereço da loja no lugar do e-mail do cliente.
- Se a resposta de `GET /v1/orders/{id}` traz a taxa cobrada.

## Referências

- [Criar ordem](https://www.mercadopago.com.br/developers/pt/reference/online-payments/checkout-api/create-order/post) · [Consultar](https://www.mercadopago.com.br/developers/pt/reference/online-payments/checkout-api/get-order/get) · [Cancelar](https://www.mercadopago.com.br/developers/pt/reference/online-payments/checkout-api/cancel-order/post) · [Reembolsar](https://www.mercadopago.com.br/developers/pt/reference/online-payments/checkout-api/refund-order/post)
- [Status da ordem](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/status/order-status)
- [Pix na API de Payments](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-payments/integration-configuration/integrate-pix), a alternativa não escolhida
