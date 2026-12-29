"""Fidelidade do site: cupom de desconto e troca de pontos. Nasce desligado.

Desligado (settings/fidelidade), o pedido do site não muda em nada: `preparar` devolve None e
os campos `cupom` e `recompensa_id` são ignorados, como eram antes de existirem.

Regras:
- Tudo é decidido aqui, em centavos. O desconto e a troca entram nos ITENS com os campos
  `promo_*` (promotions.apply_to_item), então caixa e relatórios já entendem.
- Cupom: só percentual, sobre o preço da unidade já com os acréscimos. Pula item em promoção
  e o item da troca. Um uso por telefone (índice único em cupons_usos).
- Pontos: cada mudança de saldo tem a chave "<pedido>:<tipo>", gravada na conta junto com o
  saldo (`aplicados`), na mesma operação. Repetir a varredura, ou rodar duas juntas, não muda
  o saldo de novo. O extrato (`pontos_lancamentos`) tem índice único (order_id, tipo).
- O pedido leva `fidelidade.pontos_por_real` quando nasce com os pontos ligados: só esse pedido
  credita, e só depois de fechado. O fechamento do caixa não sabe que os pontos existem.
- Ordem: reserva cupom e pontos, depois grava o pedido. Falhou, devolve. Se o servidor cair no
  meio, a varredura devolve o que ficou sem pedido depois de ORFAO.
- Cadastro pela aba Pontos (`pontos_cadastros`) não prova que o telefone é da pessoa: fica pendente,
  sem saldo, e a resposta é a mesma para telefone com ou sem conta. Vira conta no primeiro pedido
  do site feito com essa sessão e esse telefone; sem pedido, some em 30 dias.
- Pedido feito antes da conta só credita depois da entrega de um pedido feito com a conta (o que a
  criou, ou um com a sessão dela, marcado com `fidelidade.com_conta`): criar conta com o telefone de outra pessoa não dá acesso aos pontos dela.
- PIN e telefone nunca vão para o log. O telefone aparece na URL das rotas de conta do Gestor,
  por isso o filtro do log de acesso.
"""
import asyncio
import hashlib
import hmac
import logging
import math
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from fastapi import Depends, HTTPException, Request
from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

import autorizacao
import limite_login
import order_billing as billing
import product_options
import promotions
import site_catalog
import telefone as fone

logger = logging.getLogger(__name__)
S = None  # módulo server; definido em registrar()
_tarefas = {}

SETTINGS_ID = "fidelidade"
PADRAO = {"cupons_ativo": False, "pontos_ativo": False, "pontos_por_real": 1}
SESSAO = timedelta(days=30)
MAX_ERROS_PIN = 5  # bloqueio de 15 min: limite_login.JANELA
ORFAO = timedelta(minutes=10)  # reserva sem pedido depois disso é devolvida
INTERVALO_SEGUNDOS = 600
EXTRATO = 20
_CODIGO = re.compile(r"[A-Z0-9]{3,20}")
_PIN = re.compile(r"[0-9]{6}")

# Por IP. O restaurante inteiro pode sair pelo mesmo IP.
LIMITE_CUPOM = (30, 600)
LIMITE_CONTA = (10, 3600)
LIMITE_CADASTRO = (10, 3600)
LIMITE_ENTRAR = (30, 900)
LIMITE_EU = (120, 600)

MSG_SESSAO = "Entre com seu telefone e PIN para usar os pontos."
MSG_PENDENTE = "Sua conta começa a valer no primeiro pedido pelo site. Depois dele você troca pontos."
MSG_PONTOS_OFF = "Os pontos não estão valendo agora."
MSG_ESGOTADO = "Este cupom esgotou."
MSG_USADO = "Você já usou este cupom."

INDICES = [
    ("cupons", [("id", ASCENDING)], "cupons_id_unique", {"unique": True}),
    ("cupons", [("codigo", ASCENDING)], "cupons_codigo_unique", {"unique": True}),
    ("cupons_usos", [("cupom_id", ASCENDING), ("telefone", ASCENDING)], "cupons_usos_cupom_telefone_unique",
     {"unique": True}),
    ("cupons_usos", [("order_id", ASCENDING)], "cupons_usos_order", {}),
    ("pontos_contas", [("telefone", ASCENDING)], "pontos_contas_telefone_unique", {"unique": True}),
    ("pontos_lancamentos", [("order_id", ASCENDING), ("tipo", ASCENDING)], "pontos_lancamentos_order_tipo_unique",
     {"unique": True}),
    ("pontos_lancamentos", [("telefone", ASCENDING), ("em", DESCENDING)], "pontos_lancamentos_telefone_em", {}),
    ("pontos_recompensas", [("id", ASCENDING)], "pontos_recompensas_id_unique", {"unique": True}),
    ("pontos_sessoes", [("token_hash", ASCENDING)], "pontos_sessoes_token_unique", {"unique": True}),
    ("pontos_sessoes", [("expires_at", ASCENDING)], "pontos_sessoes_ttl", {"expireAfterSeconds": 0}),
    ("pontos_cadastros", [("telefone", ASCENDING), ("criado_em", DESCENDING)], "pontos_cadastros_telefone", {}),
    ("pontos_cadastros", [("expires_at", ASCENDING)], "pontos_cadastros_ttl", {"expireAfterSeconds": 0}),
    # Varredura dos pontos: pedidos do site de um telefone.
    ("orders", [("customer_phone", ASCENDING), ("created_at", DESCENDING)], "orders_web_telefone",
     {"partialFilterExpression": {"origin": "web"}}),
]

# Nome do produto, pontos, dinheiro.
EXEMPLOS = [
    ("Água", 50, 0), ("Coca-Cola 350ml", 80, 0), ("Batata individual", 150, 0), ("Amós", 120, 20),
    ("O Rei Davi", 250, 20), ("Elias", 350, 12), ("O Rei Davi", 500, 0),
]


# ------------------------------------------------------------ apoio
def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _erro(mensagem: str, status: int = 400) -> HTTPException:
    return HTTPException(status_code=status, detail=mensagem)


def _data(iso) -> datetime:
    valor = datetime.fromisoformat(iso)
    return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)


def _numero(valor, nome: str, minimo: float, maximo: float) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor) \
            or not minimo <= valor <= maximo:
        raise _erro(f"{nome}: use um número de {minimo:g} a {maximo:g}")
    return round(float(valor), 2)


def _inteiro(valor, nome: str, minimo: int, maximo: int) -> int:
    numero = _numero(valor, nome, minimo, maximo)
    if float(valor) != int(numero):
        raise _erro(f"{nome}: use um número inteiro")
    return int(numero)


def _booleano(valor, nome: str) -> bool:
    if not isinstance(valor, bool):
        raise _erro(f"{nome}: use verdadeiro ou falso")
    return valor


def _telefone(valor) -> str:
    try:
        return fone.normalizar(valor)
    except ValueError as exc:
        raise _erro(str(exc))


def _codigo(valor) -> str:
    return valor.strip().upper() if isinstance(valor, str) else ""


def _sem_id(docs) -> list:
    return [{k: v for k, v in d.items() if k != "_id"} for d in docs]


async def _config() -> dict:
    doc = await S.db.settings.find_one({"_id": SETTINGS_ID}, {"_id": 0}) or {}
    return {k: doc.get(k, v) for k, v in PADRAO.items()}


async def _garantir_indices() -> bool:
    """Os índices únicos fazem parte da regra (um uso por telefone, um crédito por pedido)."""
    ok = True
    for colecao, chaves, nome, opcoes in INDICES:
        try:
            await S.db[colecao].create_index(chaves, name=nome, **opcoes)
        except Exception as exc:  # noqa: BLE001 - só o tipo: a mensagem pode ter dados do banco
            ok = ok and not opcoes.get("unique")  # os outros índices só aceleram
            logger.warning("[FIDELIDADE] índice %s não foi criado (%s)", nome, type(exc).__name__)
    return ok


# ------------------------------------------------------------ cupom
def _cupom_vale(cupom: Optional[dict]) -> bool:
    hoje = promotions.now_local().date().isoformat()  # relógio de São Paulo, datas inclusive
    return bool(cupom) and cupom.get("ativo") is True and cupom["inicio"] <= hoje <= cupom["fim"]


def _esgotado(cupom: dict) -> bool:
    return cupom.get("limite_total") is not None and int(cupom.get("usos") or 0) >= cupom["limite_total"]


async def _conferir_cupom(codigo: str, telefone: Optional[str]) -> dict:
    cupom = await S.db.cupons.find_one({"codigo": codigo}, {"_id": 0})
    if not _cupom_vale(cupom):
        raise _erro("Este cupom não existe ou não está valendo.")
    if telefone:
        await _varrer_cupons({"telefone": telefone})  # pedido cancelado devolve o cupom
        if await S.db.cupons_usos.find_one({"cupom_id": cupom["id"], "telefone": telefone}):
            raise _erro(MSG_USADO)
    if _esgotado(cupom):
        cupom = await S.db.cupons.find_one({"id": cupom["id"]}, {"_id": 0}) or cupom
        if _esgotado(cupom):
            raise _erro(MSG_ESGOTADO)
    return cupom


async def cupons_publicos() -> list:
    """Cupons que o cliente pode usar agora (site e bot). Vazio com os cupons desligados."""
    if not (await _config())["cupons_ativo"]:
        return []
    ativos = await S.db.cupons.find({"ativo": True}, {"_id": 0}).to_list(None)
    return [{k: c[k] for k in ("codigo", "titulo", "percentual", "minimo", "fim")}
            for c in sorted(ativos, key=lambda c: (c["fim"], c["codigo"])) if _cupom_vale(c) and not _esgotado(c)]


def _conferir_minimo(cupom: dict, subtotal_cents: int) -> None:
    if subtotal_cents < billing.cents(cupom.get("minimo")):
        raise _erro(f"O cupom {cupom['codigo']} vale a partir de {billing.brl(billing.cents(cupom['minimo']))} "
                    "em produtos, sem contar a entrega.")


def _descontar(cupom: dict, itens: list) -> int:
    """Aplica o cupom nos itens sem promoção. Devolve o desconto em centavos."""
    promo = {"id": f"cupom:{cupom['id']}", "name": f"Cupom {cupom['codigo']}",
             "discount_type": "percent", "discount_value": cupom["percentual"]}
    desconto = 0
    for item in itens:
        if item.get("promo_id") or item.get("is_courtesy"):
            continue
        preco = billing.cents(item["unit_price"])
        novo = promotions.promo_price_cents(promo, preco)
        if novo is not None:
            promotions.apply_to_item(item, promo, novo)
            desconto += (preco - novo) * item["quantity"]
    return desconto


async def _reservar_cupom(cupom: dict, telefone: str, order_id: str) -> None:
    """Conta o uso (respeitando o limite, mesmo com pedidos simultâneos) e grava o telefone."""
    limite = cupom.get("limite_total")
    filtro = {"id": cupom["id"], "ativo": True, "limite_total": limite}
    if limite is not None:
        filtro["usos"] = {"$lt": limite}
    if (await S.db.cupons.update_one(filtro, {"$inc": {"usos": 1}})).matched_count != 1:
        raise _erro("Este cupom esgotou ou acabou de mudar. Confira e tente de novo.", 409)
    try:
        await S.db.cupons_usos.insert_one({
            "id": str(uuid.uuid4()), "cupom_id": cupom["id"], "telefone": telefone, "order_id": order_id,
            "criado_em": _agora().isoformat(), "final": False})
    except Exception as exc:
        await S.db.cupons.update_one({"id": cupom["id"]}, {"$inc": {"usos": -1}})
        if isinstance(exc, DuplicateKeyError):
            raise _erro(MSG_USADO, 409)
        raise


async def _liberar_cupom(order_id: str) -> None:
    uso = await S.db.cupons_usos.find_one({"order_id": order_id}, {"_id": 0})
    # Só quem apagou o uso desconta do total: varreduras juntas não descontam duas vezes.
    if uso and (await S.db.cupons_usos.delete_one({"id": uso["id"]})).deleted_count == 1:
        await S.db.cupons.update_one({"id": uso["cupom_id"], "usos": {"$gt": 0}}, {"$inc": {"usos": -1}})


async def _pedidos(ids) -> dict:
    ids = list(ids)
    if not ids:
        return {}
    campos = {"_id": 0, "id": 1, "status": 1, "is_closed": 1, "items.promo_id": 1, "items.status": 1}
    return {o["id"]: o for o in await S.db.orders.find({"id": {"$in": ids}}, campos).to_list(None)}


def _orfao(pedido: Optional[dict], criado_em: str) -> bool:
    return pedido is None and _agora() - _data(criado_em) > ORFAO


async def _varrer_cupons(filtro: dict) -> None:
    usos = await S.db.cupons_usos.find({**filtro, "final": {"$ne": True}}, {"_id": 0}).to_list(None)
    pedidos = await _pedidos(u["order_id"] for u in usos)
    for uso in usos:
        pedido = pedidos.get(uso["order_id"])
        if _orfao(pedido, uso["criado_em"]) or (pedido and pedido.get("status") == "cancelled"):
            await _liberar_cupom(uso["order_id"])
        elif pedido and pedido.get("is_closed"):  # fechado não pode mais ser cancelado
            await S.db.cupons_usos.update_one({"id": uso["id"]}, {"$set": {"final": True}})


# ------------------------------------------------------------ pontos
def _chave(order_id: str, tipo: str) -> str:
    return f"{order_id}:{tipo}"


async def _lancar(telefone: str, order_id: str, tipo: str, pontos: int, descricao: str) -> bool:
    """Grava o extrato e muda o saldo uma vez só. Devolve False se já estava aplicado ou,
    na troca, se o saldo não dá."""
    try:
        await S.db.pontos_lancamentos.insert_one({
            "id": str(uuid.uuid4()), "telefone": telefone, "order_id": order_id, "tipo": tipo,
            "pontos": pontos, "descricao": descricao, "em": _agora().isoformat()})
    except DuplicateKeyError:  # outra varredura gravou: vale o valor de lá
        existente = await S.db.pontos_lancamentos.find_one({"order_id": order_id, "tipo": tipo}, {"_id": 0})
        pontos = existente["pontos"] if existente else pontos
    chave = _chave(order_id, tipo)
    filtro = {"telefone": telefone, "aplicados": {"$ne": chave}}
    if tipo == "troca":
        filtro["saldo"] = {"$gte": -pontos}
    feito = await S.db.pontos_contas.update_one(filtro, {"$inc": {"saldo": pontos}, "$push": {"aplicados": chave}})
    return feito.matched_count == 1


async def _liberar_pontos(telefone: str, order_id: str) -> None:
    troca = await S.db.pontos_lancamentos.find_one({"order_id": order_id, "tipo": "troca"}, {"_id": 0})
    if not troca:
        return
    conta = await S.db.pontos_contas.find_one({"telefone": telefone}, {"_id": 0, "aplicados": 1}) or {}
    if _chave(order_id, "troca") in (conta.get("aplicados") or []):
        await _lancar(telefone, order_id, "devolucao", -troca["pontos"], "Devolução: pedido não concluído")
    else:  # os pontos não chegaram a sair
        await S.db.pontos_lancamentos.delete_one({"id": troca["id"]})


def _pontos_do_pedido(pedido: dict) -> int:
    por_real = (pedido.get("fidelidade") or {}).get("pontos_por_real") or 0
    if (promotions.order_channel(pedido) != "cardapio" or pedido.get("is_comp") or pedido.get("is_test")
            or pedido.get("payment_status") == "not_received"):
        return 0
    produtos = sum(billing.line_cents(i) for i in billing.active_items(pedido)) - billing.cents(pedido.get("discount"))
    return max(0, int(Decimal(produtos) * Decimal(str(por_real)) / 100))


def _troca_caiu(pedido: dict) -> bool:
    """Pedido cancelado, ou só o item da troca cancelado."""
    return pedido.get("status") == "cancelled" or any(
        str(i.get("promo_id") or "").startswith("pontos:") and i.get("status") == "cancelled"
        for i in pedido.get("items") or [])


def _da_conta(conta: dict, pedido: dict) -> bool:
    """Pedido que criou a conta ou feito com a sessão dela. Conta antiga, sem `pedido_origem`, não tem a trava."""
    origem = conta.get("pedido_origem")
    return not origem or pedido["id"] == origem or (pedido.get("fidelidade") or {}).get("com_conta") is True


async def _varrer_conta(telefone: str) -> None:
    """Credita pedidos fechados e devolve pontos de pedidos cancelados. Pode repetir à vontade."""
    conta = await S.db.pontos_contas.find_one(
        {"telefone": telefone}, {"_id": 0, "aplicados": 1, "criada_em": 1, "pedido_origem": 1})
    if not conta:
        return
    feitos = set(conta.get("aplicados") or [])

    trocas = [t for t in await S.db.pontos_lancamentos.find(
        {"telefone": telefone, "tipo": "troca"}, {"_id": 0}).to_list(None)
        if _chave(t["order_id"], "devolucao") not in feitos]
    pedidos = await _pedidos(t["order_id"] for t in trocas)
    for troca in trocas:
        pedido = pedidos.get(troca["order_id"])
        if _orfao(pedido, troca["em"]) or (pedido and _troca_caiu(pedido)):
            await _liberar_pontos(telefone, troca["order_id"])

    fechados = await S.db.orders.find(
        {"origin": "web", "customer_phone": telefone, "is_closed": True,
         "fidelidade.pontos_por_real": {"$exists": True}}, {"_id": 0}).to_list(None)
    liberado = any(_da_conta(conta, p) and p.get("status") != "cancelled" and _pontos_do_pedido(p) for p in fechados)
    for pedido in fechados:
        if not liberado and not _da_conta(conta, pedido) and _data(pedido["created_at"]) <= _data(conta["criada_em"]):
            continue
        oid, codigo = pedido["id"], pedido.get("order_code") or "do site"
        cancelado = pedido.get("status") == "cancelled"
        if _chave(oid, "ganho") not in feitos:
            pontos = 0 if cancelado else _pontos_do_pedido(pedido)
            if pontos:
                await _lancar(telefone, oid, "ganho", pontos, f"Pedido {codigo}")
        elif cancelado and _chave(oid, "estorno") not in feitos:
            ganho = await S.db.pontos_lancamentos.find_one({"order_id": oid, "tipo": "ganho"}, {"_id": 0})
            if ganho:
                await _lancar(telefone, oid, "estorno", -ganho["pontos"], f"Pedido {codigo} cancelado")


async def varrer_tudo() -> None:
    await _varrer_cupons({})
    contas = await S.db.pontos_contas.find({}, {"_id": 0, "telefone": 1}).to_list(None)
    for conta in contas:
        await _varrer_conta(conta["telefone"])


async def _rodar_sempre() -> None:
    while True:
        await asyncio.sleep(INTERVALO_SEGUNDOS)
        try:
            await varrer_tudo()
        except Exception as exc:  # noqa: BLE001 - nunca derruba o servidor
            logger.error("[FIDELIDADE] varredura falhou (%s); tenta de novo", type(exc).__name__)


# ------------------------------------------------------------ recompensa
def _problema(recompensa: dict, produto: Optional[dict], motivos: dict) -> Optional[str]:
    """Por que a recompensa não pode ser oferecida agora (None = pode)."""
    if not produto or produto.get("deleted"):
        return "O produto não existe mais"
    if motivos.get(produto["id"]) is not None:
        return "O produto não aparece à venda na loja online"
    try:
        product_options.resolve(produto.get("name") or "", produto.get("option_groups") or [], {}, {})
    except product_options.OptionsError:
        return "O produto tem escolha obrigatória e não pode ser recompensa"
    if billing.cents(recompensa["dinheiro"]) >= billing.cents(S._site_price(produto)):
        return "O valor em dinheiro precisa ser menor que o preço do produto no site"
    return None


async def _catalogo() -> tuple:
    produtos, motivos, _, _ = await S._site_catalog()
    return {p["id"]: p for p in produtos}, motivos


async def _item_da_troca(recompensa: dict) -> dict:
    """Item normal do pedido: preço do site como preço cheio e o dinheiro da troca como cobrado."""
    produtos, motivos = await _catalogo()
    if _problema(recompensa, produtos.get(recompensa["product_id"]), motivos):
        raise _erro("Esta recompensa não está disponível agora.")
    produto = await S.db.products.find_one({"id": recompensa["product_id"]}, {"_id": 0})
    acompanha = await S._site_side(produto)
    preco = S._site_price(produto)
    dinheiro = billing.cents(recompensa["dinheiro"])
    item = {
        "id": str(uuid.uuid4()), "product_id": produto["id"],
        "product_name": produto.get("name") or produto["id"], "quantity": 1, "unit_price": preco,
        "type": produto.get("type", "food"), "status": "pending", "notes": None,
        "options": [product_options.included_side(acompanha)] if acompanha else [], "options_total": 0.0,
        "created_at": _agora().isoformat(),
    }
    return promotions.apply_to_item(item, {
        "id": f"pontos:{recompensa['id']}", "name": f"Troca de {recompensa['pontos']} pontos",
        "discount_type": "value", "discount_value": billing.money(billing.cents(preco) - dinheiro)}, dinheiro)


# ------------------------------------------------------------ encaixe no pedido (server.create_public_order)
async def preparar(dados, request: Request, telefone: str, itens: list) -> Optional[dict]:
    """Confere cupom e recompensa e acrescenta o item da troca. None = tudo desligado."""
    cfg = await _config()
    if not cfg["cupons_ativo"] and not cfg["pontos_ativo"]:
        return None
    beneficio = {"telefone": telefone, "cupom": None, "recompensa": None, "desconto": 0,
                 "pontos_por_real": cfg["pontos_por_real"] if cfg["pontos_ativo"] else None}
    if cfg["pontos_ativo"]:
        beneficio["com_conta"] = await _sessao_deste_telefone(request, telefone)
    if cfg["cupons_ativo"] and _codigo(dados.cupom):
        beneficio["cupom"] = await _conferir_cupom(_codigo(dados.cupom), telefone)
    if cfg["pontos_ativo"] and dados.recompensa_id:
        conta = await _conta_da_sessao(request)
        if conta["telefone"] != telefone:
            raise _erro("O telefone do pedido precisa ser o mesmo da sua conta de pontos.")
        recompensa = await S.db.pontos_recompensas.find_one({"id": dados.recompensa_id, "ativo": True}, {"_id": 0})
        if not recompensa:
            raise _erro("Esta recompensa não está disponível agora.")
        item = await _item_da_troca(recompensa)
        await _varrer_conta(telefone)
        conta = await S.db.pontos_contas.find_one({"telefone": telefone}, {"_id": 0})
        if conta["saldo"] < recompensa["pontos"]:
            raise _erro(f"Você tem {conta['saldo']} pontos e esta troca precisa de {recompensa['pontos']}.")
        beneficio["recompensa"] = {**recompensa, "nome": item["product_name"]}
        itens.append(item)
    return beneficio


def descontar(beneficio: Optional[dict], itens: list) -> None:
    """Depois dos acréscimos: exige item pago junto da troca e aplica o cupom."""
    if not beneficio:
        return
    comprados = [i for i in itens if not str(i.get("promo_id") or "").startswith("pontos:")]
    subtotal = sum(billing.line_cents(i) for i in comprados)
    if beneficio["recompensa"] and subtotal <= 0:
        raise _erro("Para trocar pontos, o pedido precisa de pelo menos 1 item pago.")
    if beneficio["cupom"]:
        _conferir_minimo(beneficio["cupom"], subtotal)
        beneficio["desconto"] = _descontar(beneficio["cupom"], comprados)
        if not beneficio["desconto"]:
            raise _erro("O cupom não vale para itens que já estão em promoção. Tire o cupom para continuar.")


async def reservar(beneficio: Optional[dict], pedido: dict) -> None:
    """Gasta cupom e pontos antes de gravar o pedido. Se um falhar, devolve o outro."""
    if not beneficio:
        return
    cupom, recompensa, telefone = beneficio["cupom"], beneficio["recompensa"], beneficio["telefone"]
    marca = {}
    if beneficio["pontos_por_real"]:
        marca["pontos_por_real"] = beneficio["pontos_por_real"]
        if beneficio.get("com_conta"):
            marca["com_conta"] = True
    try:
        if cupom:
            await _reservar_cupom(cupom, telefone, pedido["id"])
            marca["cupom"] = {"id": cupom["id"], "codigo": cupom["codigo"], "percentual": cupom["percentual"],
                              "desconto": billing.money(beneficio["desconto"])}
        if recompensa:
            if not await _lancar(telefone, pedido["id"], "troca", -recompensa["pontos"],
                                 f"Troca: {recompensa['nome']} (pedido {pedido['order_code']})"):
                raise _erro("Seus pontos não são suficientes para esta troca.", 409)
            marca["recompensa"] = {"id": recompensa["id"], "pontos": recompensa["pontos"],
                                   "dinheiro": recompensa["dinheiro"]}
    except Exception:
        await desfazer(beneficio, pedido)
        raise
    if marca:
        pedido["fidelidade"] = marca


async def desfazer(beneficio: Optional[dict], pedido: dict) -> None:
    """Devolve cupom e pontos de um pedido que não foi gravado."""
    if not beneficio or not (beneficio["cupom"] or beneficio["recompensa"]):
        return
    try:
        if await S.db.orders.find_one({"id": pedido["id"]}, {"_id": 0, "id": 1}):
            return  # a gravação deu erro na volta, mas o pedido existe
        await _liberar_cupom(pedido["id"])
        await _liberar_pontos(beneficio["telefone"], pedido["id"])
    except Exception as exc:  # noqa: BLE001 - a varredura devolve depois
        logger.error("[FIDELIDADE] devolução adiada para a varredura (%s)", type(exc).__name__)


def resposta(beneficio: Optional[dict]) -> dict:
    if not beneficio:
        return {}
    return {"desconto_cupom": billing.money(beneficio["desconto"]),
            "pontos_usados": beneficio["recompensa"]["pontos"] if beneficio["recompensa"] else 0}


# ------------------------------------------------------------ conta, PIN e sessão
def _digest(pin: str) -> str:
    return hmac.new(S.SECRET_KEY.encode(), f"pontos:{pin}".encode(), hashlib.sha256).hexdigest()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _chave_pin(telefone: str) -> str:
    return "pontos_pin:" + hmac.new(S.SECRET_KEY.encode(), telefone.encode(), hashlib.sha256).hexdigest()[:32]


async def _exigir_pontos() -> None:
    if not (await _config())["pontos_ativo"]:
        raise _erro(MSG_PONTOS_OFF, 409)


async def _sessao(request: Request) -> dict:
    token = request.headers.get("x-loja-token") or ""
    sessao = await S.db.pontos_sessoes.find_one({"token_hash": _hash_token(token)}, {"_id": 0}) if token else None
    if not sessao or limite_login._utc(sessao["expires_at"]) <= _agora():
        raise _erro(MSG_SESSAO, 401)
    return sessao


async def _sessao_deste_telefone(request: Request, telefone: str) -> bool:
    try:
        return (await _sessao(request))["telefone"] == telefone
    except HTTPException:  # sem sessão, ou vencida: pedido normal
        return False


async def _conta_da_sessao(request: Request) -> dict:
    sessao = await _sessao(request)
    if sessao.get("cadastro_id"):
        raise _erro(MSG_PENDENTE, 409)
    conta = await S.db.pontos_contas.find_one({"telefone": sessao["telefone"]}, {"_id": 0})
    if not conta or not conta.get("pin_hash"):
        raise _erro(MSG_SESSAO, 401)
    return conta


async def _abrir_sessao(telefone: str, cadastro_id: Optional[str] = None) -> str:
    """O token só existe na resposta: no banco fica o hash."""
    token = secrets.token_urlsafe(32)
    await S.db.pontos_sessoes.insert_one({
        "token_hash": _hash_token(token), "telefone": telefone, "criada_em": _agora(),
        "expires_at": _agora() + SESSAO, "cadastro_id": cadastro_id})
    return token


async def _entrar(telefone: str) -> dict:
    token = await _abrir_sessao(telefone)
    await _varrer_conta(telefone)
    conta = await S.db.pontos_contas.find_one({"telefone": telefone}, {"_id": 0})
    return {"token": token, **_conta_publica(conta)}


def _conta_publica(conta: dict) -> dict:
    return {"telefone_mascarado": fone.mascarar(conta["telefone"]), "nome": conta.get("nome") or "",
            "saldo": conta["saldo"]}


def _nome(valor) -> str:
    return " ".join(valor.split())[:60] if isinstance(valor, str) else ""


async def _ultimo_endereco(conta: dict):
    """Endereço da última entrega feita com a sessão da conta, ou do pedido que criou a conta.

    Pedido de outra pessoa com este telefone não conta, nem o de antes de o PIN ser zerado.
    """
    entrega = {"customer_phone": conta["telefone"], "delivery_type": "delivery", "status": {"$ne": "cancelled"}}
    campos = {"_id": 0, "address": 1, "delivery_zone": 1, "created_at": 1}
    pedido = await S.db.orders.find_one(
        {**entrega, "fidelidade.com_conta": True, "fidelidade.cadastro_recusado": {"$ne": True}},
        campos, sort=[("created_at", -1)])
    if not pedido and conta.get("pedido_origem"):
        pedido = await S.db.orders.find_one({**entrega, "id": conta["pedido_origem"]}, campos)
    if not pedido or not pedido.get("address"):  # a retenção apaga o endereço dos pedidos antigos
        return None
    if conta.get("pin_zerado_em") and _data(pedido["created_at"]) <= _data(conta["pin_zerado_em"]):
        return None
    return {"address": pedido["address"], "delivery_zone_id": (pedido.get("delivery_zone") or {}).get("id")}


async def _hash_do_pin_novo(pin) -> str:
    if not isinstance(pin, str) or not _PIN.fullmatch(pin):
        raise _erro("O PIN precisa ter 6 números.")
    if autorizacao.pin_obvio(pin):
        raise _erro("Escolha um PIN menos óbvio, que não seja repetido nem em sequência.")
    return await asyncio.to_thread(S.get_password_hash, _digest(pin))


async def _gravar_conta(pedido: dict, nome: str, pin_hash: str) -> str:
    """Cria a conta do telefone do pedido (ou põe PIN novo na que foi zerada). 409 se já tem PIN."""
    telefone = _telefone(pedido["customer_phone"])
    campos = {"nome": nome, "pin_hash": pin_hash}
    conta = await S.db.pontos_contas.find_one({"telefone": telefone}, {"_id": 0})
    ja_existe = _erro("Este telefone já tem conta. Entre com o seu PIN.", 409)
    if not conta:
        try:
            await S.db.pontos_contas.insert_one({
                "id": str(uuid.uuid4()), "telefone": telefone, **campos, "saldo": 0, "aplicados": [],
                "criada_em": _agora().isoformat(), "bloqueada_ate": None, "pedido_origem": pedido["id"]})
        except DuplicateKeyError:
            raise ja_existe
    elif conta.get("pin_hash"):
        raise ja_existe
    else:  # PIN zerado pelo Gestor: só com um pedido feito depois disso
        if _data(pedido["created_at"]) <= _data(conta["pin_zerado_em"]):
            raise _erro("Para criar um PIN novo, faça outro pedido no site com este telefone.", 409)
        if not nome:
            campos.pop("nome")
        salvo = await S.db.pontos_contas.update_one({"telefone": telefone, "pin_hash": None}, {"$set": campos})
        if salvo.matched_count != 1:
            raise ja_existe
    return telefone


async def _criar_conta(dados: dict) -> dict:
    pin_hash = await _hash_do_pin_novo(dados.get("pin"))
    codigo = dados.get("tracking_token")
    pedido = None
    if isinstance(codigo, str) and len(codigo) >= S.TRACKING_TOKEN_MIN_LEN:
        pedido = await S.db.orders.find_one({"tracking_token": codigo, "origin": "web"}, {"_id": 0})
    if not pedido or pedido.get("status") == "cancelled" or not pedido.get("customer_phone"):
        raise _erro("Faça um pedido no site para criar sua conta de pontos.", 404)
    return await _entrar(await _gravar_conta(pedido, _nome(dados.get("nome")), pin_hash))


# ---- cadastro pela aba Pontos, antes do primeiro pedido
def _cadastro_publico(cadastro: dict) -> dict:
    return {"telefone_mascarado": fone.mascarar(cadastro["telefone"]), "nome": cadastro["nome"], "saldo": 0,
            "confirmada": False}


async def _entrar_no_cadastro(cadastro: dict) -> dict:
    return {"token": await _abrir_sessao(cadastro["telefone"], cadastro["id"]), **_cadastro_publico(cadastro)}


async def _cadastrar(dados: dict) -> dict:
    """Não consulta pontos_contas: a resposta não tem como dizer se o telefone já tem conta."""
    nome = _nome(dados.get("nome"))
    if len(nome) < 2:
        raise _erro("Informe seu nome.")
    telefone = _telefone(dados.get("telefone"))
    cadastro = {"id": str(uuid.uuid4()), "telefone": telefone, "nome": nome,
                "pin_hash": await _hash_do_pin_novo(dados.get("pin")),
                "criado_em": _agora().isoformat(), "expires_at": _agora() + SESSAO}
    await S.db.pontos_cadastros.insert_one(dict(cadastro))
    return await _entrar_no_cadastro(cadastro)


async def confirmar_cadastro(request: Request, pedido: dict) -> None:
    """Depois de gravar o pedido: o cadastro desta sessão vira conta. Nunca derruba o pedido."""
    try:
        if not request.headers.get("x-loja-token") or not (await _config())["pontos_ativo"]:
            return
        try:
            sessao = await _sessao(request)
        except HTTPException:
            return
        if not sessao.get("cadastro_id") or sessao["telefone"] != pedido["customer_phone"]:
            return
        do_cadastro = {"cadastro_id": sessao["cadastro_id"]}
        cadastro = await S.db.pontos_cadastros.find_one({"id": sessao["cadastro_id"]}, {"_id": 0})
        if not cadastro:
            return
        try:
            await _gravar_conta(pedido, cadastro["nome"], cadastro["pin_hash"])
        except HTTPException:
            # Mesmo hash = conta deste cadastro (pedidos simultâneos, ou queda no meio): segue.
            if not await S.db.pontos_contas.find_one(
                    {"telefone": sessao["telefone"], "pin_hash": cadastro["pin_hash"]}, {"_id": 1}):
                await S.db.pontos_sessoes.delete_many(do_cadastro)  # já tinha conta: vale o PIN de lá
                # Pode ser outra pessoa: este endereço não aparece para o dono da conta.
                await S.db.orders.update_one({"id": pedido["id"]}, {"$set": {"fidelidade.cadastro_recusado": True}})
        await S.db.pontos_sessoes.update_many(do_cadastro, {"$set": {"cadastro_id": None}})
        await S.db.pontos_cadastros.delete_one({"id": cadastro["id"]})
    except Exception as exc:  # noqa: BLE001 - o pedido já está gravado
        logger.error("[FIDELIDADE] cadastro não confirmado (%s)", type(exc).__name__)


async def _pin_confere(pin: str, pin_hash: Optional[str]) -> bool:
    if not pin_hash:
        await asyncio.to_thread(S.get_password_hash, _digest(pin))  # mesmo tempo de resposta
        return False
    return await asyncio.to_thread(S.verify_password, _digest(pin), pin_hash)


async def _entrar_com_pin(dados: dict) -> dict:
    telefone, pin = _telefone(dados.get("telefone")), dados.get("pin")
    if not isinstance(pin, str) or not _PIN.fullmatch(pin):
        raise _erro("O PIN tem 6 números.")
    # Conta a tentativa ANTES de conferir, com ou sem conta: a resposta não diz quem tem conta.
    chave, agora = _chave_pin(telefone), _agora()
    minutos = await limite_login._contar(S.db, chave, MAX_ERROS_PIN, agora)
    if minutos:
        raise _erro(f"Muitos erros de PIN. Tente de novo em {min(minutos, 15)} min.", 429)
    conta = await S.db.pontos_contas.find_one({"telefone": telefone}, {"_id": 0})
    cadastros = await S.db.pontos_cadastros.find(
        {"telefone": telefone, "expires_at": {"$gt": agora}}, {"_id": 0}).sort("criado_em", -1).limit(1).to_list(None)
    cadastro = cadastros[0] if cadastros else None
    # Confere sempre os dois: o tempo de resposta não diz o que existe.
    na_conta = await _pin_confere(pin, (conta or {}).get("pin_hash"))
    no_cadastro = await _pin_confere(pin, (cadastro or {}).get("pin_hash"))
    if na_conta:
        await limite_login.acertou(S.db, [chave])
        await S.db.pontos_contas.update_one({"telefone": telefone}, {"$set": {"bloqueada_ate": None}})
        return await _entrar(telefone)
    if no_cadastro:
        # Não zera os erros: senão, cadastrar o telefone de alguém daria tentativas sem fim no PIN da conta.
        return await _entrar_no_cadastro(cadastro)
    tentativas = await S.db.login_attempts.find_one({"_id": chave}) or {}
    if conta and int(tentativas.get("count") or 0) >= MAX_ERROS_PIN:
        await S.db.pontos_contas.update_one(
            {"telefone": telefone}, {"$set": {"bloqueada_ate": (agora + limite_login.JANELA).isoformat()}})
    raise _erro("Telefone ou PIN incorreto.", 401)


# ------------------------------------------------------------ cadastro (Gestor)
def _validar_cupom(dados: dict) -> dict:
    codigo = _codigo(dados.get("codigo"))
    if not _CODIGO.fullmatch(codigo):
        raise _erro("Código: de 3 a 20 letras e números, sem espaço nem acento")
    titulo = " ".join(dados["titulo"].split()) if isinstance(dados.get("titulo"), str) else ""
    if not titulo or len(titulo) > 80:
        raise _erro("Informe o título do cupom (até 80 letras)")
    try:
        inicio = promotions._parse_date(dados.get("inicio"), "Data de início").isoformat()
        fim = promotions._parse_date(dados.get("fim"), "Data de fim").isoformat()
    except promotions.PromotionError as exc:
        raise _erro(str(exc))
    if fim < inicio:
        raise _erro("A data de fim é antes da data de início")
    limite = dados.get("limite_total")
    return {
        "codigo": codigo, "titulo": titulo,
        "percentual": _inteiro(dados.get("percentual"), "Desconto (%)", 1, 90),
        "minimo": _numero(dados.get("minimo") or 0, "Pedido mínimo", 0, 100000),
        "inicio": inicio, "fim": fim,
        "limite_total": None if limite is None else _inteiro(limite, "Limite de usos", 1, 1000000),
        "ativo": _booleano(dados.get("ativo", False), "Ativo"),
    }


async def _validar_recompensa(dados: dict) -> dict:
    campos = {
        "product_id": dados.get("product_id"),
        "pontos": _inteiro(dados.get("pontos"), "Pontos", 10, 500),
        "dinheiro": _numero(dados.get("dinheiro") or 0, "Dinheiro", 0, 100000),
        "ativo": _booleano(dados.get("ativo", False), "Ativo"),
    }
    produtos, motivos = await _catalogo()
    produto = produtos.get(campos["product_id"]) if isinstance(campos["product_id"], str) else None
    if not produto:
        raise _erro("Escolha um produto do cardápio")
    problema = _problema(campos, produto, motivos) if campos["ativo"] else None
    if problema:
        raise _erro(problema)
    return campos


async def _recompensas_gestor(filtro: dict) -> list:
    lista = _sem_id(await S.db.pontos_recompensas.find(filtro, {"_id": 0}).to_list(None))
    produtos, motivos = await _catalogo()
    return [{**r, "nome": (produtos.get(r["product_id"]) or {}).get("name"),
             "problema": _problema(r, produtos.get(r["product_id"]), motivos)}
            for r in sorted(lista, key=lambda r: (r["pontos"], r["dinheiro"]))]


def _chave_nome(nome) -> str:
    return re.sub(r"(\d+) (ml|g|l)\b", r"\1\2", site_catalog.normalize(nome))


def _achar_produto(nome: str, produtos: list) -> Optional[dict]:
    """Nome igual (sem acento e maiúscula) ou, na falta, o único que tem todas as palavras."""
    alvo = _chave_nome(nome)
    iguais = [p for p in produtos if _chave_nome(p.get("name")) == alvo]
    parecidos = iguais or [p for p in produtos if set(alvo.split()) <= set(_chave_nome(p.get("name")).split())]
    return parecidos[0] if len(parecidos) == 1 else None


def _mascarar_rota(caminho: str) -> str:
    inicio, rota, resto = caminho.partition("/fidelidade/contas")
    if not rota or not resto:
        return caminho
    return inicio + rota + ("/****/zerar-pin" if resto.endswith("/zerar-pin") else "****")


class _SemTelefone(logging.Filter):
    """Log de acesso do uvicorn: args = (cliente, método, caminho, versão, status)."""

    def filter(self, record):
        if isinstance(record.args, tuple) and len(record.args) == 5:
            args = list(record.args)
            args[2] = _mascarar_rota(str(args[2]))
            record.args = tuple(args)
        return True


# ------------------------------------------------------------ rotas
def registrar(api_router, app, server_module) -> None:
    global S
    S = server_module
    admin = Depends(S.require_role([S.UserRole.ADMIN]))

    # ---- públicas
    @api_router.get("/public/fidelidade")
    async def fidelidade_publica():
        cfg = await _config()
        cupons, recompensas = await cupons_publicos(), []
        if cfg["pontos_ativo"]:
            ativas = await S.db.pontos_recompensas.find({"ativo": True}, {"_id": 0}).to_list(None)
            produtos, motivos = await _catalogo()
            for r in sorted(ativas, key=lambda r: (r["pontos"], r["dinheiro"])):
                produto = produtos.get(r["product_id"])
                if _problema(r, produto, motivos) is None:
                    recompensas.append({
                        "id": r["id"], "nome": produto.get("name"), "image_url": produto.get("image_url"),
                        "pontos": r["pontos"], "dinheiro": r["dinheiro"], "preco": S._site_price(produto)})
        return {**cfg, "cupons": cupons, "recompensas": recompensas}

    @api_router.post("/public/cupom/validar")
    async def validar_cupom(dados: dict, request: Request):
        await S._public_limit(request, "cupom", LIMITE_CUPOM)
        if not (await _config())["cupons_ativo"]:
            raise _erro("Os cupons não estão valendo agora.")
        subtotal = _numero(dados.get("subtotal"), "Subtotal", 0, 1000000)
        telefone = _telefone(dados["telefone"]) if dados.get("telefone") else None
        cupom = await _conferir_cupom(_codigo(dados.get("codigo")), telefone)
        _conferir_minimo(cupom, billing.cents(subtotal))
        return {"ok": True, **{k: cupom[k] for k in ("codigo", "titulo", "percentual", "minimo")}}

    @api_router.post("/public/pontos/conta")
    async def criar_conta(dados: dict, request: Request):
        await S._public_limit(request, "pontos_conta", LIMITE_CONTA)
        await _exigir_pontos()
        return await _criar_conta(dados)

    @api_router.post("/public/pontos/cadastro")
    async def cadastrar(dados: dict, request: Request):
        await S._public_limit(request, "pontos_cadastro", LIMITE_CADASTRO)
        await _exigir_pontos()
        return await _cadastrar(dados)

    @api_router.post("/public/pontos/entrar")
    async def entrar(dados: dict, request: Request):
        await S._public_limit(request, "pontos_entrar", LIMITE_ENTRAR)
        await _exigir_pontos()
        return await _entrar_com_pin(dados)

    @api_router.get("/public/pontos/eu")
    async def minha_conta(request: Request):
        await S._public_limit(request, "pontos_eu", LIMITE_EU)
        await _exigir_pontos()
        sessao = await _sessao(request)
        if sessao.get("cadastro_id"):
            cadastro = await S.db.pontos_cadastros.find_one({"id": sessao["cadastro_id"]}, {"_id": 0})
            if not cadastro:
                raise _erro(MSG_SESSAO, 401)
            return {**_cadastro_publico(cadastro), "telefone": cadastro["telefone"], "ultimo_endereco": None, "extrato": []}
        telefone = (await _conta_da_sessao(request))["telefone"]
        await _varrer_conta(telefone)
        conta = await S.db.pontos_contas.find_one({"telefone": telefone}, {"_id": 0})
        feitos = set(conta["aplicados"])
        lancamentos = await S.db.pontos_lancamentos.find(
            {"telefone": telefone}, {"_id": 0}).sort("em", -1).limit(EXTRATO).to_list(None)
        # Telefone inteiro e endereço: só aqui, para quem está com a sessão da conta (a sacola vem preenchida).
        return {**_conta_publica(conta), "telefone": telefone, "ultimo_endereco": await _ultimo_endereco(conta), "extrato": [
            {k: x[k] for k in ("tipo", "pontos", "em", "descricao")}
            for x in lancamentos if _chave(x["order_id"], x["tipo"]) in feitos]}

    @api_router.post("/public/pontos/sair")
    async def sair(request: Request):
        await S._public_limit(request, "pontos_eu", LIMITE_EU)
        token = request.headers.get("x-loja-token")
        if token:
            await S.db.pontos_sessoes.delete_one({"token_hash": _hash_token(token)})
        return {"ok": True}

    # ---- Gestor (admin)
    @api_router.get("/fidelidade/config")
    async def ver_config(current_user: dict = admin):
        return await _config()

    @api_router.put("/fidelidade/config")
    async def salvar_config(dados: dict, current_user: dict = admin):
        antes = await _config()
        novo = {
            "cupons_ativo": _booleano(dados.get("cupons_ativo", antes["cupons_ativo"]), "Cupons"),
            "pontos_ativo": _booleano(dados.get("pontos_ativo", antes["pontos_ativo"]), "Pontos"),
            "pontos_por_real": _numero(dados.get("pontos_por_real", antes["pontos_por_real"]),
                                       "Pontos por real", 0.01, 10),
        }
        # Sem os índices únicos, um cupom poderia valer duas vezes: não liga.
        if (novo["cupons_ativo"] or novo["pontos_ativo"]) and not await _garantir_indices():
            raise _erro("O banco não está pronto para ligar. Tente de novo em alguns minutos.", 503)
        await S.db.settings.update_one({"_id": SETTINGS_ID}, {"$set": {
            **novo, "updated_at": _agora().isoformat(), "updated_by_name": current_user.get("name")}}, upsert=True)
        return novo

    @api_router.get("/fidelidade/cupons")
    async def listar_cupons(current_user: dict = admin):
        cupons = await S.db.cupons.find({}, {"_id": 0}).to_list(None)
        return sorted(cupons, key=lambda c: c["criado_em"], reverse=True)

    @api_router.post("/fidelidade/cupons", status_code=201)
    async def criar_cupom(dados: dict, current_user: dict = admin):
        await _garantir_indices()
        cupom = {"id": str(uuid.uuid4()), **_validar_cupom(dados), "usos": 0,
                 "criado_em": _agora().isoformat(), "criado_por": current_user.get("name")}
        try:
            await S.db.cupons.insert_one(dict(cupom))
        except DuplicateKeyError:
            raise _erro("Já existe um cupom com esse código", 409)
        return cupom

    @api_router.put("/fidelidade/cupons/{cupom_id}")
    async def editar_cupom(cupom_id: str, dados: dict, current_user: dict = admin):
        atual = await S.db.cupons.find_one({"id": cupom_id}, {"_id": 0})
        if not atual:
            raise _erro("Cupom não encontrado", 404)
        # Só os campos do formulário: `usos` nunca vem da tela.
        campos = _validar_cupom({**atual, **dados})
        try:
            await S.db.cupons.update_one({"id": cupom_id}, {"$set": {
                **campos, "alterado_em": _agora().isoformat(), "alterado_por": current_user.get("name")}})
        except DuplicateKeyError:
            raise _erro("Já existe um cupom com esse código", 409)
        return await S.db.cupons.find_one({"id": cupom_id}, {"_id": 0})

    @api_router.get("/fidelidade/recompensas")
    async def listar_recompensas(current_user: dict = admin):
        return await _recompensas_gestor({})

    @api_router.post("/fidelidade/recompensas", status_code=201)
    async def criar_recompensa(dados: dict, current_user: dict = admin):
        recompensa = {"id": str(uuid.uuid4()), **await _validar_recompensa(dados),
                      "criada_em": _agora().isoformat(), "criada_por": current_user.get("name")}
        await S.db.pontos_recompensas.insert_one(dict(recompensa))
        return (await _recompensas_gestor({"id": recompensa["id"]}))[0]

    @api_router.put("/fidelidade/recompensas/{recompensa_id}")
    async def editar_recompensa(recompensa_id: str, dados: dict, current_user: dict = admin):
        atual = await S.db.pontos_recompensas.find_one({"id": recompensa_id}, {"_id": 0})
        if not atual:
            raise _erro("Recompensa não encontrada", 404)
        if dados.get("ativo") is False and set(dados) <= {"ativo", "product_id", "pontos", "dinheiro"} and all(
                dados.get(k, atual[k]) == atual[k] for k in ("product_id", "pontos", "dinheiro")):
            campos = {"ativo": False}  # desligar funciona até com o produto já excluído
        else:
            campos = await _validar_recompensa({**atual, **dados})
        await S.db.pontos_recompensas.update_one({"id": recompensa_id}, {"$set": {
            **campos, "alterada_em": _agora().isoformat(), "alterada_por": current_user.get("name")}})
        return (await _recompensas_gestor({"id": recompensa_id}))[0]

    @api_router.post("/fidelidade/exemplos")
    async def criar_exemplos(current_user: dict = admin):
        produtos = list((await _catalogo())[0].values())
        criadas, ignoradas = [], []
        for nome, pontos, dinheiro in EXEMPLOS:
            produto = _achar_produto(nome, produtos)
            chave = {"product_id": produto["id"], "pontos": pontos, "dinheiro": float(dinheiro)} if produto else None
            if not produto:
                ignoradas.append({"nome": nome, "motivo": "Produto não encontrado, ou mais de um parecido"})
            elif await S.db.pontos_recompensas.find_one(chave):
                ignoradas.append({"nome": nome, "motivo": "Já existe"})
            else:
                await S.db.pontos_recompensas.insert_one({
                    "id": str(uuid.uuid4()), **chave, "ativo": False,
                    "criada_em": _agora().isoformat(), "criada_por": current_user.get("name")})
                criadas.append({"nome": produto.get("name"), "pontos": pontos, "dinheiro": float(dinheiro)})
        return {"criadas": criadas, "ignoradas": ignoradas}

    @api_router.get("/fidelidade/contas")
    async def buscar_contas(telefone: str, current_user: dict = admin):
        numero = _telefone(telefone)
        await _varrer_conta(numero)
        conta = await S.db.pontos_contas.find_one({"telefone": numero}, {"_id": 0})
        campos = ("telefone", "nome", "saldo", "criada_em", "bloqueada_ate")
        return {"contas": [{**{k: conta.get(k) for k in campos}, "tem_pin": bool(conta.get("pin_hash"))}]
                if conta else []}

    @api_router.post("/fidelidade/contas/{telefone}/zerar-pin")
    async def zerar_pin(telefone: str, current_user: dict = admin):
        numero = _telefone(telefone)
        salvo = await S.db.pontos_contas.update_one({"telefone": numero}, {"$set": {
            "pin_hash": None, "bloqueada_ate": None, "pin_zerado_em": _agora().isoformat(),
            "pin_zerado_por": current_user.get("name")}})
        if salvo.matched_count != 1:
            raise _erro("Conta não encontrada", 404)
        await S.db.pontos_sessoes.delete_many({"telefone": numero})
        await limite_login.acertou(S.db, [_chave_pin(numero)])
        return {"ok": True}

    # ---- ciclo de vida
    async def _inicio():
        await _garantir_indices()
        _tarefas["varredura"] = asyncio.create_task(_rodar_sempre())

    async def _fim():
        if _tarefas.get("varredura"):
            _tarefas["varredura"].cancel()

    app.add_event_handler("startup", _inicio)
    app.add_event_handler("shutdown", _fim)
    logging.getLogger("uvicorn.access").addFilter(_SemTelefone())
