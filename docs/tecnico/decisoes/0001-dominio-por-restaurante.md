# 0001 — Endereço da loja online: um domínio por restaurante

- **Data:** 2026-12-10
- **Situação:** aceita

## Contexto

A loja online (pedido direto, sem iFood/99) vai ficar em `/pedir`. Hoje existe um só restaurante, a EMAÚS, e o endereço público é `gestorresto.com.br/pedir`. A intenção é vender o Gestor Restô para outros restaurantes.

## Decisão

1. A rota da loja é `/pedir`. A rota antiga `/cliente` redireciona para ela, para não quebrar links já enviados.
2. **Nenhum domínio fica fixo no código.** Os links (acompanhar pedido, mensagem do WhatsApp) são montados a partir do endereço em que a página foi aberta (`window.location.origin`). O número do WhatsApp, a taxa de entrega e os dados da loja vêm de `GET /api/public/config`, que lê as Configurações.
3. Por enquanto a loja fica em `gestorresto.com.br/pedir`.
4. Quando o Gestor for vendido, **cada restaurante terá o próprio domínio ou subdomínio** (por exemplo `pedir.restaurante.com.br` ou `restaurante.gestorresto.com.br`), apontando para a sua instalação. Cada domínio novo entra na `CORS_ORIGINS` do backend daquele restaurante.

## Consequências

- Trocar ou acrescentar um domínio não exige mudar o código, só o DNS, o Render e a `CORS_ORIGINS`.
- Os dados da EMAÚS (nome, WhatsApp, taxas, horários) ficam só no banco, nunca no código.
- O que um restaurante com vários domínios ou várias lojas no mesmo banco exigiria (multiempresa) fica para uma decisão futura.

## Atualização de 2026-12-29

A loja da EMAÚS passa a ter domínio próprio, `emausburguer.com.br`, com a loja na raiz (sem `/pedir`), num segundo site estático do mesmo repositório; `gestorresto.com.br` fica para a equipe, e lá a loja continua em `/pedir`. Com dois domínios, o `window.location.origin` do caixa daria ao cliente o link do domínio da equipe. Por isso o item 2 muda: o domínio do cliente fica em **um** arquivo, `frontend/src/lib/enderecoDaLoja.js`. Outro restaurante muda essa linha na sua instalação. O item 3 deixa de valer.
