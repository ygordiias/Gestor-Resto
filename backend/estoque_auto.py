"""Estoque automático: a venda baixa pelo nome e a compra entra por nota, voz ou texto.

BAIXA. Completa a baixa que já existe (receita e estoque próprio, em server.py) no que ela não vê:
- item do iFood/99 sem ligação: acha o produto pelo nome e baixa a receita dele;
- bebida cujo estoque não está ligado ao cardápio: baixa a de mesmo nome;
- adicionais do app ("+ Batata frita + Coca-Cola lata"): cada parte baixa o seu item;
- combo: sai um refri em lata, o citado na observação ou o padrão (o app não informa qual foi);
- o que a casa definiu em Estoque › Baixa das vendas (ex.: Combo Amós = 1 carne + 1 pão).
A cozinha e o bar não mudam: só o estoque é mexido. O que saiu fica no item (`stock_auto`, por
unidade vendida), e a devolução usa esse registro. Nunca levanta erro: não pode travar venda.

ENTRADA. Cada entrada vira um registro em `stock_entries` e pode ser desfeita uma vez.
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

import cmv
import estoque_nomes as en

logger = logging.getLogger(__name__)
S = None  # módulo server
NOT_DELETED = {"deleted": {"$ne": True}}
REFRI_PADRAO = "Coca-cola 350ml"
UNIDADE_NOTA = {"KG": "kg", "KGS": "kg", "G": "g", "GR": "g", "L": "L", "LT": "L", "LTS": "L", "ML": "ml"}
EMBALAGEM = {"FD", "FDO", "FARDO", "CX", "CXA", "CAIXA", "PCT", "PC", "PCTE", "PACK", "BD", "DZ"}


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


# ------------------------------------------------------------------ baixa
class Contexto:
    """Cadastros usados para decidir a baixa. Um por operação."""

    def __init__(self, estoque, produtos, regras, refri_padrao=None):
        self.estoque = estoque
        self.por_id = {s["id"]: s for s in estoque}
        self.prontos = [s for s in estoque if s.get("stock_type", "finished_product") == "finished_product"]
        self.produtos = produtos
        self.prod_id = {p["id"]: p for p in produtos}
        self.regras = regras  # {chave: {"partes": [...], "refri": bool}}
        self.refri_padrao = refri_padrao if refri_padrao in self.por_id else None
        if not self.refri_padrao:
            coca = en.casar(REFRI_PADRAO, self.prontos)
            self.refri_padrao = coca["id"] if coca else None


async def contexto() -> Contexto:
    db = S.db
    estoque = await db.stock.find(NOT_DELETED, {"_id": 0}).to_list(2000)
    produtos = await db.products.find(NOT_DELETED, {"_id": 0, "id": 1, "name": 1, "type": 1}).to_list(3000)
    regras, padrao = {}, None
    async for r in db.stock_rules.find({}, {"_id": 0}):
        if r["chave"] == "_refri_padrao":
            padrao = r.get("stock_item_id")
        else:
            regras[r["chave"]] = r
    # Estoque antigo pode ter só o produto, sem nome próprio.
    nomes = {p["id"]: p.get("name") for p in produtos}
    for s in estoque:
        s["name"] = s.get("name") or nomes.get(s.get("product_id")) or ""
    return Contexto(estoque, produtos, regras, padrao)


def _somar(destino: dict, sid: str, q: float):
    destino[sid] = round(destino.get(sid, 0) + q, 6)


async def _parte(ctx: Contexto, nome: str, produto: Optional[dict], ja_baixou: bool) -> tuple[dict, bool, bool]:
    """(o que falta baixar por unidade, leva refri?, resolveu?) de um nome vendido.

    ja_baixou: a baixa normal (receita ou estoque próprio do produto) já rodou para este produto.
    """
    out, coberto = {}, set()
    receita = await S.db.recipes.find_one({"product_id": produto["id"]}, {"_id": 0}) if produto else None
    if receita and receita.get("ingredients"):
        precisa, _, _ = await S._recipe_needs(receita, 1.0)
        coberto |= set(precisa)
    elif produto:
        proprio = next((s for s in ctx.estoque if s.get("product_id") == produto["id"]), None)
        precisa = {proprio["id"]: 1.0} if proprio else {}
        coberto |= set(precisa)
    else:
        precisa = {}
    if not ja_baixou:
        for sid, q in precisa.items():
            _somar(out, sid, q)
    regra = ctx.regras.get(en.chave(nome)) or (ctx.regras.get(en.chave(produto["name"])) if produto else None)
    for p in (regra or {}).get("partes", []):
        if p["stock_item_id"] in ctx.por_id and p["stock_item_id"] not in coberto:
            _somar(out, p["stock_item_id"], float(p["quantidade"]))
    if not coberto and not regra:
        mesmo = en.casar(nome, ctx.prontos)
        if mesmo:
            _somar(out, mesmo["id"], 1.0)
    refri = bool(regra.get("refri")) if regra else "combo" in en.palavras(nome)
    return out, refri, bool(out or coberto or regra)


async def calcular(ctx: Contexto, item: dict) -> tuple[dict, bool]:
    """({stock_item_id: quantidade por unidade vendida}, resolveu?) além da baixa normal."""
    ligado = not item.get("unlinked")
    nome = item.get("external_name") or item.get("product_name") or ""
    produto = ctx.prod_id.get(item.get("product_id")) if ligado else en.casar_produto(nome, ctx.produtos)
    if ligado and produto:
        nome = produto["name"]
    out, refri, resolveu = await _parte(ctx, nome, produto, ligado and produto is not None)
    levou_bebida = False

    def juntar(partes, vezes=1.0):
        nonlocal levou_bebida
        for sid, q in partes.items():
            _somar(out, sid, q * vezes)
            levou_bebida = levou_bebida or ctx.por_id[sid] in ctx.prontos

    for op in item.get("options") or []:  # escolhas do Gestor: a baixa normal cobre receita e estoque próprio
        p = ctx.prod_id.get(op.get("product_id"))
        if p:
            juntar((await _parte(ctx, p["name"], p, True))[0])
            levou_bebida = levou_bebida or p.get("type") == "drink"
    for ad in item.get("addons") or []:  # adicionais do app: "+ Batata frita + Coca-Cola lata"
        for pedaco in str(ad.get("name") or "").split("+"):
            if pedaco.strip():
                p = en.casar_produto(pedaco, ctx.produtos)
                juntar((await _parte(ctx, pedaco, p, False))[0], float(ad.get("quantity") or 1))
    if refri and not levou_bebida:
        texto = item.get("observation") or item.get("notes")
        citado = en.bebida_do_texto(texto, ctx.prontos) if texto else None
        sid = citado["id"] if citado else ctx.refri_padrao
        if sid:
            _somar(out, sid, 1.0)
            resolveu = True
    return out, resolveu


async def baixar(item: dict, quantidade, pedido: str = "") -> bool:
    """Baixa o que a regra normal não cobre. True quando o item ficou resolvido."""
    try:
        partes, resolveu = await calcular(await contexto(), item)
        # Grava o que saiu à medida que sai: se algo falhar no meio, a devolução devolve só isso.
        item["stock_auto"] = {}
        for sid, q in partes.items():
            await S.db.stock.update_one({"id": sid}, {"$inc": {"quantity": -q * float(quantidade)},
                                                      "$set": {"last_updated": _agora()}})
            item["stock_auto"][sid] = q
            await S.check_stock_alert(sid)
        if not item["stock_auto"]:
            item.pop("stock_auto")
        # Sem ligação na hora da baixa: o registro é a baixa inteira, mesmo que liguem o produto depois.
        elif item.get("unlinked"):
            item["stock_auto_total"] = True
        return resolveu
    except Exception as e:  # noqa: BLE001 - estoque nunca trava venda, cozinha nem caixa
        logger.exception(f"[ESTOQUE] baixa automática falhou pedido={pedido} ({type(e).__name__})")
        if not item.get("stock_auto"):
            item.pop("stock_auto", None)
        return bool(item.get("stock_auto"))


async def devolver(item: dict, quantidade):
    for sid, q in (item.get("stock_auto") or {}).items():
        await S.db.stock.update_one({"id": sid}, {"$inc": {"quantity": q * float(quantidade)},
                                                  "$set": {"last_updated": _agora()}})


# ------------------------------------------------------------------ modelos
class ParteIn(BaseModel):
    stock_item_id: str = Field(min_length=1, max_length=64)
    quantidade: float = Field(gt=0, le=10_000)


class RegraIn(BaseModel):
    nome: str = Field(min_length=1, max_length=200)
    partes: list[ParteIn] = Field(default_factory=list, max_length=30)
    refri: bool = False


class RefriIn(BaseModel):
    stock_item_id: str = Field(min_length=1, max_length=64)


class ItemLido(BaseModel):
    nome: str = Field(min_length=1, max_length=120)
    quantidade: float = Field(gt=0, le=1_000_000)
    unidade: str = Field(default="", max_length=10)
    valor_total: float = Field(default=0, ge=0, le=1_000_000)


class InterpretarIn(BaseModel):
    texto: Optional[str] = Field(default=None, max_length=4000)
    itens: list[ItemLido] = Field(default_factory=list, max_length=300)


class LinhaIn(BaseModel):
    stock_item_id: str = Field(min_length=1, max_length=64)
    quantidade: float = Field(gt=0, le=1_000_000)
    custo_total: Optional[float] = Field(default=None, ge=0, le=1_000_000)
    nome_lido: Optional[str] = Field(default=None, max_length=120)  # como veio na nota: fica aprendido
    quantidade_lida: Optional[float] = Field(default=None, gt=0, le=1_000_000)


class EntradaIn(BaseModel):
    request_id: str = Field(min_length=8, max_length=64)  # o mesmo envio repetido não soma de novo
    origem: Literal["nota", "voz", "manual"] = "manual"
    despesa_id: Optional[str] = Field(default=None, max_length=64)
    linhas: list[LinhaIn] = Field(min_length=1, max_length=300)


def _opcao(s: dict) -> dict:
    return {"id": s["id"], "nome": s["name"], "unidade": cmv.STOCK_UNIT_LABEL.get(s.get("unit"), s.get("unit")),
            "saldo": s.get("quantity", 0)}


def register(api_router, server_module):
    global S
    S = server_module
    logado = Depends(S.get_current_user)

    def quem(user):
        return {"id": user.get("id"), "nome": user.get("name")}

    # ============================================================ baixa das vendas
    @api_router.get("/estoque/consumo")
    async def ver_consumo(dias: int = Query(30, ge=1, le=60), current_user: dict = logado):
        """O que cada nome vendido no período tira do estoque hoje. Só leitura."""
        ctx = await contexto()
        desde = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()
        vendidos = {}
        async for o in S.db.orders.find({"created_at": {"$gte": desde}, "is_test": {"$ne": True}},
                                        {"_id": 0, "status": 1, "items.product_id": 1, "items.product_name": 1,
                                         "items.external_name": 1, "items.unlinked": 1, "items.quantity": 1,
                                         "items.status": 1}):
            for it in o.get("items") or []:
                if it.get("status") == "cancelled":
                    continue
                nome = it.get("external_name") or it.get("product_name") or "?"
                v = vendidos.setdefault(en.chave(nome) or nome, {"nome": nome.strip(), "vendidos": 0, "item": it})
                v["vendidos"] += float(it.get("quantity") or 0)
        linhas = []
        for chave, v in vendidos.items():
            it = v["item"]
            nome = it.get("external_name") or it.get("product_name") or ""
            produto = en.casar_produto(nome, ctx.produtos) if it.get("unlinked") else ctx.prod_id.get(it.get("product_id"))
            partes, refri, _ = await _parte(ctx, nome, produto, False)
            regra = ctx.regras.get(en.chave(nome)) or (ctx.regras.get(en.chave(produto["name"])) if produto else None)
            linhas.append({"nome": v["nome"], "vendidos": round(v["vendidos"], 2), "refri": refri,
                           "baixa": [{**_opcao(ctx.por_id[sid]), "quantidade": q} for sid, q in partes.items()
                                     if sid in ctx.por_id],
                           "partes": (regra or {}).get("partes", []), "definido": bool(regra)})
        linhas.sort(key=lambda x: (bool(x["baixa"] or x["refri"] or x["definido"]), -x["vendidos"]))
        return {"dias": dias, "linhas": linhas, "itens": [_opcao(s) for s in sorted(ctx.estoque, key=lambda s: en.sem_acento(s["name"]))],
                "refri_padrao": ctx.refri_padrao}

    @api_router.put("/estoque/consumo")
    async def salvar_consumo(data: RegraIn, current_user: dict = logado):
        """Define o que o nome vendido tira do estoque. Vale das próximas vendas em diante."""
        ids = {p.stock_item_id for p in data.partes}
        achados = {s["id"] async for s in S.db.stock.find({"id": {"$in": list(ids)}, **NOT_DELETED}, {"_id": 0, "id": 1})}
        if ids - achados:
            raise HTTPException(status_code=422, detail="Item de estoque não encontrado")
        chave = en.chave(data.nome)
        if not chave:
            raise HTTPException(status_code=422, detail="Nome inválido")
        await S.db.stock_rules.update_one({"chave": chave}, {"$set": {
            "chave": chave, "nome": data.nome.strip(), "partes": [p.model_dump() for p in data.partes], "refri": data.refri,
            "atualizado_por": quem(current_user), "atualizado_em": _agora()}}, upsert=True)
        return {"message": "Salvo"}

    @api_router.put("/estoque/refri-padrao")
    async def salvar_refri(data: RefriIn, current_user: dict = logado):
        if not await S.db.stock.find_one({"id": data.stock_item_id, **NOT_DELETED}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=422, detail="Item de estoque não encontrado")
        await S.db.stock_rules.update_one({"chave": "_refri_padrao"}, {"$set": {
            "chave": "_refri_padrao", "stock_item_id": data.stock_item_id,
            "atualizado_por": quem(current_user), "atualizado_em": _agora()}}, upsert=True)
        return {"message": "Salvo"}

    # ============================================================ entrada
    @api_router.post("/estoque/entradas/interpretar")
    async def interpretar(data: InterpretarIn, current_user: dict = logado):
        """Texto falado ou itens da nota -> linhas para conferir. Não grava nada."""
        ctx = await contexto()
        linhas = []

        def convertido(qtd, medida, s):
            if not medida or qtd is None:
                return qtd, None
            try:
                return round(cmv.to_stock_qty(qtd, medida, s.get("unit")), 3), None
            except cmv.UnitError:
                return None, f"Veio {qtd:g} {medida}, mas o estoque conta em {_opcao(s)['unidade']}. Digite a quantidade."

        for x in en.lista_falada(data.texto or ""):
            s, certo = en.parecido(x["nome"], ctx.estoque)
            qtd, aviso = convertido(x["quantidade"], x["medida"], s) if s else (x["quantidade"], None)
            if x["fardo_sem_conta"]:
                qtd, aviso = None, "Falou em fardo ou caixa: digite quantas unidades vieram."
            if s is None:
                aviso = "Não achei esse item no estoque. Escolha na lista."
            linhas.append({"lido": x["nome"], "stock_item_id": s["id"] if s else None, "quantidade": qtd, "custo_total": None,
                           "conferir": not certo or qtd is None, "aviso": aviso, "nome_lido": None, "quantidade_lida": None})
        for i in data.itens:
            aprendido = await S.db.stock_aliases.find_one({"chave": en.chave(i.nome)}, {"_id": 0})
            un = i.unidade.strip().upper()
            aviso, certo = None, False
            if aprendido and aprendido["stock_item_id"] in ctx.por_id:
                s, certo, qtd = ctx.por_id[aprendido["stock_item_id"]], True, round(i.quantidade * aprendido["fator"], 3)
            else:
                s = en.casar(i.nome, ctx.estoque)
                qtd, aviso = convertido(i.quantidade, UNIDADE_NOTA.get(un), s) if s else (None, None)
                certo = s is not None and qtd is not None
                if s and un in EMBALAGEM:
                    certo, aviso = False, f"A nota traz {i.quantidade:g} {un}. Confira quantas unidades são."
            linhas.append({"lido": i.nome, "stock_item_id": s["id"] if s else None, "quantidade": qtd,
                           "custo_total": i.valor_total or None, "conferir": not certo, "aviso": aviso,
                           "nome_lido": i.nome, "quantidade_lida": i.quantidade})
        return {"linhas": linhas, "itens": [_opcao(s) for s in sorted(ctx.estoque, key=lambda s: en.sem_acento(s["name"]))]}

    @api_router.post("/estoque/entradas")
    async def dar_entrada(data: EntradaIn, current_user: dict = logado):
        """Soma no estoque. Com custo, o custo unitário vira a média ponderada (como na produção)."""
        estoque = {s["id"]: s async for s in S.db.stock.find(
            {"id": {"$in": [x.stock_item_id for x in data.linhas]}, **NOT_DELETED}, {"_id": 0})}
        if any(x.stock_item_id not in estoque for x in data.linhas):
            raise HTTPException(status_code=422, detail="Item de estoque não encontrado")
        nomes = {}
        for sid, s in estoque.items():
            nomes[sid] = await S._stock_item_name(s)
        linhas = []
        for x in data.linhas:
            s = estoque[x.stock_item_id]
            antes = float(s.get("unit_cost") or 0)
            depois = antes
            if x.custo_total:
                saldo = max(0.0, float(s.get("quantity") or 0)) if antes > 0 else 0.0
                depois = cmv.round_unit_cost((saldo * antes + x.custo_total) / (saldo + x.quantidade))
            linhas.append({"stock_item_id": s["id"], "nome": nomes[s["id"]], "quantidade": x.quantidade,
                           "unidade": cmv.STOCK_UNIT_LABEL.get(s.get("unit"), s.get("unit")),
                           "custo_total": x.custo_total, "custo_antes": antes, "custo_depois": depois})
            s["quantity"], s["unit_cost"] = float(s.get("quantity") or 0) + x.quantidade, depois
        doc = {"id": data.request_id, "origem": data.origem, "despesa_id": data.despesa_id, "linhas": linhas,
               "desfeita": False, "criado_por": quem(current_user), "criado_em": _agora()}
        try:
            await S.db.stock_entries.insert_one(dict(doc))
        except DuplicateKeyError:
            return await S.db.stock_entries.find_one({"id": data.request_id}, {"_id": 0})
        for n in linhas:
            muda = {"last_updated": _agora()}
            if n["custo_depois"] != n["custo_antes"]:
                muda["unit_cost"] = n["custo_depois"]
            await S.db.stock.update_one({"id": n["stock_item_id"]}, {"$inc": {"quantity": n["quantidade"]}, "$set": muda})
        for x in data.linhas:  # da próxima vez, o item da nota já vem certo
            if x.nome_lido and x.quantidade_lida and en.chave(x.nome_lido):
                c = en.chave(x.nome_lido)
                await S.db.stock_aliases.update_one({"chave": c}, {"$set": {
                    "chave": c, "nome": x.nome_lido, "stock_item_id": x.stock_item_id,
                    "fator": x.quantidade / x.quantidade_lida, "atualizado_em": _agora()}}, upsert=True)
        await S.emit_admins("stock_updated", await S.db.stock.find(NOT_DELETED, {"_id": 0}).to_list(500))
        return doc

    @api_router.get("/estoque/entradas")
    async def listar_entradas(limit: int = Query(20, ge=1, le=100), despesa_id: Optional[str] = Query(None, max_length=64),
                              current_user: dict = logado):
        q = {"despesa_id": despesa_id} if despesa_id else {}
        return await S.db.stock_entries.find(q, {"_id": 0}).sort("criado_em", -1).limit(limit).to_list(limit)

    @api_router.post("/estoque/entradas/{entrada_id}/desfazer")
    async def desfazer(entrada_id: str, current_user: dict = logado):
        """Tira do estoque o que a entrada somou. O custo volta só se ninguém mexeu nele depois."""
        e = await S.db.stock_entries.find_one({"id": entrada_id}, {"_id": 0})
        if not e:
            raise HTTPException(status_code=404, detail="Entrada não encontrada")
        r = await S.db.stock_entries.update_one({"id": entrada_id, "desfeita": False}, {"$set": {
            "desfeita": True, "desfeita_por": quem(current_user), "desfeita_em": _agora()}})
        if r.modified_count != 1:
            raise HTTPException(status_code=409, detail="Essa entrada já foi desfeita")
        for n in reversed(e["linhas"]):
            await S.db.stock.update_one({"id": n["stock_item_id"]}, {"$inc": {"quantity": -n["quantidade"]},
                                                                    "$set": {"last_updated": _agora()}})
            if n["custo_depois"] != n["custo_antes"]:
                await S.db.stock.update_one({"id": n["stock_item_id"], "unit_cost": n["custo_depois"]},
                                            {"$set": {"unit_cost": n["custo_antes"]}})
        return {"message": "Entrada desfeita"}
