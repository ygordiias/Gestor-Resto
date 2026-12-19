"""Troco do delivery do site em dinheiro (troco_delivery.py): saída do troco, volta do motoboy,
pendente no fechamento e "esperado na gaveta"."""
from datetime import datetime, timedelta, timezone

import pytest

import troco_delivery
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

CAIXA = {"id": "u-cx", "name": "Caixa Ana", "email": "cx@x", "role": "cashier", "is_active": True}
GARCOM = {"id": "u-g", "name": "Zé", "email": "g@x", "role": "waiter", "is_active": True}
ABERTO = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()


def pedido(**extra):
    return {"id": "w1", "order_code": "W1", "order_number": 15, "source": "online", "origin": "web",
            "delivery_type": "delivery", "payment_method": "cash", "change_for": 100.0, "total": 73.0,
            "status": "ready", "is_closed": False, "customer_name": "Ana", "payment_status": "pending",
            "items": [{"id": "i1", "product_id": "p1", "quantity": 1, "status": "ready", "unit_price": 73.0}], **extra}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(CAIXA), dict(GARCOM)]
    fake.orders.docs.append(pedido())
    fake.cash_registers.docs.append({"id": "r1", "is_open": True, "opened_at": ABERTO, "initial_amount": 200.0,
                                     "deposits": 0, "withdrawals": 0, "opened_by": "Caixa Ana"})

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    monkeypatch.setattr(server, "deduct_stock", noop)
    return fake


def caixa(method, path, body=None):
    return call(method, path, token=token_for(CAIXA["id"]), body=body)


def esperado():
    st, prev = caixa("GET", "/api/cash-register/preview")
    assert st == 200, prev
    return prev


def test_saida_registra_o_troco_e_tira_do_esperado(db):
    assert esperado()["expected_cash"] == 200.0
    st, o = caixa("POST", "/api/orders/w1/delivery/dispatch")
    assert st == 200, o
    dc = o["delivery_cash"]
    assert (dc["status"], dc["change_amount"], dc["out_by_name"], dc["out_register_id"]) == ("out", 27.0, "Caixa Ana", "r1")
    mov = db.cash_movements.docs[0]
    assert (mov["type"], mov["amount"]) == ("delivery_change_out", 27.0)
    prev = esperado()
    assert prev["expected_cash"] == 173.0
    pend = prev["delivery_change_pending"]
    assert (pend["count"], pend["total"], pend["items"][0]["label"]) == (1, 27.0, "Pedido 15")


def test_volta_confirmada_entra_o_recebido_e_o_pedido_entra_no_caixa(db):
    caixa("POST", "/api/orders/w1/delivery/dispatch")
    st, o = caixa("POST", "/api/orders/w1/delivery/return")
    assert st == 200, o
    assert (o["is_closed"], o["status"], o["delivery_cash"]["status"], o["delivery_cash"]["received_amount"]) == \
        (True, "delivered", "returned", 100.0)
    pay = db.payments.docs[0]
    assert (pay["method"], pay["amount"], pay["kind"]) == ("cash", 100.0, "delivery_return")
    prev = esperado()
    # gaveta: 200 - 27 (troco) + 100 (motoboy) = 273; venda de 73 conta como presencial em dinheiro
    assert (prev["expected_cash"], prev["total_sales"], prev["delivery_change_pending"]["count"]) == (273.0, 73.0, 0)
    assert prev["online_completed"] == {}


def test_motoboy_volta_depois_que_o_caixa_fechou(db):
    caixa("POST", "/api/orders/w1/delivery/dispatch")
    assert esperado()["expected_cash"] == 173.0  # o caixa 1 fecha com o troco pendente
    db.cash_registers.docs[0]["is_open"] = False
    db.cash_registers.docs.append({"id": "r2", "is_open": True, "opened_at": datetime.now(timezone.utc).isoformat(),
                                   "initial_amount": 50.0, "deposits": 0, "withdrawals": 0, "opened_by": "Caixa Ana"})
    st, _ = caixa("POST", "/api/orders/w1/delivery/return")
    assert st == 200
    # caixa 2: 50 + 100 que o motoboy trouxe (o troco saiu do caixa 1)
    assert esperado()["expected_cash"] == 150.0


def test_sem_troco_sai_zero_e_volta_o_total(db):
    db.orders.docs[0]["change_for"] = None
    st, o = caixa("POST", "/api/orders/w1/delivery/dispatch")
    assert st == 200 and o["delivery_cash"]["change_amount"] == 0
    assert db.cash_movements.docs == []
    caixa("POST", "/api/orders/w1/delivery/return")
    assert db.payments.docs[0]["amount"] == 73.0
    assert esperado()["expected_cash"] == 273.0


@pytest.mark.parametrize("extra", [
    {"payment_method": "pix"}, {"delivery_type": "retirada"}, {"origin": "ifood"}, {"source": "salon"},
    {"external_source": "nostfood"},
])
def test_so_pedido_do_site_para_entrega_em_dinheiro(db, extra):
    db.orders.docs[0].update(extra)
    st, body = caixa("POST", "/api/orders/w1/delivery/dispatch")
    assert st == 400 and "dinheiro" in body["detail"]


def test_ordem_das_etapas_e_permissoes(db):
    st, _ = caixa("POST", "/api/orders/w1/delivery/return")
    assert st == 409
    st, _ = call("POST", "/api/orders/w1/delivery/dispatch", token=token_for(GARCOM["id"]))
    assert st == 403
    caixa("POST", "/api/orders/w1/delivery/dispatch")
    st, _ = caixa("POST", "/api/orders/w1/delivery/dispatch")
    assert st == 409
    st, body = caixa("POST", "/api/orders/w1/complete-online")
    assert st == 409 and "motoboy" in body["detail"]
    db.cash_registers.docs[0]["is_open"] = False
    st, body = caixa("POST", "/api/orders/w1/delivery/return")
    assert st == 409 and "Abra o caixa" in body["detail"]


def test_ajuste_puro():
    pedidos = [
        {"id": "a", "delivery_cash": {"status": "out", "change_amount": 10, "out_register_id": "r1"}},
        {"id": "b", "delivery_cash": {"status": "out", "change_amount": 5, "out_register_id": "r0"}},
        {"id": "c", "delivery_cash": {"status": "returned", "change_amount": 7, "out_register_id": "r0",
                                      "return_register_id": "r1"}},
        {"id": "d", "delivery_cash": {"status": "returned", "change_amount": 9, "out_register_id": "r1",
                                      "return_register_id": "r1"}},
    ]
    ajuste, pend = troco_delivery.ajuste_e_pendentes("r1", pedidos)
    assert ajuste == -1000 + 700
    assert (pend["count"], pend["total"]) == (2, 15.0)


def test_volta_baixa_o_lanche_e_as_escolhas_do_combo(db, monkeypatch):
    baixas = []

    async def baixa(pid, quantidade, order_code=""):
        baixas.append((pid, quantidade))
    monkeypatch.setattr(server, "deduct_stock", baixa)
    db.orders.docs[0]["items"][0].update(quantity=2, options=[
        {"name": "Batata", "product_id": "batata"}, {"name": "Coca", "product_id": "coca"}, {"name": "Sem cebola"}])
    caixa("POST", "/api/orders/w1/delivery/dispatch")
    assert caixa("POST", "/api/orders/w1/delivery/return")[0] == 200
    assert sorted(baixas) == [("batata", 2), ("coca", 2), ("p1", 2)]


def test_garcom_nao_recebe_os_valores_do_troco(db):
    caixa("POST", "/api/orders/w1/delivery/dispatch")
    st, o = call("GET", "/api/orders/w1", token=token_for(GARCOM["id"]))
    assert st == 200 and "delivery_cash" not in o and "change_for" not in o
    assert caixa("GET", "/api/orders/w1")[1]["delivery_cash"]["change_amount"] == 27.0


def cancelar(db):
    db.users.docs.append({"id": "u-ad", "name": "Chefe", "email": "ad@x", "role": "admin", "is_active": True,
                          "password": server.get_password_hash("senha-teste-123")})
    return caixa("PATCH", "/api/orders/w1/cancel",
                 {"reason": "cliente desistiu", "admin_email": "ad@x", "admin_password": "senha-teste-123"})


def test_cancelar_com_o_motoboy_na_rua_devolve_o_troco(db):
    caixa("POST", "/api/orders/w1/delivery/dispatch")
    assert esperado()["expected_cash"] == 173.0
    st, body = cancelar(db)
    assert st == 200, body
    prev = esperado()
    assert (prev["expected_cash"], prev["delivery_change_pending"]["count"], prev["total_sales"]) == (200.0, 0, 0)
    assert db.payments.docs == []
    assert [m["type"] for m in db.cash_movements.docs] == ["delivery_change_out", "delivery_change_back"]


def test_cancelar_depois_da_troca_de_caixa_soma_no_caixa_novo(db):
    caixa("POST", "/api/orders/w1/delivery/dispatch")
    db.cash_registers.docs[0]["is_open"] = False
    st, body = cancelar(db)
    assert st == 409 and "Abra o caixa" in body["detail"]
    assert not db.orders.docs[0]["is_closed"]
    db.users.docs.pop()
    db.cash_registers.docs.append({"id": "r2", "is_open": True, "opened_at": datetime.now(timezone.utc).isoformat(),
                                   "initial_amount": 50.0, "deposits": 0, "withdrawals": 0, "opened_by": "Caixa Ana"})
    assert cancelar(db)[0] == 200
    assert esperado()["expected_cash"] == 77.0


def test_valor_do_pedido_nao_muda_com_o_motoboy_na_rua(db):
    caixa("POST", "/api/orders/w1/delivery/dispatch")
    for metodo, rota, corpo in (
            ("PATCH", "/api/orders/w1/item/i1/courtesy", {"is_courtesy": True, "reason": "x"}),
            ("PATCH", "/api/orders/w1/comp", {"is_comp": True, "comp_reason": "x"})):
        st, body = caixa(metodo, rota, corpo)
        assert st == 409 and "motoboy" in body["detail"], (rota, st, body)
    assert db.orders.docs[0]["total"] == 73.0


def test_cortesia_nao_sai_com_cobranca(db):
    db.orders.docs[0]["is_comp"] = True
    st, body = caixa("POST", "/api/orders/w1/delivery/dispatch")
    assert st == 409 and "cortesia" in body["detail"]
