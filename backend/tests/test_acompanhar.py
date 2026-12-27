"""Acompanhamento do cliente: etapas, saída para entrega e aviso em tempo real só da sala do pedido.

Teste OFFLINE. Rodar: cd backend && python -m pytest tests/test_acompanhar.py
"""
import asyncio

import pytest
import socketio

import andamento
from _offline_app import server
from test_caixa_pedido_site import caixa, db, pedido  # noqa: F401 (db é fixture)

TOKEN = "t" * 22


@pytest.mark.parametrize("campos, itens, esperado", [
    ({}, ["pending"], "pending"),
    ({}, ["pending", "preparing"], "preparing"),
    ({}, ["pending", "ready"], "preparing"),
    ({}, ["ready", "ready"], "ready"),
    ({}, ["ready", "cancelled"], "ready"),
    # Entrega: "delivered" no item é só o KDS; o pedido ainda está na loja.
    ({}, ["delivered"], "ready"),
    ({"delivery_type": "retirada"}, ["delivered"], "delivered"),
    ({"delivery_out_at": "x"}, ["delivered"], "out_for_delivery"),
    ({"delivery_cash": {"status": "out"}}, ["ready"], "out_for_delivery"),
    ({"is_closed": True, "status": "delivered", "delivery_out_at": "x"}, ["ready"], "delivered"),
    ({"is_closed": True, "status": "cancelled", "delivery_out_at": "x"}, ["ready"], "cancelled"),
])
def test_etapa(campos, itens, esperado):
    assert andamento.etapa(pedido(items=[{"status": s} for s in itens], **campos)) == esperado


def test_item_de_balcao_nao_segura_o_andamento():
    itens = [{"status": "delivered", "counter_item": True}, {"status": "pending"}]
    assert andamento.etapa(pedido(items=itens)) == "pending"


def test_cartao_sai_e_volta_pelo_valor_do_servidor(db):  # noqa: F811
    db.orders.docs[0].update(payment_method="credit")
    st, corpo = caixa("POST", "/api/orders/w1/delivery/return")
    assert st == 409 and "saída" in corpo["detail"]
    st, o = caixa("POST", "/api/orders/w1/delivery/dispatch")
    assert st == 200 and o["delivery_out_by_name"] == "Caixa Ana" and not o.get("delivery_cash")
    assert andamento.etapa(o) == "out_for_delivery"
    assert db.cash_movements.docs == []  # não leva troco
    assert caixa("POST", "/api/orders/w1/delivery/dispatch")[0] == 409
    # O valor mandado pela tela é ignorado: vale o que falta no banco.
    st, o = caixa("POST", "/api/orders/w1/delivery/return", {"amount": 1})
    assert st == 200 and o["is_closed"] and andamento.etapa(o) == "delivered"
    assert [(p["method"], p["amount"]) for p in db.payments.docs] == [("credit", 73.0)]
    assert caixa("POST", "/api/orders/w1/delivery/return")[0] == 409
    assert len(db.payments.docs) == 1


def test_volta_com_outra_forma_e_cartao_antigo_sem_tipo(db):  # noqa: F811
    db.orders.docs[0].update(payment_method="card", delivery_out_at="x")
    st, corpo = caixa("POST", "/api/orders/w1/delivery/return")
    assert st == 422 and "crédito, débito" in corpo["detail"]
    st, _ = caixa("POST", "/api/orders/w1/delivery/return", {"method": "debit"})
    assert st == 200 and db.payments.docs[0]["method"] == "debit"


def test_aviso_vai_so_para_a_sala_do_pedido_e_sem_dados(db, monkeypatch):  # noqa: F811
    eventos = []

    async def emit(event, data=None, room=None, namespace=None, **kw):
        eventos.append((event, data, room, namespace))
    monkeypatch.setattr(server.sio, "emit", emit)
    asyncio.run(server.emit_orders("order_updated", dict(db.orders.docs[0], customer_phone="16999990000")))
    asyncio.run(server.emit_staff("order_closed", {"order_id": "w1"}))
    asyncio.run(server.emit_staff("tables_updated", []))
    # Equipe: completo só na sala completa; a restrita não leva telefone.
    equipe = {e[2]: e[1] for e in eventos if e[0] == "order_updated"}
    assert set(equipe) == {server.SOCKET_PEDIDOS_COMPLETA, server.SOCKET_PEDIDOS_RESTRITA}
    assert "customer_phone" in equipe[server.SOCKET_PEDIDOS_COMPLETA]
    assert "customer_phone" not in equipe[server.SOCKET_PEDIDOS_RESTRITA]
    publicos = [e for e in eventos if e[3] == "/acompanhar"]
    assert publicos == [("mudou", {}, "pedido:w1", "/acompanhar")] * 2


@pytest.mark.parametrize("auth", [None, {}, {"codigo": "EM-0001"}, {"codigo": 5}, {"codigo": "z" * 22}])
def test_conexao_sem_link_valido_e_recusada(db, auth):  # noqa: F811
    db.orders.docs[0]["tracking_token"] = TOKEN
    with pytest.raises(socketio.exceptions.ConnectionRefusedError):
        asyncio.run(server.tracking_connect("s1", {}, auth))


@pytest.mark.parametrize("transporte", ["http", "websocket"])
def test_conexao_com_o_link_entra_so_na_sala_do_pedido(db, monkeypatch, transporte):  # noqa: F811
    db.orders.docs[0]["tracking_token"] = TOKEN
    salas = []

    async def entrar(sid, room, namespace=None):
        salas.append((room, namespace))
    monkeypatch.setattr(server.sio, "enter_room", entrar)
    scope = {"type": transporte, "headers": [(b"x-forwarded-for", b"203.0.113.9")], "client": ("127.0.0.1", 1)}
    asyncio.run(server.tracking_connect("s1", {"asgi.scope": scope}, {"codigo": TOKEN}))
    assert len(db.public_rate_limits.docs) == 1
    assert salas == [("pedido:w1", "/acompanhar")]
