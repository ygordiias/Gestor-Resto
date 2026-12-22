"""Fase 5B: WhatsApp oficial (backend/whatsapp) com mensagens SIMULADAS no formato da Meta.

- Bot desligado por padrão (WHATSAPP_BOT_ENABLED); assinatura X-Hub-Signature-256; mensagem
  repetida ignorada; avisos de status.
- Bot responde; pedido de atendente vai para a fila; bot calado em "humano";
  aviso único por espera (5 min), com texto de loja fechada quando fechada.
- Atendente (admin e caixa) assume, responde (janela de 24 h), devolve, encerra.
- Status do pedido pelo telefone (com/sem +55, com/sem 9º dígito), só status e Nº.
- Áudio/foto, limpeza depois de 30 dias, nada de dado pessoal fora de admin/caixa.
Nenhuma chamada sai para a internet: o envio para a Meta é substituído.
Rodar: cd backend && python -m pytest tests/test_whatsapp.py
"""
import asyncio
import hashlib
import hmac
import json
import logging
from datetime import datetime, timedelta, timezone

import pytest

import db_indexes
import reservations
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for
from bot import rotas as bot_rotas
from bot import telefone as tel
from whatsapp import atendimento, meta, privacidade

# PR 3: Configurações, entrega, bot e cadastro de mesas são do superadmin.
ADMIN = {"id": "u-admin", "name": "Admin Bia", "email": "admin@x", "role": "superadmin", "is_active": True}
CAIXA = {"id": "u-caixa", "name": "Caixa Ana", "email": "caixa@x", "role": "cashier", "is_active": True}
GARCOM = {"id": "u-garcom", "name": "Garçom Leo", "email": "g@x", "role": "waiter", "is_active": True}
COZINHA = {"id": "u-cozinha", "name": "Cozinha", "email": "k@x", "role": "kitchen", "is_active": True}
SEGREDO = "segredo-do-app-de-teste"
WA = "5516999990000"


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA), dict(GARCOM), dict(COZINHA)]
    fake.categories.docs.append({"id": "c-hamb", "name": "Hambúrgueres", "type": "food"})
    fake.products.docs.append({"id": "p-jonas", "name": "Jonas", "description": "blend e cheddar", "price": 34.9,
                               "type": "food", "category_id": "c-hamb", "is_available": True})
    fake.settings.docs.append({"_id": "public_config", "hours": "18:00 - 23:00", "open": True})
    for colecao, chaves, nome, *opcoes in db_indexes.INDEXES:
        if colecao.startswith("whatsapp_"):
            asyncio.run(getattr(fake, colecao).create_index(chaves, name=nome, **(opcoes[0] if opcoes else {})))
    monkeypatch.setattr(server, "db", fake)
    for k in ("WHATSAPP_BOT_ENABLED", "WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET",
              "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_API_VERSION", "WHATSAPP_RETENCAO_DIAS", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    eventos = []

    async def emit(event, data=None, room=None, **kw):
        eventos.append((event, data, room))
    monkeypatch.setattr(server.sio, "emit", emit)
    fake.eventos = eventos
    return fake


@pytest.fixture
def ligado(monkeypatch, db):
    """WhatsApp ligado, com o envio para a Meta substituído (nada sai para a internet)."""
    monkeypatch.setenv("WHATSAPP_BOT_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_TOKEN", "token-de-teste")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123456")
    monkeypatch.setenv("WHATSAPP_APP_SECRET", SEGREDO)
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verifica-123")
    enviados = []

    async def post_graph(url, token, corpo):
        enviados.append({"url": url, "token": token, **corpo})
        return {"messages": [{"id": f"wamid.saida.{len(enviados)}"}]}
    monkeypatch.setattr(meta, "_post_graph", post_graph)
    return enviados


def payload_texto(texto, wa_id=WA, msg_id="wamid.1", nome="Ana Souza", tipo="text"):
    mensagem = {"from": wa_id, "id": msg_id, "timestamp": "1765200000", "type": tipo}
    if tipo == "text":
        mensagem["text"] = {"body": texto}
    else:
        mensagem[tipo] = {"id": "midia-1", "mime_type": "audio/ogg"}
    return {"object": "whatsapp_business_account", "entry": [{"id": "waba", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"phone_number_id": "123456"},
        "contacts": [{"profile": {"name": nome}, "wa_id": wa_id}], "messages": [mensagem]}}]}]}


def payload_status(saida_id, status):
    return {"entry": [{"changes": [{"field": "messages", "value": {"statuses": [
        {"id": saida_id, "status": status, "recipient_id": WA}]}}]}]}


def webhook(payload, segredo=SEGREDO, assinatura=None):
    corpo = json.dumps(payload).encode()
    if assinatura is None:
        assinatura = "sha256=" + hmac.new(segredo.encode(), corpo, hashlib.sha256).hexdigest()
    return call("POST", "/api/whatsapp/webhook", body=payload, headers={"x-hub-signature-256": assinatura})


def como(user, method, path, body=None):
    return call(method, path, token_for(user["id"]), body)


def conversa(db, wa_id=WA):
    return next(c for c in db.whatsapp_conversas.docs if c["wa_id"] == wa_id)


def mensagens(db, autor=None):
    return [m for m in db.whatsapp_mensagens.docs if autor is None or m["autor"] == autor]


# ------------------------------------------------------------------ telefone
@pytest.mark.parametrize("a,b", [
    ("+55 (16) 99999-0000", "16999990000"), ("5516999990000", "(16) 99999-0000"),
    ("(16) 9999-0000", "+55 16 99999-0000"), ("551699990000", "16 99999 0000"),
    ("99999-0000", "+55 16 99999-0000"), ("16.99999.0000", "5516999990000"),
])
def test_telefone_mesmo_numero_em_formatos_diferentes(a, b):
    assert tel.mesmo_telefone(a, b)


@pytest.mark.parametrize("a,b", [
    ("16999990000", "11999990000"),   # DDD diferente
    ("16999990000", "16999990001"),   # número diferente
    ("", "16999990000"), ("123", "16999990000"), (None, None),
])
def test_telefone_diferente_ou_invalido(a, b):
    assert not tel.mesmo_telefone(a, b)


# ------------------------------------------------------------------ desligado e webhook
def test_desligado_por_padrao_nao_guarda_nem_responde(db, monkeypatch):
    # Sem nenhuma variável: verificação e assinatura são recusadas.
    assert call("GET", "/api/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=&hub.challenge=1")[0] == 403
    assert webhook(payload_texto("oi"))[0] == 401
    # Com os segredos, mas sem a chave ligada: 200 para a Meta, sem guardar nem enviar nada.
    monkeypatch.setenv("WHATSAPP_APP_SECRET", SEGREDO)
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verifica-123")
    url = "/api/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=verifica-123&hub.challenge=42"
    assert asyncio.run(_raw_get(url)) == (200, b"42")
    assert webhook(payload_texto("oi")) == (200, {"ok": True, "ligado": False})
    assert asyncio.run(meta.enviar_texto(WA, "oi")) == {"status": "desligado", "wa_message_id": None}
    assert db.whatsapp_mensagens.docs == [] and db.whatsapp_conversas.docs == []


def test_verify_token_nao_aparece_no_log_de_acesso(caplog):
    with caplog.at_level(logging.INFO, logger="uvicorn.access"):
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d', "1.2.3.4:0", "GET",
            "/api/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=verifica-123&hub.challenge=42", "1.1", 200)
    assert "verifica-123" not in caplog.text
    assert "hub.verify_token=***&hub.challenge=42" in caplog.text


def test_token_e_segredo_nunca_vao_para_o_log(ligado, db, monkeypatch, caplog):
    import httpx

    async def recusa(url, token, corpo):
        pedido = httpx.Request("POST", url, headers={"Authorization": f"Bearer {token}"})
        raise httpx.HTTPStatusError("recusado", request=pedido, response=httpx.Response(401, request=pedido))
    monkeypatch.setattr(meta, "_post_graph", recusa)
    with caplog.at_level(logging.DEBUG):
        assert webhook(payload_texto("oi"))[0] == 200
        assert webhook(payload_texto("oi"), segredo="outro")[0] == 401
    assert "HTTP 401" in caplog.text
    for segredo in ("token-de-teste", SEGREDO, "verifica-123"):
        assert segredo not in caplog.text


def test_mensagem_de_outro_numero_da_conta_e_ignorada(ligado, db):
    payload = payload_texto("oi")
    payload["entry"][0]["changes"][0]["value"]["metadata"]["phone_number_id"] = "999"
    assert webhook(payload)[0] == 200
    assert ligado == [] and db.whatsapp_mensagens.docs == []


def test_verificacao_da_meta(ligado):
    status, _ = call("GET", "/api/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=errado&hub.challenge=42")
    assert status == 403
    sc = asyncio.run(_raw_get("/api/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=verifica-123&hub.challenge=42"))
    assert sc == (200, b"42")


async def _raw_get(path):
    """GET sem JSON (a Meta espera o challenge em texto puro)."""
    path, _, query = path.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": query.encode(), "root_path": "",
             "headers": [], "client": ("127.0.0.1", 1), "server": ("testserver", 80)}
    saida = {"body": b""}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            saida["status"] = m["status"]
        elif m["type"] == "http.response.body":
            saida["body"] += m.get("body", b"")
    await server.app(scope, receive, send)
    return saida["status"], saida["body"]


def test_assinatura_invalida_recusada(ligado, db):
    assert webhook(payload_texto("oi"), segredo="outro")[0] == 401
    assert webhook(payload_texto("oi"), assinatura="")[0] == 401
    assert db.whatsapp_mensagens.docs == [] and ligado == []


def test_bot_responde_pelo_whatsapp_e_mensagem_repetida_e_ignorada(ligado, db):
    assert webhook(payload_texto("por que o lanche chama Jonas?"))[0] == 200
    assert len(ligado) == 1
    envio = ligado[0]
    assert envio["to"] == WA and envio["url"] == "https://graph.facebook.com/v25.0/123456/messages" and envio["token"] == "token-de-teste"
    assert envio["text"]["body"].startswith("O lanche Jonas leva o nome do profeta Jonas (Jonas 1–3)")
    assert webhook(payload_texto("por que o lanche chama Jonas?"))[0] == 200  # a Meta reenviou o mesmo id
    assert len(ligado) == 1 and len(mensagens(db, "cliente")) == 1
    c = conversa(db)
    assert c["nome_perfil"] == "Ana" and c["modo"] == "bot" and c["simulada"] is False
    assert mensagens(db, "bot")[0]["status"] == "enviada"


def test_avisos_de_status_atualizam_a_mensagem(ligado, db):
    webhook(payload_texto("qual o horário?"))
    saida = mensagens(db, "bot")[0]
    webhook(payload_status(saida["wa_message_id_saida"], "delivered"))
    assert mensagens(db, "bot")[0]["status"] == "entregue"
    webhook(payload_status(saida["wa_message_id_saida"], "read"))
    assert mensagens(db, "bot")[0]["status"] == "lida"


def test_falha_da_meta_fica_registrada_sem_derrubar(ligado, db, monkeypatch):
    import httpx

    async def recusa(url, token, corpo):
        raise httpx.ConnectError("sem rede")
    monkeypatch.setattr(meta, "_post_graph", recusa)
    assert webhook(payload_texto("oi"))[0] == 200
    assert mensagens(db, "bot")[0]["status"] == "falhou"


def test_audio_e_foto_pedem_texto(ligado, db):
    webhook(payload_texto(None, tipo="audio", msg_id="wamid.a"))
    assert ligado[-1]["text"]["body"].startswith("Por enquanto só consigo ler mensagens de texto")
    assert mensagens(db, "cliente")[0]["tipo"] == "audio"


# ------------------------------------------------------------------ horário (relógio de São Paulo)
SEMANA = {"1": None, **{d: {"open": "18:00", "close": "23:30"} for d in "2347"},
          **{d: {"open": "18:00", "close": "01:00"} for d in "56"}}


def _relogio(monkeypatch, utc_iso):
    """Servidor em UTC, como no Render."""
    monkeypatch.setattr(reservations, "now_local", lambda: datetime.fromisoformat(utc_iso))


@pytest.mark.parametrize("utc,aberto,trecho", [
    ("2026-12-18T22:00:00+00:00", True, "Estamos abertos agora! A casa fecha amanhã às 01:00."),   # sexta 19:00
    ("2026-12-19T03:30:00+00:00", True, "Estamos abertos agora! A casa fecha hoje às 01:00."),     # sábado 00:30
    ("2026-12-19T04:00:00+00:00", False, "estamos fechados 🙏 A casa abre hoje às 18:00."),         # sábado 01:00
    ("2026-12-18T20:59:00+00:00", False, "estamos fechados 🙏 A casa abre hoje às 18:00."),         # sexta 17:59
    ("2026-12-21T22:00:00+00:00", False, "estamos fechados 🙏 A casa abre amanhã às 18:00."),       # segunda 19:00
])
def test_aberto_ou_fechado_pelo_relogio_de_sao_paulo(ligado, db, monkeypatch, utc, aberto, trecho):
    db.settings.docs.append({"_id": "store_hours", "schedule": SEMANA, "closed_dates": []})
    db.settings.docs[0]["open"] = not aberto  # o interruptor antigo não vale com o horário configurado
    _relogio(monkeypatch, utc)
    webhook(payload_texto("vocês estão abertos?"))
    texto = ligado[-1]["text"]["body"]
    assert trecho in texto
    assert ("segunda: fechado; terça a quinta: 18:00 às 23:30; sexta e sábado: 18:00 às 01:00; "
            "domingo: 18:00 às 23:30") in texto


def test_horario_das_reservas_vale_enquanto_nao_ha_horario_da_loja(ligado, db, monkeypatch):
    db.settings.docs.append({"_id": "reservations", "schedule": SEMANA, "closed_dates": ["2026-12-25"]})
    _relogio(monkeypatch, "2026-12-25T22:00:00+00:00")  # Natal, sexta 19:00
    webhook(payload_texto("que horas abre?"))
    texto = ligado[-1]["text"]["body"]
    assert "fechados 🙏 A casa abre amanhã às 18:00." in texto and "Não abrimos em: 25/12" in texto


def test_atendente_com_a_casa_fechada_pelo_horario(ligado, db, monkeypatch):
    db.settings.docs.append({"_id": "store_hours", "schedule": SEMANA, "closed_dates": []})
    _relogio(monkeypatch, "2026-12-18T12:00:00+00:00")
    webhook(payload_texto("quero cancelar meu pedido"))
    assert ligado[-1]["text"]["body"] == atendimento.TEXTO_PASSOU_FECHADO


# ------------------------------------------------------------------ fila humana
def test_pedido_de_atendente_vai_para_fila_e_bot_fica_calado(ligado, db):
    webhook(payload_texto("quero cancelar meu pedido", msg_id="wamid.1"))
    c = conversa(db)
    assert c["modo"] == "humano" and c["aguardando"] is True and c["espera_desde"]
    assert ligado[-1]["text"]["body"] == atendimento.TEXTO_PASSOU_ABERTO
    pii = [server.socket_role_room(r) for r in server.SOCKET_PII_ROLES]
    assert any(e[0] == "whatsapp_update" and e[2] == pii for e in db.eventos)
    assert all(e[2] == pii for e in db.eventos if e[0] == "whatsapp_update")  # nunca para cozinha/bar/garçom
    antes = len(ligado)
    webhook(payload_texto("alô?", msg_id="wamid.2"))
    assert len(ligado) == antes  # bot calado
    assert conversa(db)["nao_lidas"] == 2


def test_falar_com_atendente_pausa_so_aquela_conversa(ligado, db):
    webhook(payload_texto("falar com atendente", msg_id="wamid.1"))
    assert ligado[-1]["text"]["body"] == atendimento.TEXTO_ATENDENTE_ABERTO
    assert conversa(db)["modo"] == "humano" and conversa(db)["aguardando"] is True
    enviados = len(ligado)
    webhook(payload_texto("qual o horário?", msg_id="wamid.2"))
    assert len(ligado) == enviados                                          # pausado para este cliente
    webhook(payload_texto("qual o horário?", wa_id="5516988880000", msg_id="wamid.3"))
    assert len(ligado) == enviados + 1 and ligado[-1]["to"] == "5516988880000"  # os outros seguem com o bot


def test_links_de_pedir_e_reservar_pelo_whatsapp(ligado, db):
    db.settings.docs.append({"_id": "bot", "link_loja": "https://emaus.exemplo"})
    webhook(payload_texto("quero fazer um pedido", msg_id="wamid.1"))
    assert "https://emaus.exemplo/pedir" in ligado[-1]["text"]["body"]
    assert ligado[-1]["text"]["body"].startswith("Paz do Senhor, Ana")
    webhook(payload_texto("quero reservar uma mesa", msg_id="wamid.2"))
    assert "https://emaus.exemplo/reservar" in ligado[-1]["text"]["body"]
    assert db.orders.docs == [] and db.reservations.docs == []              # o bot não cria nada


def test_loja_fechada_pedido_de_atendente_fica_na_fila(ligado, db):
    db.settings.docs[0]["open"] = False
    webhook(payload_texto("tenho alergia a amendoim"))
    assert ligado[-1]["text"]["body"] == atendimento.TEXTO_PASSOU_FECHADO
    assert conversa(db)["aguardando"] is True


def test_aviso_de_espera_uma_vez_por_espera(ligado, db):
    webhook(payload_texto("quero falar com um atendente", msg_id="wamid.1"))
    agora = datetime.now(timezone.utc)
    assert asyncio.run(atendimento.verificar_esperas(server, agora + timedelta(minutes=4))) == 0
    assert asyncio.run(atendimento.verificar_esperas(server, agora + timedelta(minutes=6))) == 1
    assert ligado[-1]["text"]["body"] == atendimento.TEXTO_ESPERA_ABERTO
    assert asyncio.run(atendimento.verificar_esperas(server, agora + timedelta(minutes=30))) == 0  # uma vez só
    # Devolveu ao bot e o cliente pediu atendente de novo: nova espera, novo aviso.
    como(ADMIN, "POST", f"/api/whatsapp/conversas/{conversa(db)['id']}/devolver")
    webhook(payload_texto("quero falar com o gerente", msg_id="wamid.2"))
    assert asyncio.run(atendimento.verificar_esperas(server, datetime.now(timezone.utc) + timedelta(minutes=6))) == 1


def test_aviso_de_espera_com_loja_fechada_usa_texto_de_fechada(ligado, db):
    webhook(payload_texto("quero falar com um atendente"))
    db.settings.docs[0]["open"] = False
    asyncio.run(atendimento.verificar_esperas(server, datetime.now(timezone.utc) + timedelta(minutes=6)))
    assert ligado[-1]["text"]["body"] == atendimento.TEXTO_ESPERA_FECHADO


def test_ninguem_assumiu_mas_alguem_assumiu_antes_dos_5_min(ligado, db):
    webhook(payload_texto("quero falar com um atendente"))
    como(CAIXA, "POST", f"/api/whatsapp/conversas/{conversa(db)['id']}/assumir")
    assert asyncio.run(atendimento.verificar_esperas(server, datetime.now(timezone.utc) + timedelta(minutes=6))) == 0


def test_atendente_assume_responde_e_devolve(ligado, db):
    webhook(payload_texto("quero reclamar do lanche", msg_id="wamid.1"))
    cid = conversa(db)["id"]
    status, c = como(CAIXA, "POST", f"/api/whatsapp/conversas/{cid}/assumir")
    assert status == 200 and c["atendente_nome"] == "Caixa Ana" and c["aguardando"] is False
    status, msg = como(CAIXA, "POST", f"/api/whatsapp/conversas/{cid}/responder", {"texto": "Oi Ana, já vou resolver."})
    assert status == 200 and msg["autor"] == "atendente" and msg["autor_nome"] == "Caixa Ana"
    assert ligado[-1]["text"]["body"] == "Oi Ana, já vou resolver."
    status, c = como(CAIXA, "POST", f"/api/whatsapp/conversas/{cid}/devolver")
    assert c["modo"] == "bot" and c["atendente_id"] is None
    webhook(payload_texto("qual o horário?", msg_id="wamid.2"))
    assert "18:00 - 23:00" in ligado[-1]["text"]["body"]  # bot voltou


def test_encerrar_volta_para_o_bot_e_registra(ligado, db):
    webhook(payload_texto("quero falar com um atendente"))
    cid = conversa(db)["id"]
    status, c = como(ADMIN, "POST", f"/api/whatsapp/conversas/{cid}/encerrar")
    assert status == 200 and c["modo"] == "bot" and c["encerrada_por"] == "Admin Bia" and c["aguardando"] is False


def test_janela_de_24h_da_meta(ligado, db):
    webhook(payload_texto("quero falar com um atendente"))
    c = conversa(db)
    c["ultima_msg_cliente_at"] = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    status, data = como(ADMIN, "POST", f"/api/whatsapp/conversas/{c['id']}/responder", {"texto": "Oi"})
    assert status == 409 and "24 h" in data["detail"]
    _, lista = como(ADMIN, "GET", "/api/whatsapp/conversas")
    assert lista[0]["janela_aberta"] is False


def test_lista_com_quem_espera_primeiro_e_zera_nao_lidas(ligado, db):
    webhook(payload_texto("qual o horário?", wa_id="5516988880000", msg_id="wamid.x"))
    webhook(payload_texto("quero falar com um atendente", msg_id="wamid.y"))
    webhook(payload_texto("me manda o cardápio", wa_id="5516977770000", msg_id="wamid.z"))
    _, lista = como(CAIXA, "GET", "/api/whatsapp/conversas")
    assert lista[0]["wa_id"] == WA and lista[0]["aguardando"] is True
    _, msgs = como(CAIXA, "GET", f"/api/whatsapp/conversas/{lista[0]['id']}/mensagens")
    assert [m["autor"] for m in msgs] == ["cliente", "bot"]
    assert conversa(db)["nao_lidas"] == 0
    _, st = como(CAIXA, "GET", "/api/whatsapp/status")
    assert st["aguardando"] == 1 and st["config"]["ligado"] is True and st["retencao_dias"] == 30
    assert "token-de-teste" not in json.dumps(st)


def test_permissoes_so_admin_e_caixa_e_simular_so_admin(db):
    for user in (GARCOM, COZINHA):
        assert como(user, "GET", "/api/whatsapp/conversas")[0] == 403
        assert como(user, "GET", "/api/whatsapp/status")[0] == 403
    assert como(CAIXA, "GET", "/api/whatsapp/conversas")[0] == 200
    assert como(CAIXA, "POST", "/api/whatsapp/simular", {"telefone": WA, "texto": "oi"})[0] == 403


# ------------------------------------------------------------------ simulação (WhatsApp desligado)
def test_simular_funciona_desligado_e_nao_envia(db, monkeypatch):
    chamadas = []

    async def nao_pode(*a, **k):
        chamadas.append(a)
        return {}
    monkeypatch.setattr(meta, "_post_graph", nao_pode)
    status, data = como(ADMIN, "POST", "/api/whatsapp/simular",
                        {"telefone": "+55 (16) 99999-0000", "nome": "Ana", "texto": "pq chama jonas"})
    assert status == 200 and chamadas == []
    assert data["conversa"]["simulada"] is True and data["conversa"]["wa_id"] == WA
    bot = [m for m in data["mensagens"] if m["autor"] == "bot"][0]
    assert bot["status"] == "simulada" and "Jonas 1–3" in bot["texto"]
    assert como(ADMIN, "POST", "/api/whatsapp/simular", {"telefone": "123", "texto": "oi"})[0] == 422
    status, data = como(ADMIN, "POST", "/api/whatsapp/simular", {"telefone": WA, "tipo": "audio"})
    assert "só consigo ler mensagens de texto" in data["mensagens"][-1]["texto"]


def test_simular_atendente_responde_sem_enviar(db):
    _, data = como(ADMIN, "POST", "/api/whatsapp/simular", {"telefone": WA, "texto": "quero falar com um atendente"})
    cid = data["conversa"]["id"]
    assert data["conversa"]["aguardando"] is True
    status, msg = como(CAIXA, "POST", f"/api/whatsapp/conversas/{cid}/responder", {"texto": "Oi!"})
    assert status == 200 and msg["status"] == "simulada"


# ------------------------------------------------------------------ status do pedido
def _pedido(db, codigo, telefone, status, horas_atras=1, numero=7, origin="web", delivery="delivery"):
    db.orders.docs.append({
        "id": f"o-{codigo}", "order_code": codigo, "order_number": numero, "source": "online", "origin": origin,
        "status": status, "delivery_type": delivery, "customer_phone": telefone,
        "address": "Rua Secreta, 123", "items": [{"product_name": "Jonas", "quantity": 1}],
        "created_at": (datetime.now(timezone.utc) - timedelta(hours=horas_atras)).isoformat()})


@pytest.mark.parametrize("telefone_do_pedido", [
    "(16) 99999-0000", "16999990000", "+55 16 99999-0000", "(16) 9999-0000", "5516999990000"])
def test_status_do_pedido_pelo_telefone_em_varios_formatos(ligado, db, telefone_do_pedido):
    _pedido(db, "EM-0042", telefone_do_pedido, "preparing", numero=12)
    webhook(payload_texto("cadê meu pedido?"))
    texto = ligado[-1]["text"]["body"]
    assert texto == "Paz do Senhor, Ana! 🙏 Seu pedido EM-0042 (Nº 12) está em preparo 🙏"  # 1ª mensagem do dia


def test_status_so_status_e_numero_nunca_endereco_nem_itens(ligado, db):
    _pedido(db, "EM-0043", WA, "ready", delivery="pickup")
    webhook(payload_texto("meu pedido já está pronto?"))
    texto = ligado[-1]["text"]["body"]
    assert "pronto e aguardando a retirada" in texto
    assert "Rua" not in texto and "Jonas" not in texto


def test_status_considera_site_e_whatsapp_das_ultimas_24h_e_o_mais_recente(db):
    _pedido(db, "EM-0001", WA, "delivered", horas_atras=30)                 # fora das 24 h
    _pedido(db, "EM-0002", "16999990000", "pending", horas_atras=3, numero=2)
    _pedido(db, "WA-0003", "+55 16 99999-0000", "ready", horas_atras=1, numero=3, origin="whatsapp")
    _pedido(db, "EM-0004", "11999990000", "preparing", horas_atras=0.5)     # outro telefone
    db.orders.docs.append({"id": "o-mesa", "source": "salon", "customer_phone": WA, "status": "pending",
                           "created_at": datetime.now(timezone.utc).isoformat()})
    texto = asyncio.run(bot_rotas.status_do_pedido(server.db, WA))
    assert texto.startswith("Seu pedido WA-0003 (Nº 3) está pronto")


def test_status_sem_pedido_e_sem_telefone(db):
    assert "Não encontrei pedido" in asyncio.run(bot_rotas.status_do_pedido(server.db, WA))
    assert "preciso que a mensagem venha do WhatsApp" in asyncio.run(bot_rotas.status_do_pedido(server.db, None))


# ------------------------------------------------------------------ LGPD: só o mínimo, com prazo
def test_cartao_e_cpf_nao_sao_guardados(ligado, db):
    webhook(payload_texto("meu cartão é 4111 1111 1111 1111 e o CPF 123.456.789-09"))
    texto = mensagens(db, "cliente")[0]["texto"]
    assert texto == "meu cartão é [cartão removido] e o CPF [CPF removido]"
    assert "nunca peça nem mande dados de cartão" in ligado[-1]["text"]["body"]
    assert "4111" not in json.dumps(db.whatsapp_mensagens.docs + db.whatsapp_conversas.docs)


@pytest.mark.parametrize("texto,saida", [
    ("12345678909", "[CPF removido]"), ("é 123 456 789 09 ok", "é [CPF removido] ok"),
    ("123456789-09", "[CPF removido]"), ("CPF: 11122233344", "CPF: [CPF removido]")])
def test_cpf_sem_pontos_tambem_sai(texto, saida):
    assert privacidade.texto_minimo(texto) == saida


def test_ia_recebe_o_texto_sem_cartao_nem_cpf(db, monkeypatch):
    recebido = []

    async def falsa(mensagem, ctx, ativa):
        recebido.append(mensagem)
        return None

    monkeypatch.setattr(bot_rotas.ia, "responder", falsa)
    asyncio.run(bot_rotas.atender(db, "xyzzy plugh 12345678909"))
    assert recebido == ["xyzzy plugh [CPF removido]"]


def test_telefone_e_codigo_do_pedido_continuam_no_texto():
    for texto in ("me liga no +55 16 99999-0000", "16999990000", "+5516999990000", "pedido EM-0042, R$ 34,90", None, ""):
        assert privacidade.texto_minimo(texto) == texto


def test_guarda_so_o_primeiro_nome_do_perfil(ligado, db):
    webhook(payload_texto("oi", nome="Ana Souza Lima"))
    assert conversa(db)["nome_perfil"] == "Ana" and "Souza" not in json.dumps(db.whatsapp_mensagens.docs)


def test_prazo_configuravel_e_valor_invalido_volta_ao_padrao(monkeypatch):
    for valor, dias in (("7", 7), ("", 30), ("abc", 30), ("0", 1)):
        monkeypatch.setenv("WHATSAPP_RETENCAO_DIAS", valor)
        assert atendimento.retencao_dias() == dias


def test_limpeza_apaga_conversas_mensagens_e_sessoes_vencidas(db):
    db.bot_sessoes.docs += [{"telefone_hash": "velha", "dia": "2026-01-01"},
                            {"telefone_hash": "hoje", "dia": datetime.now(timezone.utc).date().isoformat()}]
    velho = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()
    novo = datetime.now(timezone.utc).isoformat()
    db.whatsapp_conversas.docs += [{"id": "c-velha", "wa_id": "1", "ultima_msg_at": velho},
                                   {"id": "c-nova", "wa_id": "2", "ultima_msg_at": novo}]
    db.whatsapp_mensagens.docs += [{"id": "m1", "conversa_id": "c-velha", "at": velho},
                                   {"id": "m2", "conversa_id": "c-nova", "at": novo}]
    assert asyncio.run(atendimento.limpar_antigas(db)) == {"mensagens": 1, "conversas": 1, "sessoes": 1}
    assert [s["telefone_hash"] for s in db.bot_sessoes.docs] == ["hoje"]
    assert [c["id"] for c in db.whatsapp_conversas.docs] == ["c-nova"]
