"""Gancho do WhatsApp "pedido pronto": desligado por padrão, uma vez por pedido, só na janela de 24 h."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

import avisos_pedido
from _offline_app import call, server, token_for
from test_caixa_pedido_site import db, pedido  # noqa: F401 (db é fixture)
from whatsapp import meta

COZINHA = {"id": "u-k", "name": "Cris", "email": "k@x", "role": "kitchen", "is_active": True}


@pytest.fixture
def envios(db, monkeypatch):  # noqa: F811
    lista = []

    async def enviar(wa_id, texto):
        lista.append((wa_id, texto))
        return {"status": "enviada", "wa_message_id": "m1"}
    monkeypatch.setattr(meta, "enviar_texto", enviar)
    monkeypatch.setenv("WHATSAPP_BOT_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_AVISO_PRONTO", "true")
    db.users.docs.append(dict(COZINHA))
    db.orders.docs[0].update(order_code="EM-0007", customer_phone="16999990000", delivery_type="retirada")
    db.whatsapp_conversas.docs.append({"id": "c1", "wa_id": "551699990000",
                                       "ultima_msg_cliente_at": datetime.now(timezone.utc).isoformat()})
    return lista


def avisar(db):  # noqa: F811
    return asyncio.run(avisos_pedido.avisar_pronto(db, db.orders.docs[0]))


@pytest.mark.parametrize("chave", ["WHATSAPP_BOT_ENABLED", "WHATSAPP_AVISO_PRONTO"])
def test_desligado_sem_uma_das_chaves(db, envios, monkeypatch, chave):  # noqa: F811
    monkeypatch.delenv(chave)
    assert avisar(db) == "desligado" and envios == []


def test_envia_uma_vez_so(db, envios):  # noqa: F811
    assert avisar(db) == "enviada" and avisar(db) == "repetido"
    assert envios == [("551699990000", "Paz! Seu pedido EM-0007 está pronto. Pode vir retirar no balcão 🙏")]


def test_fora_da_janela_da_meta_nao_envia(db, envios):  # noqa: F811
    db.whatsapp_conversas.docs[0]["ultima_msg_cliente_at"] = (
        datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    assert avisar(db) == "sem_conversa" and envios == []


def test_kds_marca_pronto_e_chama_o_gancho_so_na_mudanca(db, monkeypatch):  # noqa: F811
    db.users.docs.append(dict(COZINHA))
    db.orders.docs[0]["items"][0]["status"] = "preparing"
    chamadas = []
    monkeypatch.setattr(avisos_pedido, "ligado", lambda: True)

    async def falso(_db, order):
        chamadas.append(order["id"])
    monkeypatch.setattr(avisos_pedido, "avisar_pronto", falso)
    for _ in range(2):
        st, _r = call("PUT", "/api/orders/w1/item/i1/status", token=token_for("u-k"), body={"status": "ready"})
        assert st == 200
    assert chamadas == ["w1"]


def test_falha_no_envio_nao_levanta_erro(db, envios, monkeypatch):  # noqa: F811
    async def quebra(*a):
        raise RuntimeError("fora do ar")
    monkeypatch.setattr(meta, "enviar_texto", quebra)
    assert avisar(db) == "erro"
