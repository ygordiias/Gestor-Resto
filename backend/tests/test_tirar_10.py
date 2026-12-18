"""Tirar os 10% (taxa_servico.py): caixa sem gerente, motivo obrigatório, devolver antes de fechar,
só presencial, e a lista "10% retirados" no fechamento do caixa."""
from datetime import datetime, timedelta, timezone

import pytest

import taxa_servico
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

CAIXA = {"id": "u-cx", "name": "Caixa Ana", "email": "cx@x", "role": "cashier", "is_active": True}
GARCOM = {"id": "u-gar", "name": "Garçom Zé", "email": "g@x", "role": "waiter", "is_active": True}
ABERTO = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()


def comanda(**extra):
    return {"id": "o1", "table_number": 7, "is_closed": False, "status": "pending", "billing_version": 0,
            "service_fee_percentage": 10, "subtotal": 100.0, "service_fee": 10.0, "total": 110.0,
            "items": [{"id": "i1", "product_id": "p1", "name": "X", "unit_price": 50.0, "quantity": 2,
                       "status": "pending"}], **extra}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(CAIXA), dict(GARCOM)]
    fake.orders.docs.append(comanda())
    fake.cash_registers.docs.append({"id": "r1", "is_open": True, "opened_at": ABERTO, "initial_amount": 100.0,
                                     "deposits": 0, "withdrawals": 0, "opened_by": "Caixa Ana"})

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    return fake


def caixa(method, path, body=None):
    return call(method, path, token=token_for(CAIXA["id"]), body=body)


def test_caixa_tira_sem_gerente_e_grava_quem_quando_comanda_valor_e_motivo(db):
    st, body = caixa("POST", "/api/orders/o1/service-fee/remove", {"reason_code": "demora"})
    assert st == 200, body
    assert (body["service_fee"], body["service_fee_percentage"], body["total"]) == (0, 0, 100.0)
    rem = body["service_fee_removal"]
    assert (rem["amount"], rem["removed_by_name"], rem["reason_label"]) == (10.0, "Caixa Ana", "Demora no atendimento")
    log = db.service_fee_removals.docs[0]
    assert (log["order_label"], log["amount"], log["register_id"]) == ("Mesa 7", 10.0, "r1")
    assert log["removed_at"]


@pytest.mark.parametrize("corpo, msg", [
    ({}, "Escolha o motivo"), ({"reason_code": "xyz"}, "Escolha o motivo"),
    ({"reason_code": "outro"}, "Escreva o motivo"), ({"reason_code": "outro", "reason_text": "   "}, "Escreva o motivo"),
])
def test_motivo_obrigatorio(db, corpo, msg):
    st, body = caixa("POST", "/api/orders/o1/service-fee/remove", corpo)
    assert st == 422 and msg in body["detail"]
    assert db.orders.docs[0]["service_fee_percentage"] == 10


def test_outro_com_texto_e_garcom_nao_pode(db):
    st, _ = call("POST", "/api/orders/o1/service-fee/remove", token=token_for(GARCOM["id"]), body={"reason_code": "demora"})
    assert st == 403
    st, body = caixa("POST", "/api/orders/o1/service-fee/remove", {"reason_code": "outro", "reason_text": " aniversário  da casa "})
    assert st == 200 and body["service_fee_removal"]["reason_text"] == "aniversário da casa"


def test_devolver_antes_de_fechar(db):
    caixa("POST", "/api/orders/o1/service-fee/remove", {"reason_code": "reclamacao"})
    st, body = caixa("POST", "/api/orders/o1/service-fee/restore")
    assert st == 200 and (body["service_fee"], body["total"], body["service_fee_removal"]) == (10.0, 110.0, None)
    assert db.service_fee_removals.docs[0]["restored_by_name"] == "Caixa Ana"
    st, _ = caixa("POST", "/api/orders/o1/service-fee/restore")
    assert st == 409
    db.orders.docs[0]["is_closed"] = True
    st, _ = caixa("POST", "/api/orders/o1/service-fee/remove", {"reason_code": "demora"})
    assert st in (400, 409)


@pytest.mark.parametrize("extra", [
    {"source": "online"}, {"delivery_type": "delivery"}, {"external_source": "nostfood"},
])
def test_so_presencial(db, extra):
    db.orders.docs[0].update(extra)
    st, body = caixa("POST", "/api/orders/o1/service-fee/remove", {"reason_code": "demora"})
    assert st == 400 and "presencial" in body["detail"]


def test_ja_retirado_e_pagamento_parcial(db):
    caixa("POST", "/api/orders/o1/service-fee/remove", {"reason_code": "demora"})
    st, _ = caixa("POST", "/api/orders/o1/service-fee/remove", {"reason_code": "demora"})
    assert st == 409
    db.orders.docs[0].update(service_fee_removal=None, service_fee_percentage=10,
                             partial_payments=[{"id": "pp", "amount": 20, "status": "paid"}])
    st, body = caixa("POST", "/api/orders/o1/service-fee/remove", {"reason_code": "demora"})
    assert st == 409 and "parcial" in body["detail"]


def test_fechamento_lista_10_retirados_com_total_quem_comanda_e_motivo(db):
    db.orders.docs.append(comanda(id="o2", table_number=9))
    db.orders.docs.append(comanda(id="o3", table_number=12))
    caixa("POST", "/api/orders/o1/service-fee/remove", {"reason_code": "demora"})
    caixa("POST", "/api/orders/o2/service-fee/remove", {"reason_code": "outro", "reason_text": "cliente VIP"})
    caixa("POST", "/api/orders/o3/service-fee/remove", {"reason_code": "reclamacao"})
    caixa("POST", "/api/orders/o3/service-fee/restore")  # devolvido: não entra
    st, rep = caixa("GET", "/api/cash-register/preview")
    assert st == 200, rep
    lista = rep["service_fee_removed"]
    assert (lista["count"], lista["total"]) == (2, 20.0)
    assert [(i["order_label"], i["by"], i["reason"]) for i in lista["items"]] == [
        ("Mesa 7", "Caixa Ana", "Demora no atendimento"), ("Mesa 9", "Caixa Ana", "cliente VIP")]


def test_resumo_ignora_pedido_cancelado():
    rec = {"order_id": "a", "amount": 5, "reason_label": "Reclamação do cliente", "removed_at": "1"}
    r = taxa_servico.resumo_do_caixa([rec], {"a": {"status": "cancelled"}})
    assert r == {"count": 0, "total": 0, "items": []}
