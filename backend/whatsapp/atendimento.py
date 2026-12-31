"""Atendimento pelo WhatsApp (5B): bot + fila humana no Gestor.

Regras (definidas pelo dono em 08/12/2026):
- Quem atende no Gestor: admin e caixa (os perfis que já veem dados pessoais).
- Cada conversa está em modo "bot" ou "humano". Pedido de atendente (reclamação,
  cancelamento, alergia...) passa para "humano" e entra na fila. Em "humano" o
  bot fica calado até alguém clicar em "Devolver ao bot" ou "Encerrar".
- Ninguém assumiu em 5 min: o bot manda UMA vez por espera "nossa equipe já vai
  te responder"; com a loja fechada, o texto de loja fechada.
- Loja fechada: o bot continua respondendo; o pedido de atendente fica na fila.
- Atendente só responde dentro da janela de 24 h da Meta (desde a última
  mensagem do cliente).
- Áudio, foto e outros: "por enquanto só consigo ler mensagens de texto".
- Mensagens que o restaurante inicia (modelos da Meta) ficam fora da 5B.
- Conversas e mensagens são apagadas depois de 30 dias (WHATSAPP_RETENCAO_DIAS). Cartão e
  CPF escritos no chat não são guardados (privacidade.py).
- Bot desligado por padrão (WHATSAPP_BOT_ENABLED). A rota /whatsapp/simular
  (admin) funciona desligada: grava como se viesse da Meta, sem enviar nada.
"""
import asyncio
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

from bot import alta_demanda, cerebro, funcionamento
from bot import rotas as bot_rotas
from bot import telefone as tel
from . import meta
from .privacidade import primeiro_nome, texto_minimo

logger = logging.getLogger("whatsapp")

RETENCAO_PADRAO_DIAS = 30
SESSAO_DIAS = 2  # bot_sessoes só serve para saudar uma vez por dia
ESPERA_AVISO = timedelta(minutes=5)
JANELA_META = timedelta(hours=24)

TEXTO_MIDIA = ("Por enquanto só consigo ler mensagens de texto 🙏 Pode escrever o que precisa? "
               "Se preferir uma pessoa, escreva *atendente*.")
TEXTO_ATENDENTE_ABERTO = "Paz do Senhor! 🙏 Claro, vou chamar um atendente da casa para te ajudar."
TEXTO_ATENDENTE_FECHADO = ("Paz do Senhor! 🙏 No momento estamos fechados: sua mensagem ficou na fila e a equipe "
                           "responde quando abrirmos.")
TEXTO_PASSOU_ABERTO = "Sinto muito por isso 🙏 Vou chamar um atendente da casa para te ajudar."
TEXTO_PASSOU_FECHADO = ("Sinto muito por isso 🙏 No momento estamos fechados: sua mensagem ficou na fila "
                        "e a equipe responde quando abrirmos.")
TEXTO_ESPERA_ABERTO = "Nossa equipe já vai te responder 🙏 Obrigado pela paciência."
TEXTO_ESPERA_FECHADO = ("No momento estamos fechados 🙏 Sua mensagem está na fila e a equipe responde "
                        "quando abrirmos.")


def retencao_dias() -> int:
    try:
        return max(1, int(os.environ.get("WHATSAPP_RETENCAO_DIAS") or RETENCAO_PADRAO_DIAS))
    except ValueError:
        return RETENCAO_PADRAO_DIAS


def _agora() -> datetime:
    return datetime.now(timezone.utc)


async def loja_aberta(db) -> bool:
    """Aberta agora no relógio de São Paulo; sem configuração conta como aberta."""
    return (await funcionamento.situacao(db))["aberto"] is not False


# ---------------------------------------------------------------- gravação
async def _conversa(db, wa_id: str, nome: Optional[str], simulada: bool, agora: datetime) -> dict:
    conversa = await db.whatsapp_conversas.find_one({"wa_id": wa_id}, {"_id": 0})
    if conversa:
        if nome and nome != conversa.get("nome_perfil"):
            await db.whatsapp_conversas.update_one({"id": conversa["id"]}, {"$set": {"nome_perfil": nome}})
            conversa["nome_perfil"] = nome
        return conversa
    conversa = {"id": str(uuid.uuid4()), "wa_id": wa_id, "nome_perfil": nome, "modo": "bot",
                "aguardando": False, "espera_desde": None, "aviso_espera_enviado": False,
                "atendente_id": None, "atendente_nome": None, "nao_lidas": 0, "simulada": simulada,
                "created_at": agora.isoformat(), "ultima_msg_at": agora.isoformat(),
                "ultima_msg_cliente_at": None}
    try:
        await db.whatsapp_conversas.insert_one(dict(conversa))
    except DuplicateKeyError:  # duas mensagens do mesmo número ao mesmo tempo
        conversa = await db.whatsapp_conversas.find_one({"wa_id": wa_id}, {"_id": 0})
    return conversa


async def _gravar(db, conversa: dict, direcao: str, autor: str, texto: Optional[str], agora: datetime,
                  **extra) -> dict:
    msg = {"id": str(uuid.uuid4()), "conversa_id": conversa["id"], "direcao": direcao, "autor": autor,
           "texto": texto_minimo(texto), "at": agora.isoformat(), **extra}
    await db.whatsapp_mensagens.insert_one(dict(msg))
    await db.whatsapp_conversas.update_one({"id": conversa["id"]}, {"$set": {"ultima_msg_at": msg["at"]}})
    return msg


async def _enviar(db, conversa: dict, texto: str, autor: str, agora: datetime, **extra) -> dict:
    """Envia (ou só grava, se simulada/desligado) e registra a mensagem de saída."""
    if conversa.get("simulada"):
        resultado = {"status": "simulada", "wa_message_id": None}
    else:
        resultado = await meta.enviar_texto(conversa["wa_id"], texto)
    return await _gravar(db, conversa, "saida", autor, texto, agora, status=resultado["status"],
                         wa_message_id_saida=resultado["wa_message_id"], **extra)


async def _avisar_equipe(srv, conversa_id: str) -> None:
    """Socket só para quem tem Atendimento WhatsApp (dados pessoais). Sem texto da conversa."""
    db = srv.db
    aguardando = await db.whatsapp_conversas.count_documents({"aguardando": True})
    try:
        await srv.sio.emit("whatsapp_update", {"conversa_id": conversa_id, "aguardando": aguardando},
                           room=srv.socket_codigo_room("atendimento"))
    except Exception as exc:  # noqa: BLE001 - aviso em tempo real não pode derrubar o atendimento
        logger.warning("[WHATSAPP] aviso por socket falhou (%s)", type(exc).__name__)


# ---------------------------------------------------------------- entrada
async def processar_mensagem(srv, entrada: dict, simulada: bool = False) -> Optional[dict]:
    """Uma mensagem recebida (já lida do formato da Meta). Devolve a conversa ou None (repetida)."""
    db = srv.db
    agora = _agora()
    try:
        await db.whatsapp_mensagens.insert_one({
            "id": str(uuid.uuid4()), "wa_message_id": entrada["wa_message_id"], "conversa_id": None,
            "direcao": "entrada", "autor": "cliente", "tipo": entrada.get("tipo") or "text",
            "texto": texto_minimo(entrada.get("texto")), "at": agora.isoformat(), "status": "recebida"})
    except DuplicateKeyError:
        return None  # a Meta reenviou a mesma mensagem
    conversa = await _conversa(db, entrada["wa_id"], primeiro_nome(entrada.get("nome")), simulada, agora)
    await db.whatsapp_mensagens.update_one({"wa_message_id": entrada["wa_message_id"]},
                                           {"$set": {"conversa_id": conversa["id"]}})
    await db.whatsapp_conversas.update_one({"id": conversa["id"]}, {
        "$set": {"ultima_msg_cliente_at": agora.isoformat(), "ultima_msg_at": agora.isoformat()},
        "$inc": {"nao_lidas": 1}})

    if conversa.get("modo") == "humano":
        # Bot calado: a equipe responde. Em alta demanda, enquanto ninguém assumiu, ele ainda
        # diz como está o pedido, para o cliente não ficar no vácuo na fila.
        if await _responde_na_fila(db, conversa, entrada):
            await _responder_pedido_na_fila(db, conversa, entrada, agora)
        await _avisar_equipe(srv, conversa["id"])
        return conversa

    if (entrada.get("tipo") or "text") != "text" or not (entrada.get("texto") or "").strip():
        await _enviar(db, conversa, TEXTO_MIDIA, "bot", agora, intencao="midia")
        return conversa

    cliente = {"nome": conversa.get("nome_perfil"), "telefone": conversa["wa_id"]}
    resposta = await bot_rotas.atender(db, entrada["texto"], cliente, conversa.get("consulta_pedido"))
    texto = resposta["texto"]
    await _guardar_consulta(db, conversa, resposta)
    if resposta["encaminhar_humano"]:
        aberta = await loja_aberta(db)
        if resposta.get("consulta"):
            pass  # alta demanda: o texto pronto já diz que a equipe foi chamada
        elif cerebro.so_pediu_atendente(entrada["texto"]):
            texto = TEXTO_ATENDENTE_ABERTO if aberta else TEXTO_ATENDENTE_FECHADO
        else:
            texto = TEXTO_PASSOU_ABERTO if aberta else TEXTO_PASSOU_FECHADO
        await db.whatsapp_conversas.update_one({"id": conversa["id"]}, {"$set": {
            "modo": "humano", "aguardando": True, "espera_desde": agora.isoformat(),
            "aviso_espera_enviado": False, "atendente_id": None, "atendente_nome": None}})
    await _enviar(db, conversa, texto, "bot", agora, intencao=resposta["intencao"], ia=resposta.get("ia", False))
    if resposta["encaminhar_humano"]:
        logger.info("[WHATSAPP] conversa %s passou para atendente humano", conversa["id"])
        await _avisar_equipe(srv, conversa["id"])
    return conversa


async def _guardar_consulta(db, conversa: dict, resposta: dict) -> None:
    consulta = resposta.get("consulta")
    if consulta:
        await db.whatsapp_conversas.update_one({"id": conversa["id"]}, {"$set": {
            "consulta_pedido": {"pedido_id": consulta["pedido_id"], "vezes": consulta["vezes"]},
            "aviso_pedido_id": consulta["pedido_id"] if consulta["avisar"] else None}})


async def _responde_na_fila(db, conversa: dict, entrada: dict) -> bool:
    if conversa.get("atendente_id") or not conversa.get("aguardando"):
        return False
    if (entrada.get("tipo") or "text") != "text" or not alta_demanda.fala_do_pedido(entrada.get("texto")):
        return False
    return (await bot_rotas.ler_config(db))["alta_demanda"]


async def _responder_pedido_na_fila(db, conversa: dict, entrada: dict, agora: datetime) -> None:
    cliente = {"nome": conversa.get("nome_perfil"), "telefone": conversa["wa_id"]}
    resposta = await bot_rotas.atender(db, entrada["texto"], cliente, conversa.get("consulta_pedido"))
    await _guardar_consulta(db, conversa, resposta)
    await _enviar(db, conversa, resposta["texto"], "bot", agora, intencao=resposta["intencao"])


async def atualizar_status(db, item: dict) -> None:
    mapa = {"sent": "enviada", "delivered": "entregue", "read": "lida", "failed": "falhou"}
    status = mapa.get(item.get("status"))
    if status:
        await db.whatsapp_mensagens.update_one({"wa_message_id_saida": item["wa_message_id"]},
                                               {"$set": {"status": status}})


# ---------------------------------------------------------------- tarefas de fundo
async def verificar_esperas(srv, agora: Optional[datetime] = None) -> int:
    """Aviso único por espera para quem pediu atendente e ninguém assumiu em 5 min."""
    db = srv.db
    agora = agora or _agora()
    limite = (agora - ESPERA_AVISO).isoformat()
    pendentes = await db.whatsapp_conversas.find(
        {"aguardando": True, "aviso_espera_enviado": False, "espera_desde": {"$lte": limite}},
        {"_id": 0}).to_list(None)
    if not pendentes:
        return 0
    texto = TEXTO_ESPERA_ABERTO if await loja_aberta(db) else TEXTO_ESPERA_FECHADO
    enviados = 0
    for conversa in pendentes:
        marcou = await db.whatsapp_conversas.update_one(
            {"id": conversa["id"], "aguardando": True, "aviso_espera_enviado": False},
            {"$set": {"aviso_espera_enviado": True}})
        if marcou.modified_count:
            await _enviar(db, conversa, texto, "bot", agora, intencao="aviso_espera")
            enviados += 1
    return enviados


async def avisar_saidas(srv, agora: Optional[datetime] = None) -> int:
    """Cumpre o "eu te aviso quando sair" do modo alta demanda. Uma vez por promessa."""
    db = srv.db
    agora = agora or _agora()
    desde = (agora - JANELA_META).isoformat()
    conversas = await db.whatsapp_conversas.find(
        {"aviso_pedido_id": {"$ne": None}, "ultima_msg_cliente_at": {"$gte": desde}}, {"_id": 0}).to_list(None)
    enviados = 0
    for conversa in conversas:
        pedido = await db.orders.find_one({"id": conversa["aviso_pedido_id"]}, {"_id": 0})
        if pedido and alta_demanda.etapa(pedido) in alta_demanda.ESPERANDO and not alta_demanda.aviso_de_saida(pedido):
            continue
        marcou = await db.whatsapp_conversas.update_one(
            {"id": conversa["id"], "aviso_pedido_id": conversa["aviso_pedido_id"]}, {"$set": {"aviso_pedido_id": None}})
        texto = alta_demanda.aviso_de_saida(pedido) if pedido else None
        if marcou.modified_count and texto:  # entregue ou cancelado: não há mais o que avisar
            await _enviar(db, conversa, texto, "bot", agora, intencao="aviso_saida")
            enviados += 1
    return enviados


async def limpar_antigas(db, agora: Optional[datetime] = None) -> dict:
    agora = agora or _agora()
    limite = (agora - timedelta(days=retencao_dias())).isoformat()
    msgs = await db.whatsapp_mensagens.delete_many({"at": {"$lt": limite}})
    conversas = await db.whatsapp_conversas.delete_many({"ultima_msg_at": {"$lt": limite}})
    sessoes = await db.bot_sessoes.delete_many(
        {"dia": {"$lt": (agora - timedelta(days=SESSAO_DIAS)).date().isoformat()}})
    return {"mensagens": msgs.deleted_count, "conversas": conversas.deleted_count,
            "sessoes": sessoes.deleted_count}


async def _laco_de_fundo(srv) -> None:
    rodadas = 0
    while True:
        try:
            await verificar_esperas(srv)
            await avisar_saidas(srv)
            if rodadas % 60 == 0:  # limpeza 1 vez por hora
                apagados = await limpar_antigas(srv.db)
                if any(apagados.values()):
                    logger.info("[WHATSAPP] limpeza de %s dias: %s", retencao_dias(), apagados)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[WHATSAPP] tarefa de fundo falhou (%s)", type(exc).__name__)
        rodadas += 1
        await asyncio.sleep(60)


# ---------------------------------------------------------------- rotas
class Simulacao(BaseModel):
    telefone: str = Field(min_length=8, max_length=30)
    nome: Optional[str] = Field(default=None, max_length=80)
    texto: Optional[str] = Field(default=None, max_length=1000)
    tipo: Literal["text", "audio", "image"] = "text"


class Resposta(BaseModel):
    texto: str = Field(min_length=1, max_length=4096)


def _publica(conversa: dict) -> dict:
    return {k: v for k, v in conversa.items() if k != "_id"}


def register(api_router, app, srv):
    """srv = o módulo server (srv.db muda nos testes)."""
    equipe = srv.require_role([srv.UserRole.ADMIN, srv.UserRole.CASHIER])
    admin = srv.require_role([srv.UserRole.ADMIN])
    estado = {}

    async def _conversa_ou_404(conversa_id: str) -> dict:
        conversa = await srv.db.whatsapp_conversas.find_one({"id": conversa_id}, {"_id": 0})
        if not conversa:
            raise HTTPException(status_code=404, detail="Conversa não encontrada")
        return conversa

    # ---------------- webhook da Meta
    # A verificação funciona com o bot desligado (só exige WHATSAPP_VERIFY_TOKEN): dá para
    # cadastrar a URL no painel da Meta antes de ligar o bot.
    meta.proteger_log_de_acesso()

    @api_router.get("/whatsapp/webhook")
    async def whatsapp_verificar(request: Request):
        q = request.query_params
        if q.get("hub.mode") == "subscribe" and meta.token_de_verificacao_ok(q.get("hub.verify_token")):
            return PlainTextResponse(q.get("hub.challenge") or "")
        raise HTTPException(status_code=403, detail="Token de verificação inválido")

    @api_router.post("/whatsapp/webhook")
    async def whatsapp_receber(request: Request):
        corpo = await request.body()
        if not meta.assinatura_ok(corpo, request.headers.get("x-hub-signature-256")):
            logger.warning("[WHATSAPP] webhook com assinatura inválida recusado")
            raise HTTPException(status_code=401, detail="Assinatura inválida")
        if not meta.ligado():
            # 200 para a Meta não ficar reenviando; nada é lido, guardado nem respondido.
            return {"ok": True, "ligado": False}
        try:
            lido = meta.ler_webhook(await request.json())
        except ValueError:
            raise HTTPException(status_code=400, detail="JSON inválido")
        for item in lido["status"]:
            await atualizar_status(srv.db, item)
        for entrada in lido["mensagens"]:
            try:
                await processar_mensagem(srv, entrada)
            except Exception as exc:  # noqa: BLE001 - responde 200 para a Meta não reenviar sem fim
                logger.error("[WHATSAPP] falha ao processar mensagem (%s)", type(exc).__name__)
        return {"ok": True}

    # ---------------- simulação (admin), funciona com o WhatsApp desligado
    @api_router.post("/whatsapp/simular")
    async def whatsapp_simular(data: Simulacao, current_user: dict = Depends(admin)):
        digitos = tel.so_numeros(data.telefone)
        if not tel.chave(digitos):
            raise HTTPException(status_code=422, detail="Telefone inválido")
        if data.tipo == "text" and not (data.texto or "").strip():
            raise HTTPException(status_code=422, detail="Escreva a mensagem")
        entrada = {"wa_message_id": f"sim-{uuid.uuid4()}", "wa_id": digitos, "nome": data.nome,
                   "tipo": data.tipo, "texto": data.texto if data.tipo == "text" else None}
        conversa = await processar_mensagem(srv, entrada, simulada=True)
        mensagens = await srv.db.whatsapp_mensagens.find(
            {"conversa_id": conversa["id"]}, {"_id": 0}).sort("at", 1).to_list(None)
        return {"conversa": _publica(await _conversa_ou_404(conversa["id"])), "mensagens": mensagens[-10:]}

    # ---------------- atendimento (admin e caixa)
    @api_router.get("/whatsapp/status")
    async def whatsapp_status(current_user: dict = Depends(equipe)):
        return {"config": meta.configuracao(),
                "aguardando": await srv.db.whatsapp_conversas.count_documents({"aguardando": True}),
                "retencao_dias": retencao_dias()}

    @api_router.get("/whatsapp/conversas")
    async def whatsapp_conversas(current_user: dict = Depends(equipe)):
        conversas = await srv.db.whatsapp_conversas.find({}, {"_id": 0}).to_list(500)
        conversas.sort(key=lambda c: c.get("ultima_msg_at") or "", reverse=True)
        conversas.sort(key=lambda c: not c.get("aguardando"))  # quem espera atendente primeiro
        agora = _agora()
        for c in conversas:
            ultima = c.get("ultima_msg_cliente_at")
            c["janela_aberta"] = bool(ultima) and datetime.fromisoformat(ultima) >= agora - JANELA_META
        return conversas

    @api_router.get("/whatsapp/conversas/{conversa_id}/mensagens")
    async def whatsapp_mensagens(conversa_id: str, current_user: dict = Depends(equipe)):
        await _conversa_ou_404(conversa_id)
        await srv.db.whatsapp_conversas.update_one({"id": conversa_id}, {"$set": {"nao_lidas": 0}})
        return await srv.db.whatsapp_mensagens.find(
            {"conversa_id": conversa_id}, {"_id": 0}).sort("at", 1).to_list(500)

    async def _mudar(conversa_id: str, campos: dict, current_user: dict) -> dict:
        await _conversa_ou_404(conversa_id)
        await srv.db.whatsapp_conversas.update_one({"id": conversa_id}, {"$set": campos})
        await _avisar_equipe(srv, conversa_id)
        logger.info("[WHATSAPP] conversa %s: %s por %s", conversa_id, campos.get("modo"), current_user.get("name"))
        return await _conversa_ou_404(conversa_id)

    @api_router.post("/whatsapp/conversas/{conversa_id}/assumir")
    async def whatsapp_assumir(conversa_id: str, current_user: dict = Depends(equipe)):
        return await _mudar(conversa_id, {"modo": "humano", "aguardando": False,
                                          "atendente_id": current_user.get("id"),
                                          "atendente_nome": current_user.get("name")}, current_user)

    @api_router.post("/whatsapp/conversas/{conversa_id}/devolver")
    async def whatsapp_devolver(conversa_id: str, current_user: dict = Depends(equipe)):
        return await _mudar(conversa_id, {"modo": "bot", "aguardando": False, "espera_desde": None,
                                          "atendente_id": None, "atendente_nome": None}, current_user)

    @api_router.post("/whatsapp/conversas/{conversa_id}/encerrar")
    async def whatsapp_encerrar(conversa_id: str, current_user: dict = Depends(equipe)):
        return await _mudar(conversa_id, {"modo": "bot", "aguardando": False, "espera_desde": None,
                                          "atendente_id": None, "atendente_nome": None,
                                          "encerrada_at": _agora().isoformat(),
                                          "encerrada_por": current_user.get("name")}, current_user)

    @api_router.post("/whatsapp/conversas/{conversa_id}/responder")
    async def whatsapp_responder(conversa_id: str, data: Resposta, current_user: dict = Depends(equipe)):
        conversa = await _conversa_ou_404(conversa_id)
        agora = _agora()
        ultima = conversa.get("ultima_msg_cliente_at")
        if not ultima or datetime.fromisoformat(ultima) < agora - JANELA_META:
            raise HTTPException(status_code=409, detail=(
                "Fora da janela de 24 h da Meta: só dá para responder depois que o cliente mandar uma nova mensagem."))
        if conversa.get("modo") != "humano" or conversa.get("atendente_id") != current_user.get("id"):
            conversa = await _mudar(conversa_id, {"modo": "humano", "aguardando": False,
                                                  "atendente_id": current_user.get("id"),
                                                  "atendente_nome": current_user.get("name")}, current_user)
        msg = await _enviar(srv.db, conversa, data.texto.strip(), "atendente", agora,
                            autor_id=current_user.get("id"), autor_nome=current_user.get("name"))
        if msg["status"] == "falhou":
            raise HTTPException(status_code=502, detail="A Meta não aceitou a mensagem. Tente de novo.")
        return msg

    # ---------------- início e fim do servidor
    async def _inicio():
        estado["tarefa"] = asyncio.create_task(_laco_de_fundo(srv))
        if meta.ligado():
            faltando = [k for k, v in meta.configuracao().items() if k != "ligado" and not v]
            logger.info("[WHATSAPP] ligado%s", f"; faltando: {', '.join(faltando)}" if faltando else "")
        else:
            logger.info("[WHATSAPP] desligado (WHATSAPP_BOT_ENABLED=false); só a simulação funciona")

    async def _fim():
        tarefa = estado.get("tarefa")
        if tarefa:
            tarefa.cancel()

    app.add_event_handler("startup", _inicio)
    app.add_event_handler("shutdown", _fim)
