"""Tempo da cozinha por envio (kds_batches.py).

Teste OFFLINE (banco falso em memória).
Rodar: cd backend && python -m pytest tests/test_kds_lotes.py
"""
from datetime import datetime, timedelta, timezone

import pytest

import kds_batches
import nostfood_integration as nostfood
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

SENHA = "senha-teste-123"
ADMIN = {"id": "u-admin", "name": "Admin", "email": "admin@x", "role": "admin", "is_active": True}
GARCOM = {"id": "u-gar", "name": "Garçom", "email": "gar@x", "role": "waiter", "is_active": True}
LIMITE = timedelta(minutes=30)


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [{**ADMIN, "password": server.get_password_hash(SENHA)}, dict(GARCOM)]
    fake.products.docs += [
        {"id": "p1", "name": "Sansão", "price": 30.0, "type": "food", "category_id": "c", "is_available": True},
        {"id": "agua", "name": "Água", "price": 5.0, "type": "drink", "category_id": "c", "is_available": True,
         "counter_item": True}]
    fake.tables.docs.append({"id": "m5", "number": 5, "capacity": 4, "status": "available"})
    fake.physical_tabs.docs.append({"number": 210, "active_order_id": None})

    async def noop(*a, **k):
        return None
    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    return fake


def mandar(*produtos, **extra):
    itens = [{"product_id": p, "product_name": p, "quantity": 1, "unit_price": 1, "type": "food", **extra} for p in produtos]
    status, body = call("POST", "/api/orders", token_for(GARCOM["id"]),
                        {"table_id": "m5", "table_number": 5, "items": itens})
    assert status == 200, body
    return body


def passar(db, minutos):
    """Faz de conta que o tempo passou: recua os horários já gravados."""
    for pedido in db.orders.docs:
        for doc in [pedido, *pedido["items"]]:
            for campo in ("created_at", "sent_to_kitchen_at"):
                if doc.get(campo):
                    doc[campo] = (datetime.fromisoformat(doc[campo]) - timedelta(minutes=minutos)).isoformat()


def idade(iso):
    return datetime.now(timezone.utc) - datetime.fromisoformat(iso)


def test_mesa_com_lanche_novo_40_minutos_depois(db):
    mandar("p1")
    passar(db, 40)
    pedido = mandar("p1")
    assert len(db.orders.docs) == 1  # mesma comanda
    primeiro, segundo = pedido["items"]
    # Regra antiga (horário do pedido): o lanche novo já nascia com 40 min, vermelho.
    assert idade(pedido["created_at"]) > LIMITE
    # Regra nova: cada envio conta do seu próprio horário.
    assert idade(kds_batches.sent_at(pedido, primeiro)[0]) > LIMITE
    assert idade(kds_batches.sent_at(pedido, segundo)[0]) < timedelta(seconds=30)


def test_comanda_aberta_antes_de_pedir_nao_conta(db):
    assert call("POST", "/api/tables/m5/tabs", token_for(GARCOM["id"]), {"tab_number": 210})[0] == 200
    passar(db, 50)
    status, body = call("POST", "/api/orders", token_for(GARCOM["id"]), {
        "table_id": "m5", "table_number": 5, "tab_number": 210,
        "items": [{"product_id": "p1", "product_name": "x", "quantity": 1, "unit_price": 1, "type": "food"}]})
    assert status == 200, body
    assert idade(body["created_at"]) > timedelta(minutes=49)
    assert idade(body["items"][0]["sent_to_kitchen_at"]) < timedelta(seconds=30)


def test_mesmo_envio_mesmo_horario_e_balcao_fica_de_fora(db):
    a, b, agua = mandar("p1", "p1", "agua")["items"]
    assert a["sent_to_kitchen_at"] == b["sent_to_kitchen_at"]
    assert agua["counter_item"] and "sent_to_kitchen_at" not in agua


def test_horario_vem_do_servidor(db):
    item = mandar("p1", sent_to_kitchen_at="2020-01-01T00:00:00+00:00")["items"][0]
    assert idade(item["sent_to_kitchen_at"]) < timedelta(seconds=30)


def test_caixa_lancando_item_tambem_abre_lote(db):
    pedido = mandar("p1")
    passar(db, 40)
    status, body = call("POST", f"/api/orders/{pedido['id']}/items", token_for(ADMIN["id"]),
                        {"items": [{"product_id": "p1", "quantity": 1}]})
    assert status == 200, body
    assert [idade(i["sent_to_kitchen_at"]) > LIMITE for i in body["items"]] == [True, False]


@pytest.mark.parametrize("quantidade", [1, 2])
def test_cancelar_no_meio_nao_mexe_no_tempo_do_resto(db, quantidade):
    mandar("p1", quantity=2)
    passar(db, 40)
    pedido = mandar("p1")
    velho, novo = pedido["items"]
    status, body = call("PATCH", f"/api/orders/{pedido['id']}/item/{velho['id']}/cancel", token_for(ADMIN["id"]), {
        "quantity": quantidade, "reason": "cliente desistiu", "admin_email": ADMIN["email"], "admin_password": SENHA})
    assert status == 200, body
    itens = {i["id"]: i for i in db.orders.docs[0]["items"]}
    assert itens[novo["id"]]["sent_to_kitchen_at"] == novo["sent_to_kitchen_at"]
    # A linha que continua e a parte cancelada (quando é só uma parte) guardam a hora do envio original.
    assert {i["sent_to_kitchen_at"] for i in itens.values() if i["id"] != novo["id"]} == {velho["sent_to_kitchen_at"]}


def test_item_antigo_usa_o_melhor_horario_e_diz_que_e_estimado():
    pedido = {"created_at": "2026-12-01T22:00:00+00:00"}
    assert kds_batches.sent_at(pedido, {"created_at": "2026-12-01T22:40:00+00:00"}) == ("2026-12-01T22:40:00+00:00", True)
    assert kds_batches.sent_at(pedido, {}) == ("2026-12-01T22:00:00+00:00", True)
    assert kds_batches.sent_at(pedido, {"sent_to_kitchen_at": "x"}) == ("x", False)


def test_horario_do_app_sem_fuso_e_de_sao_paulo():
    # 19:02 em São Paulo = 22:02 UTC. O card mostra os dois; o cronômetro usa a entrada no Gestor.
    assert nostfood.iso_remote_datetime("2026-12-18 19:02:00") == "2026-12-18T22:02:00+00:00"
    assert nostfood.iso_remote_datetime("2026-12-18T19:02:00-03:00") == "2026-12-18T22:02:00+00:00"
    assert nostfood.iso_remote_datetime(None) is None


def mudar(pedido, item, status):
    codigo, body = call("PUT", f"/api/orders/{pedido['id']}/item/{item['id']}/status", token_for(ADMIN["id"]), {"status": status})
    assert codigo == 200, body


def gravado(db, item):
    return next(i for i in db.orders.docs[0]["items"] if i["id"] == item["id"])


def test_hora_de_pronto_vem_do_servidor_e_vale_a_primeira(db):
    pedido = mandar("p1", "p1", ready_at="2020-01-01T00:00:00+00:00")
    a, b = pedido["items"]
    assert "ready_at" not in a
    mudar(pedido, a, "preparing")
    assert "ready_at" not in gravado(db, a)
    mudar(pedido, a, "ready")
    pronto = gravado(db, a)["ready_at"]
    assert idade(pronto) < timedelta(seconds=30)
    assert "ready_at" not in gravado(db, b)
    gravado(db, a)["ready_at"] = "2026-12-01T22:00:00+00:00"
    mudar(pedido, a, "delivered")
    assert gravado(db, a)["ready_at"] == "2026-12-01T22:00:00+00:00"
    mudar(pedido, b, "delivered")  # entregue direto
    assert idade(gravado(db, b)["ready_at"]) < timedelta(seconds=30)


def test_voltar_de_pronto_apaga_a_hora(db):
    pedido = mandar("p1")
    item = pedido["items"][0]
    mudar(pedido, item, "ready")
    mudar(pedido, item, "preparing")
    assert "ready_at" not in gravado(db, item)


def test_lote_fica_pronto_com_o_ultimo_item():
    a, b = {"status": "ready", "ready_at": "2026-12-01T22:10:00+00:00"}, {"status": "preparing"}
    assert kds_batches.batch_ready_at([a, b]) is None
    b.update(status="ready", ready_at="2026-12-01T22:15:00+00:00")
    assert kds_batches.batch_ready_at([a, b, {"status": "cancelled"}]) == "2026-12-01T22:15:00+00:00"
    assert kds_batches.batch_ready_at([]) is None
