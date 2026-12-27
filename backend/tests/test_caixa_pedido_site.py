"""Pedido do próprio site fecha no caixa (Pix, cartão, dinheiro), uma única vez, e não vira repasse.
iFood/99/NostFood e os pedidos do site já fechados antes desta mudança não mudam.

Teste OFFLINE (banco falso). A volta atrás da transação está em test_close_order.py.
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import APIRouter

import nostfood_integration as nf
import operational_modules
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

CAIXA = {"id": "u-cx", "name": "Caixa Ana", "email": "cx@x", "role": "cashier", "is_active": True}
ADMIN = {"id": "u-ad", "name": "Bia", "email": "ad@x", "role": "admin", "is_active": True}
AGORA = datetime.now(timezone.utc)


def pedido(oid="w1", **extra):
    return {"id": oid, "order_number": 15, "source": "online", "origin": "web", "delivery_type": "delivery",
            "payment_method": "pix", "subtotal": 67.0, "delivery_fee": 6.0, "service_fee": 0,
            "service_fee_percentage": 0, "total": 73.0, "status": "ready", "is_closed": False,
            "payment_status": "pending", "change_for": None, "table_id": None,
            "items": [{"id": "i1", "product_id": "p1", "product_name": "X", "quantity": 1, "status": "ready",
                       "unit_price": 67.0}], **extra}


class _Sessao:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def start_transaction(self):
        return self


class _Cliente:
    async def start_session(self):
        return _Sessao()


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(CAIXA), dict(ADMIN)]
    fake.orders.docs.append(pedido())
    fake.cash_registers.docs.append({
        "id": "r1", "is_open": True, "opened_at": (AGORA - timedelta(hours=1)).isoformat(), "initial_amount": 200.0,
        "deposits": 0, "withdrawals": 0, "total_sales": 0.0, "opened_by": "Caixa Ana"})
    fake.baixas = []

    async def noop(*a, **k):
        return None

    async def baixa(pid, qtd, order_code=""):
        fake.baixas.append((pid, qtd))

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server, "client", _Cliente())
    monkeypatch.setattr(server.sio, "emit", noop)
    monkeypatch.setattr(server, "deduct_stock", baixa)
    return fake


def caixa(method, path, body=None):
    return call(method, path, token=token_for(CAIXA["id"]), body=body)


def fechar(oid="w1", *pagamentos):
    return caixa("POST", f"/api/orders/{oid}/close",
                 {"payments": [{"method": m, "amount": v} for m, v in pagamentos]})


def previa():
    st, prev = caixa("GET", "/api/cash-register/preview")
    assert st == 200, prev
    return prev


@pytest.mark.parametrize("extra, pagos, formas, gaveta, troco", [
    ({}, [("pix", 73.0)], {"pix": 73.0}, 200.0, 0),
    ({"payment_method": "card"}, [("credit", 73.0)], {"credit": 73.0}, 200.0, 0),
    ({"payment_method": "card"}, [("card", 73.0)], {"card": 73.0}, 200.0, 0),
    ({"payment_method": "cash", "delivery_type": "retirada"}, [("cash", 100.0)], {"cash": 73.0}, 273.0, 27.0),
    ({}, [("pix", 50.0), ("cash", 23.0)], {"pix": 50.0, "cash": 23.0}, 223.0, 0),
])
def test_entra_no_caixa_uma_vez_com_a_forma_certa(db, extra, pagos, formas, gaveta, troco):
    db.orders.docs[0].update(extra)
    assert previa()["online_open"] == {"web": {"orders": 1, "gross": 73.0}}
    st, body = fechar("w1", *pagos)
    assert st == 200, body
    st, _ = fechar("w1", *pagos)  # duplo clique
    assert st == 409
    prev = previa()
    assert {k: v for k, v in prev["payment_methods"].items() if v} == formas
    assert (prev["total_sales"], prev["closed_orders"], prev["expected_cash"], prev["total_change"]) == \
        (73.0, 1, gaveta, troco)
    assert (prev["online_completed"], prev["online_open"], prev["warnings"]) == ({}, {}, [])
    assert prev["site_sales"] == {"orders": 1, "gross": 73.0}
    o = db.orders.docs[0]
    assert (o["is_closed"], o["payment_status"], o["settlement_status"], o["service_fee"], o["total"]) == \
        (True, "paid", "paid_at_register", 0, 73.0)
    assert "settlement_gross" not in o
    assert db.cash_registers.docs[0]["total_sales"] == 73.0
    assert all(p["register_id"] == "r1" for p in db.payments.docs) and len(db.payments.docs) == len(pagos)
    assert db.baixas == [("p1", 1)]


def test_fechamento_do_caixa_bate_com_a_previa(db):
    fechar("w1", ("cash", 100.0))
    prev = previa()
    st, body = caixa("POST", "/api/cash-register/close", {
        "preview_token": prev["preview_token"], "printed_confirmed": True, "counted_cash": 273.0})
    assert st == 200, body
    rel = body["report"]
    assert (rel["total_sales"], rel["gross_total_all_channels"], rel["online_gross_total"], rel["expected_cash"]) == \
        (73.0, 73.0, 0, 273.0)
    assert rel["site_sales"] == {"orders": 1, "gross": 73.0}


def test_pagamento_insuficiente_e_caixa_fechado(db):
    assert fechar("w1", ("pix", 70.0))[0] == 422
    db.cash_registers.docs[0]["is_open"] = False
    st, body = fechar("w1", ("pix", 73.0))
    assert st == 409 and "Abra o caixa" in body["detail"]
    assert not db.orders.docs[0]["is_closed"] and db.payments.docs == []


def test_finalizar_online_recusa_pedido_do_site(db):
    st, body = caixa("POST", "/api/orders/w1/complete-online")
    assert st == 409 and "pago à loja" in body["detail"]
    assert not db.orders.docs[0]["is_closed"] and db.baixas == []


def test_pedido_do_site_cancelado_nao_fecha(db):
    db.orders.docs[0]["status"] = "cancelled"
    assert fechar("w1", ("pix", 73.0))[0] == 409


def test_cortesia_do_site_fecha_sem_pagamento_e_sem_venda(db):
    db.orders.docs[0]["is_comp"] = True
    assert fechar("w1")[0] == 200
    prev = previa()
    assert (prev["total_sales"], prev["closed_orders"], prev["online_completed"]) == (0, 0, {})
    assert db.orders.docs[0]["payment_status"] == "pending"


# ---------------------------------------------------------------- dinheiro na entrega
def dinheiro(db):
    db.orders.docs[0].update(payment_method="cash", change_for=100.0)


def test_com_o_motoboy_na_rua_so_a_volta_fecha(db):
    dinheiro(db)
    assert caixa("POST", "/api/orders/w1/delivery/dispatch")[0] == 200
    st, body = fechar("w1", ("cash", 73.0))
    assert st == 409 and "motoboy" in body["detail"]
    assert caixa("POST", "/api/orders/w1/delivery/return")[0] == 200
    assert fechar("w1", ("cash", 73.0))[0] == 409
    prev = previa()
    assert (prev["expected_cash"], prev["total_sales"], prev["closed_orders"]) == (273.0, 73.0, 1)
    assert prev["site_sales"] == {"orders": 1, "gross": 73.0}
    assert len(db.payments.docs) == 1


def test_fechado_no_caixa_nao_deixa_registrar_saida_nem_volta(db):
    dinheiro(db)
    assert fechar("w1", ("pix", 73.0))[0] == 200  # desistiu do dinheiro e pagou no Pix
    assert caixa("POST", "/api/orders/w1/delivery/dispatch")[0] == 409
    assert caixa("POST", "/api/orders/w1/delivery/return")[0] == 409
    prev = previa()
    assert (prev["expected_cash"], prev["total_sales"], len(db.payments.docs)) == (200.0, 73.0, 1)


# ---------------------------------------------------------------- o que não muda
def test_pedido_do_site_antigo_continua_como_repasse(db):
    db.orders.docs[0] = pedido(is_closed=True, status="delivered", closed_at=AGORA.isoformat(),
                               settlement_status="pending_platform", settlement_gross=73.0)
    prev = previa()
    assert prev["online_completed"] == {"web": {"orders": 1, "gross": 73.0}}
    assert (prev["total_sales"], prev["site_sales"]["orders"], prev["warnings"]) == (0, 0, [])


@pytest.mark.parametrize("extra", [
    {"origin": "ifood", "platform": "ifood"}, {"origin": "99food", "platform": "99food"},
    {"origin": "other", "platform": "other"},
    {"origin": "nostfood", "platform": "nostfood", "external_source": "nostfood", "payment_status": "paid_online"},
    {"origin": "web", "external_source": "nostfood", "payment_status": "paid_online"},
    {"is_test": True},
])
def test_plataformas_e_teste_continuam_no_finalizar_online(db, monkeypatch, extra):
    async def noop(*a, **k):
        return None
    monkeypatch.setattr(server.nostfood, "safe_deduct", noop)
    db.orders.docs[0].update(extra)
    assert fechar("w1", ("pix", 73.0))[0] == 409
    st, body = caixa("POST", "/api/orders/w1/complete-online")
    assert st == 200 and body["settlement_status"] == "pending_platform"
    prev = previa()
    assert (prev["total_sales"], prev["site_sales"]["orders"], db.payments.docs) == (0, 0, [])
    assert nf.settles_on_platform(db.orders.docs[0])


def test_nostfood_a_cobrar_nao_ganha_a_marca_do_site(db, monkeypatch):
    async def noop(*a, **k):
        return None
    monkeypatch.setattr(server.nostfood, "safe_deduct", noop)
    db.orders.docs[0].update(origin="nostfood", external_source="nostfood", payment_status="to_collect")
    assert fechar("w1", ("pix", 73.0))[0] == 200
    o = db.orders.docs[0]
    assert o["payment_status"] == "to_collect" and "settlement_status" not in o
    assert previa()["site_sales"]["orders"] == 0 and previa()["total_sales"] == 73.0


# ---------------------------------------------------------------- relatórios
def relatorio(db, **filtros):
    with pytest.MonkeyPatch.context() as m:  # as fotos das tarefas não entram neste teste
        m.setattr(operational_modules, "AsyncIOMotorGridFSBucket", lambda *a, **k: None)
        return _relatorio(db, **filtros)


def _relatorio(db, **filtros):
    router = APIRouter()
    operational_modules.register_operational_routes(router, db, lambda papeis: (lambda: dict(ADMIN)), server.UserRole)
    rota = next(r.endpoint for r in router.routes if r.path == "/reports/advanced")
    dia = AGORA.astimezone(operational_modules.TZ).date().isoformat()
    ate = datetime.now(operational_modules.TZ).date().isoformat()
    return asyncio.run(rota(dia, ate, current_user=dict(ADMIN), **filtros))


def test_relatorio_mostra_canal_online_com_a_forma_de_pagamento(db):
    fechar("w1", ("pix", 73.0))
    db.orders.docs.append(pedido("velho", is_closed=True, status="delivered", closed_at=db.orders.docs[0]["closed_at"],
                                 settlement_status="pending_platform", total=40.0))
    todos = relatorio(db)
    assert (todos["summary"]["online_total"], todos["summary"]["local_total"], todos["summary"]["service_fee"]) == \
        (113.0, 0, 0)
    assert todos["payment_methods"] == [{"method": "pix", "amount": 73.0}]
    assert relatorio(db, payment="pix")["summary"]["gross_total"] == 73.0
    assert relatorio(db, payment="platform")["summary"]["gross_total"] == 40.0
    assert relatorio(db, channel="online")["summary"]["orders"] == 2


def test_financeiro_nao_cria_recebivel_e_mantem_o_canal_site(db):
    db.users.docs.append({**ADMIN, "id": "u-super", "email": "sa@x", "role": "superadmin"})  # Financeiro: só superadmin
    fechar("w1", ("pix", 73.0))
    st, body = call("POST", "/api/finance/receivables/sync", token=token_for("u-super"), body={})
    assert st == 200 and body["criados"] == 0 and db.receivables.docs == []
    assert server.nostfood.is_own_site(db.orders.docs[0])
    import finance_calc
    assert finance_calc.channel(db.orders.docs[0]) == "site_whatsapp"
