"""Fase 3: melhorias do caixa.

3.1 caixa lança itens, produto de balcão (fora dos KDS e sem 10%), venda avulsa.
3.2 dividir a conta em N pessoas (centavo que sobra na 1ª parte), formas misturadas.
3.4 juntar comandas (com pagamentos parciais), juntar e transferir mesas.

Teste OFFLINE (banco falso em memória, sem servidor e sem rede).
Rodar: cd backend && python -m pytest tests/test_caixa_melhorias.py
"""
import pytest

import order_billing as billing
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

CAIXA = {"id": "u-caixa", "name": "Caixa Ana", "email": "caixa@x", "role": "cashier", "is_active": True}
ADMIN = {"id": "u-admin", "name": "Admin Bia", "email": "admin@x", "role": "admin", "is_active": True}
GARCOM = {"id": "u-garcom", "name": "Garçom Leo", "email": "g@x", "role": "waiter", "is_active": True}
COZINHA = {"id": "u-cozinha", "name": "Cozinha", "email": "k@x", "role": "kitchen", "is_active": True}

PRODUCTS = [
    {"id": "p-burger", "name": "X-Burger", "price": 30.0, "type": "food", "category_id": "c-l"},
    {"id": "p-chopp", "name": "Chopp", "price": 12.0, "type": "drink", "category_id": "c-b"},
    {"id": "p-agua", "name": "Água", "price": 5.0, "type": "drink", "category_id": "c-b", "counter_item": True},
    {"id": "p-trufa", "name": "Trufa", "price": 7.5, "type": "food", "category_id": "c-d", "counter_item": True},
    {"id": "p-off", "name": "Fora do cardápio", "price": 9.0, "type": "food", "is_available": False},
]


def item(iid, product_id, name, qty, price, kind="food", **extra):
    return {"id": iid, "product_id": product_id, "product_name": name, "quantity": qty,
            "unit_price": price, "type": kind, "status": "pending", "is_courtesy": False, **extra}


def salon_order(oid="o-1", table="t-1", table_number=5, tab=None, items=None, fee=10, number=1):
    order = {"id": oid, "table_id": table, "table_number": table_number, "tab_number": tab,
             "status": "pending", "service_fee_percentage": fee, "is_closed": False, "is_comp": False,
             "created_at": "2026-12-06T20:00:00+00:00", "billing_version": 0,
             "order_number": number, "business_date": "2026-12-06",
             "items": items if items is not None else [item(f"{oid}-b", "p-burger", "X-Burger", 2, 30.0)]}
    order.update(billing.totals(order))
    return order


class _Session:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def start_transaction(self):
        return self


class _Client:
    async def start_session(self):
        return _Session()


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(CAIXA), dict(ADMIN), dict(GARCOM), dict(COZINHA)]
    fake.products.docs += [dict(p) for p in PRODUCTS]
    fake.cash_registers.docs.append({"id": "reg-1", "is_open": True, "total_sales": 0.0, "initial_amount": 100.0,
                                     "deposits": 0, "withdrawals": 0, "opened_at": "2026-12-06T00:00:00+00:00"})
    fake.tables.docs += [{"id": f"t-{n}", "number": n, "capacity": 4, "status": "available", "current_order_id": None}
                         for n in range(1, 7)]
    emitted = []

    async def fake_deduct(product_id, quantity, order_code=""):
        return None

    async def noop(*a, **k):
        return None

    async def no_tables():
        return []

    async def record_emit(event, data=None, **k):
        emitted.append(event)

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server, "client", _Client())
    monkeypatch.setattr(server, "deduct_stock", fake_deduct)
    monkeypatch.setattr(server, "get_tables", no_tables)
    monkeypatch.setattr(server.sio, "emit", record_emit)
    fake.emitted = emitted
    return fake


def as_user(user, method, path, body=None):
    return call(method, path, token=token_for(user["id"]), body=body)


def caixa(method, path, body=None):
    return as_user(CAIXA, method, path, body)


def order(db, oid):
    return next(o for o in db.orders.docs if o["id"] == oid)


# =====================================================================
# 3.1 Itens de balcão, caixa lança itens, venda avulsa
# =====================================================================

def test_balcao_nao_paga_10_por_cento():
    o = salon_order(items=[item("a", "p-burger", "X-Burger", 1, 30.0),
                           item("b", "p-agua", "Água", 2, 5.0, "drink", counter_item=True)])
    t = billing.totals(o)
    assert (t["subtotal"], t["service_fee"], t["total"]) == (40.0, 3.0, 43.0)


def test_parcial_por_itens_balcao_sem_10():
    o = salon_order(items=[item("a", "p-burger", "X-Burger", 1, 30.0),
                           item("b", "p-agua", "Água", 2, 5.0, "drink", counter_item=True)])
    assert billing.items_share_cents(o, [{"item_id": "b", "quantity": 2}])[0] == 1000
    assert billing.items_share_cents(o, [{"item_id": "a", "quantity": 1}])[0] == 3300


def test_caixa_lanca_itens_na_comanda(db):
    db.orders.docs.append(salon_order("o-1", tab=210))
    status, data = caixa("POST", "/api/orders/o-1/items", {"items": [
        {"product_id": "p-chopp", "quantity": 2, "notes": "bem gelado"},
        {"product_id": "p-agua", "quantity": 1}]})
    assert status == 200, data
    chopp, agua = data["items"][-2:]
    assert (chopp["status"], chopp["counter_item"], chopp["unit_price"]) == ("pending", False, 12.0)
    assert chopp["notes"] == "bem gelado" and chopp["added_by"]["name"] == "Caixa Ana"
    assert (agua["status"], agua["counter_item"]) == ("delivered", True)
    # 60 + 24 de chopp com 10%; água 5 sem 10%
    assert (data["subtotal"], data["service_fee"], data["total"]) == (89.0, 8.4, 97.4)
    assert order(db, "o-1")["billing_version"] == 1
    assert "bar_update" in db.emitted


def test_so_itens_de_balcao_nao_avisam_os_kds(db):
    db.orders.docs.append(salon_order("o-1"))
    assert caixa("POST", "/api/orders/o-1/items", {"items": [{"product_id": "p-trufa", "quantity": 1}]})[0] == 200
    assert "kitchen_update" not in db.emitted and "bar_update" not in db.emitted


def test_preco_vem_do_cadastro_e_produto_indisponivel(db):
    db.orders.docs.append(salon_order("o-1"))
    status, data = caixa("POST", "/api/orders/o-1/items",
                         {"items": [{"product_id": "p-chopp", "quantity": 1, "unit_price": 0.01}]})
    assert status == 200 and data["items"][-1]["unit_price"] == 12.0
    assert caixa("POST", "/api/orders/o-1/items", {"items": [{"product_id": "p-off", "quantity": 1}]})[0] == 422


def test_garcom_e_cozinha_nao_usam_a_rota_do_caixa(db):
    db.orders.docs.append(salon_order("o-1"))
    body = {"items": [{"product_id": "p-chopp", "quantity": 1}]}
    assert as_user(GARCOM, "POST", "/api/orders/o-1/items", body)[0] == 403
    assert as_user(COZINHA, "POST", "/api/orders/counter", body)[0] == 403


def test_marca_de_balcao_vem_do_cadastro_tambem_no_garcom(db):
    body = {"table_id": "t-2", "table_number": 2, "items": [
        {"product_id": "p-agua", "product_name": "Água", "quantity": 1, "unit_price": 5.0, "type": "drink"},
        {"product_id": "p-burger", "product_name": "X-Burger", "quantity": 1, "unit_price": 30.0,
         "type": "food", "counter_item": True}]}  # a tela não decide o que é balcão
    status, data = as_user(GARCOM, "POST", "/api/orders", body)
    assert status == 200, data
    agua, burger = data["items"]
    assert agua["counter_item"] is True and agua["status"] == "delivered"
    assert burger["counter_item"] is False and burger["status"] == "pending"
    assert data["service_fee"] == 3.0


def test_venda_avulsa_de_balcao(db):
    status, data = caixa("POST", "/api/orders/counter", {"items": [
        {"product_id": "p-agua", "quantity": 1}, {"product_id": "p-trufa", "quantity": 2}]})
    assert status == 200, data
    assert data["order_type"] == "counter" and data["table_id"] is None and data["tab_number"] is None
    assert (data["subtotal"], data["service_fee"], data["total"]) == (20.0, 0.0, 20.0)
    assert data["order_number"] >= 1 and data["business_date"]
    # Fecha na hora pelo fluxo normal.
    status, closed = caixa("POST", f"/api/orders/{data['id']}/close", {"payments": [{"method": "cash", "amount": 50.0}]})
    assert status == 200, closed
    assert order(db, data["id"])["is_closed"] is True


def test_venda_avulsa_com_item_comum_vai_para_a_cozinha_e_sem_10(db):
    status, data = caixa("POST", "/api/orders/counter", {"items": [{"product_id": "p-burger", "quantity": 1}]})
    assert status == 200
    assert data["items"][0]["status"] == "pending" and data["service_fee"] == 0
    assert "kitchen_update" in db.emitted


def test_venda_avulsa_exige_caixa_aberto(db):
    db.cash_registers.docs[0]["is_open"] = False
    status, data = caixa("POST", "/api/orders/counter", {"items": [{"product_id": "p-agua", "quantity": 1}]})
    assert status == 409 and "Abra o caixa" in data["detail"]
    assert not db.orders.docs


# =====================================================================
# 3.2 Dividir a conta em N pessoas
# =====================================================================

@pytest.mark.parametrize("total, n, parts", [
    (10001, 3, [3335, 3333, 3333]),   # centavo que sobra vai para a 1ª parte
    (1000, 3, [334, 333, 333]),
    (1000, 4, [250, 250, 250, 250]),
    (2, 2, [1, 1]),
])
def test_split_parts(total, n, parts):
    assert billing.split_parts(total, n) == parts and sum(parts) == total


@pytest.mark.parametrize("total, n", [(1, 2), (1000, 1), (1000, 51)])
def test_split_parts_invalido(total, n):
    with pytest.raises(billing.BillingError):
        billing.split_parts(total, n)


def conta_de(db, total_items):
    """Comanda cujo total (com 10%) fica exato: itens somando `total_items`."""
    db.orders.docs.append(salon_order("o-1", tab=210, items=[item("a", "p-burger", "X-Burger", 1, total_items)]))


def test_dividir_em_3_e_pagar_cada_parte_com_formas_misturadas(db):
    conta_de(db, 90.92)  # 90,92 + 9,09 = 100,01
    status, data = caixa("POST", "/api/orders/o-1/split", {"people": 3})
    assert status == 200, data
    assert [p["amount"] for p in data["split_plan"]["parts"]] == [33.35, 33.33, 33.33]
    # Parte 1: metade Pix, metade dinheiro com troco.
    status, res = caixa("POST", "/api/orders/o-1/partial-payments", {
        "split_part": 1, "payments": [{"method": "pix", "amount": 13.35}, {"method": "cash", "amount": 50.0}]})
    assert status == 200, res
    assert res["change"] == 30.0 and res["remaining"] == 66.66
    assert {p["method"] for p in db.payments.docs} == {"pix", "cash"}
    # Parte 3 antes da 2: vale qualquer ordem.
    assert caixa("POST", "/api/orders/o-1/partial-payments", {
        "split_part": 3, "payments": [{"method": "credit", "amount": 33.33}]})[0] == 200
    o = order(db, "o-1")
    assert [p["status"] for p in o["split_plan"]["parts"]] == ["paid", "open", "paid"]
    assert o["partial_payments"][0]["split_part"] == 1
    # A última parte fecha a conta pelo fechamento normal.
    status, _ = caixa("POST", "/api/orders/o-1/close", {"payments": [{"method": "debit", "amount": 33.33}]})
    assert status == 200
    assert order(db, "o-1")["is_closed"] is True


def test_parte_ja_paga_e_valor_da_parte_fixo(db):
    conta_de(db, 90.92)
    caixa("POST", "/api/orders/o-1/split", {"people": 3})
    body = {"split_part": 2, "payments": [{"method": "pix", "amount": 33.33}]}
    assert caixa("POST", "/api/orders/o-1/partial-payments", body)[0] == 200
    status, data = caixa("POST", "/api/orders/o-1/partial-payments", body)
    assert status == 409 and "já foi paga" in data["detail"]
    # Pagamento menor que a parte é recusado (não cobre a parte).
    status, _ = caixa("POST", "/api/orders/o-1/partial-payments",
                      {"split_part": 1, "payments": [{"method": "pix", "amount": 10.0}]})
    assert status == 422
    assert order(db, "o-1")["split_plan"]["parts"][0]["status"] == "open"


def test_conta_mudou_depois_da_divisao(db):
    conta_de(db, 90.92)
    caixa("POST", "/api/orders/o-1/split", {"people": 2})
    caixa("POST", "/api/orders/o-1/items", {"items": [{"product_id": "p-chopp", "quantity": 1}]})
    status, data = caixa("POST", "/api/orders/o-1/partial-payments",
                         {"split_part": 1, "payments": [{"method": "pix", "amount": 50.01}]})
    assert status == 409 and "divida de novo" in data["detail"]
    # Dividir de novo usa o que falta agora (100,01 + 13,20).
    _, data = caixa("POST", "/api/orders/o-1/split", {"people": 2})
    assert [p["amount"] for p in data["split_plan"]["parts"]] == [56.61, 56.60]


def test_estorno_devolve_a_parte(db, monkeypatch):
    conta_de(db, 90.92)
    caixa("POST", "/api/orders/o-1/split", {"people": 2})
    _, res = caixa("POST", "/api/orders/o-1/partial-payments",
                   {"split_part": 1, "payments": [{"method": "pix", "amount": 50.01}]})
    pid = res["partial_payment"]["id"]
    status, _ = as_user(ADMIN, "POST", f"/api/orders/o-1/partial-payments/{pid}/reverse", {"reason": "pix errado"})
    assert status == 200
    o = order(db, "o-1")
    assert o["split_plan"]["parts"][0]["status"] == "open" and o["paid_amount"] == 0
    assert caixa("POST", "/api/orders/o-1/partial-payments",
                 {"split_part": 1, "payments": [{"method": "cash", "amount": 50.01}]})[0] == 200


def test_dividir_o_que_falta_depois_de_parcial(db):
    conta_de(db, 90.92)
    caixa("POST", "/api/orders/o-1/partial-payments", {"amount": 40.01, "payments": [{"method": "pix", "amount": 40.01}]})
    _, data = caixa("POST", "/api/orders/o-1/split", {"people": 4})
    assert [p["amount"] for p in data["split_plan"]["parts"]] == [15.0, 15.0, 15.0, 15.0]


def test_dividir_permissoes_e_limites(db):
    conta_de(db, 90.92)
    assert as_user(GARCOM, "POST", "/api/orders/o-1/split", {"people": 2})[0] == 403
    assert caixa("POST", "/api/orders/o-1/split", {"people": 1})[0] == 422
    assert caixa("DELETE", "/api/orders/o-1/split")[0] == 200
