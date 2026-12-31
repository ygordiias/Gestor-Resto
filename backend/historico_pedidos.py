"""Histórico de pedidos: consulta dos pedidos fechados (site, salão e aplicativos). Só leitura.

- O período é por dia de operação (order_numbers.py): o pedido fechado às 00:40 é da noite anterior.
  Sem datas, vale hoje e ontem.
- Com busca, o período não conta: procura em todos os dias.
- Telefone e endereço de pedido online somem 90 dias depois (retencao.py); aqui aparece só o aviso.
- Pedido de teste da NostFood não aparece. Cancelado aparece, marcado.
"""
import re
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException

import andamento
import fechamento
import order_billing as billing
import order_numbers

POR_PAGINA = 50
MAX_BUSCA = 80
MAX_PALAVRAS = 6
RETIRADA = ("pickup", "retirada")
TIPOS = {
    "entrega": {"delivery_type": "delivery"},
    "retirada": {"delivery_type": {"$in": list(RETIRADA)}},
    "salao": {"delivery_type": {"$nin": ["delivery", *RETIRADA]}},
}


def _app(nome: str) -> dict:
    # Lançado à mão no caixa (platform) ou vindo pela NostFood (external_origin_platform).
    return {"$or": [{"platform": nome}, {"external_origin_platform": nome}]}


ORIGENS = {
    "site": {"source": "online", "origin": "web", "external_source": None},
    "salao": {"source": {"$ne": "online"}},
    "99": _app("99food"),
    "ifood": _app("ifood"),
    "nostfood": {"external_source": "nostfood", "external_origin_platform": {"$nin": ["99food", "ifood"]}},
    "outros": {"source": "online", "platform": "other"},
}
NOME_ORIGEM = {"site": "Site", "salao": "Salão", "99": "99", "ifood": "iFood", "nostfood": "NostFood", "outros": "Outro"}

CAMPOS_DA_LINHA = (
    "id", "order_code", "order_number", "source", "origin", "platform", "external_source", "external_order_number",
    "external_origin_platform", "external_display_code", "table_number", "tab_number", "order_type", "delivery_type",
    "customer_name", "customer_phone", "total", "status", "is_comp", "payment_status", "created_at", "closed_at")
# Só para achar quem fechou e o bairro: não vão na linha.
CAMPOS_LIDOS = CAMPOS_DA_LINHA + ("delivery_zone", "customer_address", "closed_by_id", "closed_by_name",
                                  "cancelled_by_name", "delivery_cash", "not_received", "partial_payments")


# ---------------------------------------------------------------- filtros
def _dia(texto: Optional[str]) -> Optional[date]:
    if not texto:
        return None
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise HTTPException(status_code=400, detail="Data inválida. Use AAAA-MM-DD")


def periodo(inicio: Optional[str], fim: Optional[str], hora: int, agora: Optional[datetime] = None) -> tuple:
    hoje = date.fromisoformat(order_numbers.business_date(agora or datetime.now(timezone.utc), hora))
    d2 = _dia(fim) or max(hoje, _dia(inicio) or hoje)
    d1 = _dia(inicio) or min(d2, hoje) - timedelta(days=1)
    if d1 > d2:
        raise HTTPException(status_code=400, detail="A data inicial é depois da final")
    return d1, d2


def _instante(dia: date, hora: int) -> str:
    return datetime(dia.year, dia.month, dia.day, hora, tzinfo=order_numbers.SAO_PAULO).astimezone(timezone.utc).isoformat()


_ACENTOS = {"a": "aáàâãä", "e": "eéèêë", "i": "iíìîï", "o": "oóòôõö", "u": "uúùûü", "c": "cç", "n": "nñ"}
_SEM_ACENTO = {letra: base for base, letras in _ACENTOS.items() for letra in letras}


def _sem_diferenca(texto: str) -> dict:
    """Regex que ignora maiúscula e acento, com o texto digitado sempre escapado."""
    partes = []
    for letra in texto.lower():
        base = _SEM_ACENTO.get(letra)
        partes.append(f"[{_ACENTOS[base]}]" if base else re.escape(letra))
    return {"$regex": "".join(partes), "$options": "i"}


TEXTOS = ("customer_name", "address", "delivery_zone.name", "customer_address.street", "customer_address.neighborhood",
          "order_code", "external_display_code", "external_order_number")


def filtro_da_busca(busca: str) -> Optional[dict]:
    """Código (EM-0011, 11, 252001), telefone, nome do cliente ou rua. None se não há o que procurar."""
    texto = " ".join((busca or "").split())[:MAX_BUSCA]
    if not texto:
        return None
    codigo = re.fullmatch(r"em[\s-]*0*(\d{1,9})", texto, re.IGNORECASE)
    if codigo:
        return {"order_code": {"$regex": f"^EM-0*{codigo[1]}$", "$options": "i"}}
    if "#" in texto:  # "99 #252001", como aparece no card
        texto = texto.split("#")[-1].strip()
        if not texto:
            return None
    if re.fullmatch(r"[\d\s()+.-]+", texto) and re.search(r"\d", texto):
        numeros = re.sub(r"\D", "", texto)
        opcoes = [{"external_display_code": {"$regex": numeros}}, {"external_order_number": {"$regex": numeros}}]
        if len(numeros) <= 9:
            n = int(numeros)
            opcoes += [{"order_code": {"$regex": f"^EM-0*{n}$"}}, {"order_number": n}, {"tab_number": n}]
        if len(numeros) >= 4:
            local = numeros[2:] if len(numeros) in (12, 13) and numeros.startswith("55") else numeros
            # O telefone das plataformas pode estar gravado com pontuação.
            opcoes.append({"customer_phone": {"$regex": r"\D*".join(local)}})
        return {"$or": opcoes}
    palavras = [p for p in re.split(r"[\s,;—–]+", texto) if p][:MAX_PALAVRAS]
    if not palavras:
        return None
    return {"$and": [{"$or": [{campo: _sem_diferenca(p)} for campo in TEXTOS]} for p in palavras]}


def montar_filtro(d1: date, d2: date, hora: int, tipo: Optional[str], origem: Optional[str],
                  busca: Optional[str]) -> tuple:
    """(filtro do Mongo, a busca valeu?)"""
    if tipo and tipo not in TIPOS:
        raise HTTPException(status_code=400, detail="Tipo inválido")
    if origem and origem not in ORIGENS:
        raise HTTPException(status_code=400, detail="Origem inválida")
    procura = filtro_da_busca(busca or "")
    partes = [{"is_closed": True, "is_test": {"$ne": True}}]
    if procura:
        partes.append(procura)
    else:
        partes.append({"closed_at": {"$gte": _instante(d1, hora), "$lt": _instante(d2 + timedelta(days=1), hora)}})
    if tipo:
        partes.append(TIPOS[tipo])
    if origem:
        partes.append(ORIGENS[origem])
    return {"$and": partes}, bool(procura)


# ---------------------------------------------------------------- o que a tela mostra
def tipo_de(order: dict) -> str:
    tipo = (order.get("delivery_type") or "").lower()
    return "entrega" if tipo == "delivery" else "retirada" if tipo in RETIRADA else "salao"


def origem_de(order: dict) -> str:
    if order.get("source") != "online":
        return "salao"
    app = (order.get("external_origin_platform") or order.get("platform") or "").lower()
    if app in ("99food", "ifood"):
        return "99" if app == "99food" else "ifood"
    if order.get("external_source") == "nostfood":
        return "nostfood"
    return "site" if order.get("origin") == "web" else "outros"


def endereco(order: dict) -> dict:
    """O endereço em partes. No site, rua e número vêm antes do travessão e o complemento
    (com a referência, que o cliente escreve no mesmo campo) depois."""
    partes = order.get("customer_address") if isinstance(order.get("customer_address"), dict) else {}
    zona = (order.get("delivery_zone") or {}).get("name")
    if partes.get("street"):
        rua = ", ".join(str(partes[k]) for k in ("street", "number") if partes.get(k))
        complemento = partes.get("complement")
    else:
        rua, _, complemento = (order.get("address") or "").partition(" — ")
    return {"street": rua.strip() or None, "complement": str(complemento or "").strip() or None,
            "neighborhood": zona or partes.get("neighborhood") or None, "city": partes.get("city") or None,
            "cep": partes.get("cep") or None, "removed": bool(order.get("personal_data_removed_at"))}


def linha(order: dict, nomes: dict) -> dict:
    return {**{k: order.get(k) for k in CAMPOS_DA_LINHA},
            "kind": tipo_de(order), "origin_label": NOME_ORIGEM[origem_de(order)],
            "neighborhood": endereco(order)["neighborhood"],
            "closed_by": fechamento.quem_fechou(order) or nomes.get(order.get("closed_by_id"))}


def pagamentos(order: dict, docs: list) -> list:
    """Uma linha por forma. Os do pedido já vêm sem o troco; na volta do motoboy em dinheiro o
    registro é o valor recebido, então o troco aparece ao lado."""
    saida = []
    for p in order.get("partial_payments") or []:
        if p.get("status") == "reversed":
            continue
        for forma in p.get("payments") or []:
            saida.append({"method": forma.get("method"), "amount": forma.get("amount"), "change": 0,
                          "at": p.get("created_at"), "by": p.get("created_by_name")})
    if saida:
        return saida
    troco = max(0, sum(billing.cents(d.get("amount")) for d in docs) - billing.cents(order.get("total")))
    for d in docs:
        do_dinheiro = min(troco, billing.cents(d.get("amount"))) if d.get("method") == "cash" else 0
        troco -= do_dinheiro
        saida.append({"method": d.get("method"), "amount": d.get("amount"), "change": billing.money(do_dinheiro),
                      "at": d.get("created_at"), "by": d.get("created_by_name")})
    return saida


def passos(order: dict, fechou: Optional[str]) -> list:
    """Quem fez o quê e quando, na ordem."""
    dc = order.get("delivery_cash") or {}
    lista = [{"step": "created", "at": order.get("created_at"),
              "by": order.get("created_by_name") or (order.get("created_by") or {}).get("name") or order.get("waiter_name")}]
    if andamento.saiu(order):
        lista.append({"step": "out", "at": order.get("delivery_out_at") or dc.get("out_at"),
                      "by": order.get("delivery_out_by_name") or dc.get("out_by_name")})
    cancelado = order.get("status") == "cancelled"
    nao_recebido = order.get("not_received") or {}
    lista.append({"step": "cancelled" if cancelado else "not_received" if nao_recebido else "closed",
                  "at": order.get("closed_at"), "by": fechou,
                  "reason": order.get("cancellation_reason") if cancelado else nao_recebido.get("reason")})
    return lista


# ---------------------------------------------------------------- rotas
def register(api_router, S):
    async def nomes_de_quem_fechou(orders: list) -> dict:
        """Pedido antigo só com o id de quem fechou: busca o nome na conta."""
        ids = {o["closed_by_id"] for o in orders if o.get("closed_by_id") and not fechamento.quem_fechou(o)}
        if not ids:
            return {}
        contas = await S.db.users.find({"id": {"$in": list(ids)}}, {"_id": 0, "id": 1, "name": 1}).to_list(None)
        return {c["id"]: c.get("name") for c in contas}

    @api_router.get("/order-history")
    async def order_history(start: Optional[str] = None, end: Optional[str] = None, kind: Optional[str] = None,
                            origin: Optional[str] = None, q: Optional[str] = None, page: int = 1,
                            current_user: dict = Depends(S.get_current_user)):
        """Pedidos fechados, do mais novo para o mais antigo, de 50 em 50."""
        hora = await order_numbers.start_hour(S.db)
        d1, d2 = periodo(start, end, hora)
        filtro, com_busca = montar_filtro(d1, d2, hora, kind, origin, q)
        page = min(max(page, 1), 10_000)
        total = await S.db.orders.count_documents(filtro)
        achados = await S.db.orders.find(filtro, {"_id": 0, **{c: 1 for c in CAMPOS_LIDOS}}).sort(
            [("closed_at", -1), ("_id", -1)]).skip((page - 1) * POR_PAGINA).limit(POR_PAGINA).to_list(POR_PAGINA)
        nomes = await nomes_de_quem_fechou(achados)
        return {"start": d1.isoformat(), "end": d2.isoformat(), "all_days": com_busca, "total": total, "page": page,
                "has_more": page * POR_PAGINA < total, "orders": [linha(o, nomes) for o in achados]}

    @api_router.get("/order-history/{order_id}")
    async def order_history_detail(order_id: str, current_user: dict = Depends(S.get_current_user)):
        """Um pedido fechado inteiro, para consultar e reimprimir."""
        order = await S.db.orders.find_one({"id": order_id, "is_closed": True}, {"_id": 0, "tracking_token": 0})
        if not order:
            raise HTTPException(status_code=404, detail="Pedido não encontrado no histórico")
        docs = await S.db.payments.find({"order_id": order_id}, {"_id": 0}).to_list(None)
        resumo = linha(order, await nomes_de_quem_fechou([order]))
        return {"order": S.orders_for(current_user, order), "summary": resumo, "address": endereco(order),
                "payments": pagamentos(order, docs), "steps": passos(order, resumo["closed_by"])}
