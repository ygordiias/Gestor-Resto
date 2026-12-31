"""Rotas do bot (só admin), em /api/bot. Sem ligação com o WhatsApp por enquanto.

- POST /bot/conversar  conversa de teste pelo Gestor
- GET  /bot/config     link da loja, categorias que contam como lanche, IA
- PUT  /bot/config
- GET  /bot/status     lanches do cardápio sem referência no bot e referências
                       ainda não revisadas
"""
import hashlib
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Literal, Optional, Tuple
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

import delivery_zones
import fidelidade
import order_billing as billing
import order_numbers
import promotions
import site_catalog
from whatsapp.privacidade import texto_minimo
from . import alta_demanda, cerebro, funcionamento, ia, nomes, telefone as tel

logger = logging.getLogger("bot")

CONFIG_ID = "bot"
# Domínio do cliente. É o mesmo de frontend/src/lib/enderecoDaLoja.js: mude nos dois.
SITE_DA_LOJA = "https://emausburguer.com.br"
_NOSSOS_SITES = {"emausburguer.com.br", "www.emausburguer.com.br", "gestorresto.com.br", "www.gestorresto.com.br"}
# Categorias marcadas na 1ª vez (antes de o admin salvar): hambúrgueres e
# especiais (peixe, frango, vegano), que também têm nome bíblico.
_CATEGORIA_LANCHE_PADRAO = re.compile(r"hamb|burger|lanche|especia|artesana|vegan|peixe|frango|tilapia")


class BotConversa(BaseModel):
    mensagem: str = Field(min_length=1, max_length=1000)
    nome: Optional[str] = Field(default=None, max_length=80)
    telefone: Optional[str] = Field(default=None, max_length=30)
    tratamento: Optional[Literal["irmao", "irma"]] = None


class BotConfig(BaseModel):
    link_loja: Optional[str] = Field(default=None, max_length=300)
    categorias_lanche: List[str] = Field(default_factory=list)
    ia_ativa: bool = False
    alta_demanda: Optional[bool] = None  # None = não muda


async def ler_config(db) -> dict:
    salvo = await db.settings.find_one({"_id": CONFIG_ID}, {"_id": 0}) or {}
    categorias = await db.categories.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(None)
    marcadas = salvo.get("categorias_lanche")
    if marcadas is None:
        marcadas = [c["id"] for c in categorias if _CATEGORIA_LANCHE_PADRAO.search(nomes.normalizar(c.get("name")))]
    return {"link_loja": salvo.get("link_loja") or None, "categorias_lanche": marcadas,
            "ia_ativa": bool(salvo.get("ia_ativa")), "alta_demanda": bool(salvo.get("alta_demanda")),
            "categorias": categorias,
            "padrao": salvo.get("categorias_lanche") is None}


def links_do_site(link: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """(link para pedir, link das reservas) a partir do link salvo na tela do bot.

    Sem link salvo, ou com a página inicial de um dos nossos domínios (o da equipe também),
    vale o cardápio do domínio do cliente. Em outro site, só o endereço ("https://site") vira
    "https://site/pedir"; com caminho, vale como foi salvo. As reservas ficam em "/reservar".
    """
    partes = urlsplit(link or SITE_DA_LOJA)
    if partes.netloc.lower() in _NOSSOS_SITES and partes.path.rstrip("/") in ("", "/pedir", "/cardapio"):
        return f"{SITE_DA_LOJA}/cardapio", f"{SITE_DA_LOJA}/reservar"
    site = f"{partes.scheme}://{partes.netloc}"
    return (link if partes.path.strip("/") else f"{site}/pedir"), f"{site}/reservar"


async def _produtos(db) -> List[dict]:
    """Produtos com o preço que o cliente paga no site: o do site e a promoção de agora."""
    produtos = await db.products.find(
        {}, {"_id": 0, "id": 1, "name": 1, "description": 1, "price": 1, "site_price": 1, "is_available": 1, "type": 1,
             "category_id": 1, "site_visible": 1, "deleted": 1}).to_list(None)  # deleted: o Contexto separa
    promos = await db.promotions.find({"is_active": True}, {"_id": 0}).to_list(None)
    agora = promotions.now_local()
    for p in produtos:
        p["price"] = site_catalog.direct_price(p)
        melhor = promotions.best_for(promos, p, billing.cents(p["price"]), "cardapio", agora)
        if melhor:
            p["price"] = round(melhor[1] / 100, 2)
    return produtos


async def carregar_contexto(db, config: dict) -> cerebro.Contexto:
    produtos = await _produtos(db)
    situacao = await funcionamento.situacao(db)
    link_loja, link_reservas = links_do_site(config["link_loja"])
    # Os mesmos dados do GET /api/public/config.
    loja = await db.settings.find_one({"_id": "public_config"}, {"_id": 0, "address": 1}) or {}
    entrega = delivery_zones.settings_view(await db.settings.find_one({"_id": delivery_zones.SETTINGS_ID}, {"_id": 0}))
    bairros = delivery_zones.public_view(await db.delivery_zones.find({}, {"_id": 0}).to_list(None))
    return cerebro.Contexto(produtos=produtos, categorias_lanche=set(config["categorias_lanche"]),
                            categorias={c["id"]: c.get("name") or "" for c in config["categorias"]},
                            horario=situacao["horario"], aberto=situacao["aberto"], quando=situacao["quando"],
                            link_loja=link_loja, link_reservas=link_reservas,
                            cupons=await fidelidade.cupons_publicos(), endereco=(loja.get("address") or "").strip() or None,
                            bairros=bairros, entrega_ligada=entrega["enabled"] and bool(bairros),
                            pedido_minimo=entrega["min_order"])


def comparar_cardapio(ctx: cerebro.Contexto) -> dict:
    """Lanches do cardápio sem referência e referências que não estão no cardápio."""
    lanches = [p for p in ctx.produtos if p.get("category_id") in ctx.categorias_lanche and p.get("name")]
    sem_referencia = sorted({p["name"] for p in lanches if not nomes.referencia_de(p["name"])
                             and not nomes.sem_referencia_esperada(p["name"])})
    fora = sorted(r["nome"] for r in nomes.referencias()
                  if not any(nomes.nomes_iguais(p["name"], r["nome"]) for p in lanches))
    nao_revisadas = [r["nome"] for r in nomes.referencias() if not r.get("revisado")]
    return {"lanches_sem_referencia": sem_referencia, "referencias_fora_do_cardapio": fora,
            "referencias_nao_revisadas": nao_revisadas}


async def verificar_referencias(db) -> dict:
    """Usado no início do servidor e na tela: registra aviso no log."""
    resultado = comparar_cardapio(await carregar_contexto(db, await ler_config(db)))
    if resultado["lanches_sem_referencia"]:
        logger.warning("[BOT] lanches do cardápio sem referência no bot: %s",
                       ", ".join(resultado["lanches_sem_referencia"]))
    return resultado


def _telefone_hash(telefone: Optional[str]) -> Optional[str]:
    digitos = re.sub(r"\D", "", telefone or "")
    return hashlib.sha256(digitos.encode()).hexdigest() if digitos else None


async def _primeira_do_dia(db, telefone: Optional[str]) -> bool:
    """1ª mensagem do dia de operação (vira às 05:00) deste telefone."""
    chave = _telefone_hash(telefone)
    if not chave:
        return False
    dia = order_numbers.business_date(datetime.now(timezone.utc), await order_numbers.start_hour(db))
    antes = await db.bot_sessoes.find_one({"telefone_hash": chave}, {"_id": 0, "dia": 1})
    if antes and antes.get("dia") == dia:
        return False
    await db.bot_sessoes.update_one({"telefone_hash": chave}, {"$set": {"dia": dia}}, upsert=True)
    return True


# Status do pedido pelo telefone ou pelo número (5B): pedidos online do site, do WhatsApp, do iFood
# e da 99, das últimas 24 h; responde só status e Nº, nunca endereço nem itens.
STATUS_TEXTO = {
    "pending": "foi recebido e está aguardando o preparo",
    "preparing": "está em preparo",
    "out_for_delivery": "já saiu para a entrega",
    "left_kitchen": "já saiu da nossa cozinha",
    "delivered": "já foi entregue",
    "cancelled": "foi cancelado",
}


def texto_status(pedido: dict) -> str:
    status = alta_demanda.etapa(pedido)
    if status == "ready":
        frase = ("está pronto e aguardando a retirada" if pedido.get("delivery_type") == "pickup"
                 else "está pronto e vai sair para a entrega")
    else:
        frase = STATUS_TEXTO.get(status) or "está em andamento"
    return f"{alta_demanda.rotulo(pedido)} {frase} 🙏"


async def achar_pedido(db, telefone: Optional[str], codigo: Optional[str] = None,
                       agora: Optional[datetime] = None) -> Optional[dict]:
    """Pedido online das últimas 24 h: pelo número que o cliente escreveu; sem ele, pelo telefone.

    Com vários do mesmo telefone, vale o que ainda está em andamento e, entre eles, o mais novo.
    """
    agora = agora or datetime.now(timezone.utc)
    desde = (agora - timedelta(hours=24)).isoformat()
    candidatos = await db.orders.find(
        {"source": "online", "origin": {"$in": ["web", "whatsapp", "nostfood"]}, "created_at": {"$gte": desde},
         "is_test": {"$ne": True}},
        {"_id": 0, "id": 1, "source": 1, "origin": 1, "customer_phone": 1, "status": 1, "is_closed": 1, "order_code": 1,
         "order_number": 1, "delivery_type": 1, "created_at": 1, "items.status": 1, "items.counter_item": 1,
         "delivery_out_at": 1, "delivery_cash": 1, "external_source": 1, "external_display_code": 1,
         "external_origin_platform": 1, "nostfood_status": 1}).to_list(None)
    meus = [p for p in candidatos if codigo and codigo in (p.get("order_code"), str(p.get("external_display_code") or ""))]
    if not meus and tel.chave(telefone):
        meus = [p for p in candidatos if tel.mesmo_telefone(p.get("customer_phone"), telefone)]
    return max(meus, default=None, key=lambda p: (
        alta_demanda.etapa(p) not in ("delivered", "cancelled", "left_kitchen"), str(p.get("created_at") or "")))


async def status_do_pedido(db, telefone: Optional[str], agora: Optional[datetime] = None,
                           codigo: Optional[str] = None) -> str:
    if not tel.chave(telefone) and not codigo:
        return ("Para consultar, preciso que a mensagem venha do WhatsApp usado no pedido 🙏 "
                "Se preferir, chamo um atendente da casa.")
    pedido = await achar_pedido(db, telefone, codigo, agora)
    if not pedido:
        return ("Não encontrei pedido feito com este número nas últimas 24 horas 🙏 "
                "Se foi por outro telefone, me mande o *número do pedido* ou escreva *atendente*.")
    return texto_status(pedido)


async def atender(db, mensagem: str, cliente: Optional[dict] = None, consultas: Optional[dict] = None) -> dict:
    """Ponto de entrada do bot (tela de teste e WhatsApp).

    `consultas`: {"pedido_id", "vezes"} da conversa, para o modo alta demanda variar o texto e
    chamar a equipe. A resposta traz `consulta` {pedido_id, vezes, avisar} quando falou de um pedido.
    """
    config = await ler_config(db)
    telefone = (cliente or {}).get("telefone")
    codigo = alta_demanda.codigo_na_frase(mensagem)
    ctx = await carregar_contexto(db, config)
    saudar = await _primeira_do_dia(db, telefone)
    resposta = cerebro.responder(mensagem, ctx, cliente, saudar)
    resposta["ia"] = False
    saudacao = f"{cerebro._saudacao_texto(cliente)} " if saudar else ""

    if config["alta_demanda"]:
        sobre_pedido = alta_demanda.fala_do_pedido(mensagem)
        pedido = None
        if sobre_pedido or alta_demanda.pergunta_de_tempo(mensagem):
            pedido = await achar_pedido(db, telefone, codigo)
            # "quanto tempo demora?" de quem não tem pedido em andamento é pergunta de entrega.
            sobre_pedido = sobre_pedido or bool(pedido and alta_demanda.etapa(pedido) in alta_demanda.ESPERANDO)
        if sobre_pedido:
            pedido_id = (pedido or {}).get("id")
            antes = consultas or {}
            vezes = (antes.get("vezes") or 0) + 1 if antes and antes.get("pedido_id") == pedido_id else 1
            pronta = alta_demanda.responder(pedido, vezes)
            resposta.update(texto=f"{saudacao}{pronta['texto']}", intencao="status_pedido", lanche=None,
                            encaminhar_humano=pronta["humano"],
                            consulta={"pedido_id": pedido_id, "vezes": vezes, "avisar": pronta["avisar"]})
            return resposta
        if resposta["intencao"] in ("pedido", "entrega") and ctx.aberto is not False:
            resposta["texto"] += alta_demanda.MOVIMENTO
    if resposta["intencao"] == "status_pedido" or (
            resposta["intencao"] == "fora_do_escopo" and alta_demanda.so_o_codigo(mensagem)):
        resposta["intencao"] = "status_pedido"
        resposta["texto"] = f"{saudacao}{await status_do_pedido(db, telefone, codigo=codigo)}"
    if resposta["intencao"] == "fora_do_escopo":
        texto = await ia.responder(texto_minimo(mensagem), ctx, config["ia_ativa"])
        if texto:
            resposta.update(texto=texto, ia=True)
    return resposta


def register_bot_routes(api_router, get_db, require_role, UserRole):
    admin = require_role([UserRole.ADMIN])

    @api_router.post("/bot/conversar")
    async def bot_conversar(data: BotConversa, current_user: dict = Depends(admin)):
        db = get_db()
        cliente = {"nome": data.nome, "telefone": data.telefone, "tratamento": data.tratamento}
        resposta = await atender(db, data.mensagem, cliente)
        # Histórico do teste, sem telefone nem nome do cliente.
        texto_salvo = resposta["texto"]
        primeiro_nome = (data.nome or "").strip().split(" ")[0]
        if primeiro_nome:
            texto_salvo = texto_salvo.replace(primeiro_nome, "{nome}")
        await db.bot_conversas.insert_one({
            "id": str(uuid.uuid4()), "at": datetime.now(timezone.utc).isoformat(),
            "mensagem": data.mensagem, "resposta": texto_salvo, "intencao": resposta["intencao"],
            "lanche": resposta["lanche"], "ia": resposta["ia"], "por_id": current_user.get("id"),
            "por_nome": current_user.get("name"), "origem": "teste_admin",
        })
        return resposta

    @api_router.get("/bot/config")
    async def bot_ler_config(current_user: dict = Depends(admin)):
        config = await ler_config(get_db())
        config["ia"] = {"chave_configurada": ia.chave_configurada(), "modelo": ia.modelo()}
        return config

    @api_router.put("/bot/config")
    async def bot_salvar_config(data: BotConfig, current_user: dict = Depends(admin)):
        db = get_db()
        link = (data.link_loja or "").strip() or None
        if link and not re.match(r"^https?://\S+$", link):
            raise HTTPException(status_code=422, detail="Link da loja deve começar com http:// ou https://")
        existentes = {c["id"] for c in await db.categories.find({}, {"_id": 0, "id": 1}).to_list(None)}
        desconhecidas = [c for c in data.categorias_lanche if c not in existentes]
        if desconhecidas:
            raise HTTPException(status_code=422, detail="Categoria não encontrada")
        await db.settings.update_one({"_id": CONFIG_ID}, {"$set": {
            "link_loja": link, "categorias_lanche": list(dict.fromkeys(data.categorias_lanche)),
            "ia_ativa": data.ia_ativa,
            **({} if data.alta_demanda is None else {"alta_demanda": data.alta_demanda}), "updated_at": datetime.now(timezone.utc).isoformat(),
            "updated_by": current_user.get("name")}}, upsert=True)
        return await bot_ler_config(current_user)

    @api_router.get("/bot/status")
    async def bot_status(current_user: dict = Depends(admin)):
        return await verificar_referencias(get_db())
