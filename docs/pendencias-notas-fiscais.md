# Notas fiscais: o que falta (plano pausado)

Plano aprovado em 27/11/2026, em 4 PRs, na ordem 1, 2, 4, 3.
**Só o PR 1 foi feito** (PR #11, mergeado em 28/11/2026). Os PRs 2, 4 e 3 estão
pausados; este arquivo guarda o que falta para retomarmos.

## Situação hoje

- A emissão é **simulada**: `POST /api/invoices` só grava um registro com
  `status: "mock"`. Nenhuma API fiscal (PlugNotas, Focus, NFE.io…) é chamada e
  nenhum XML ou PDF é gerado.
- **`GET /api/invoices` mostra só 500 notas, sem ordem** (`backend/server.py`,
  `get_invoices`, `to_list(500)`). Na produção já são **1949 notas** (contagem
  de 27/11/2026): a tela Notas Fiscais esconde o resto sem avisar. O
  `GET /api/invoices/history` (paginado com `skip`) mostra todas.
- O número da nota é `NF-` + data e hora até o segundo: duas notas no mesmo
  segundo repetem o número, e nada impede várias notas para o mesmo pedido.
- Feito no PR 1: índices (`backend/db_indexes.py`), CPF mascarado nas respostas
  de `/api/invoices`, `taxApiKey` nunca devolvida por `GET /api/settings`,
  pedidos abertos sem o corte de 100.

## PR 2: listas sem limite fixo (próximo a fazer)

- Paginação por cursor opaco em `(created_at desc, _id desc)`, de 1 a 100 por
  página, com filtro de **data e hora** (fuso de São Paulo convertido para UTC).
- Usar em `GET /api/invoices` (tela ganha "Carregar mais"), vendas e pagamentos.
- Outros limites fixos que cortam sem aviso:
  - `GET /api/orders` (admin): `to_list(500)` sem ordem nem filtro de data;
  - `/api/productions/dashboard`: `to_list(5000)` sem data nem ordem (passar a
    exigir período);
  - alerta de risco de estoque: agregação com `to_list(500)`;
  - prévia do caixa da NostFood ("a cobrar" e "não recebido"):
    `to_list(200)` sem ordem (`backend/nostfood_integration.py`).
- Aproveitar as ideias do `order_history.py` da branch
  `feat/fechamento-ressalvas-historico` (não mergeada), corrigindo o cursor
  (ordem de gravação em vez da data da venda) e o filtro só por dia.

## PR 4: alerta de espaço e notas imutáveis

- Alerta de espaço: `dbStats` periódico (dados + índices) contra
  `ATLAS_STORAGE_QUOTA_MB` (**padrão 512**, configurável; o plano do Atlas
  ainda será confirmado). Aviso no Dashboard do admin com 70%, crítico com 85%,
  e tamanho por coleção.
- Notas nunca apagadas nem sobrescritas:
  - nenhuma rota de delete ou update livre;
  - status só avança (`mock` → `pending` → `issued` → `cancelled`), com filtro
    no status atual;
  - cancelamento como evento em `invoice_events` (só acrescenta);
  - índices únicos em `(serie, numero)` e na chave de acesso; uma nota ativa
    por pedido;
  - teste garantindo que não existe rota de delete;
  - opcional no Atlas: usuário do app sem `remove` nessas coleções.
- Número da nota por contador atômico; gravar quem emitiu.

## PR 3: exportação CSV

- `GET /api/exports/{invoices|sales|payments}.csv?start=&end=`, só admin,
  em streaming sobre o cursor (sem limite e sem carregar tudo na memória).
- Excel em português: separador `;`, vírgula decimal, BOM UTF-8. CPF mascarado.

## Fora do plano: emissão real de NFC-e

Depende de escolher o emissor. Precisa de: certificado A1, CSC e ID do CSC,
Inscrição Estadual e regime tributário; cadastro fiscal dos produtos (NCM,
CFOP, CST/CSOSN, origem, unidade, GTIN, CEST); regras com o contador (10% de
serviço, descontos, promoções, cortesias, forma de pagamento e troco); série e
numeração sequencial, homologação, retorno por webhook, contingência, DANFE
NFC-e com QR Code, cancelamento no prazo, inutilização; guarda do XML por 5
anos fora do MongoDB (no banco só chave, hash e link).
