"""Bebida simples do pedido do site fica com o caixa, não com o bar (bebidas_caixa.py).
Teste OFFLINE. Rodar: cd backend && python -m pytest tests/test_bebidas_caixa.py
"""
import pytest

import andamento
import bebidas_caixa
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for
from test_caixa_melhorias import _Client

ADMIN = {"id": "u-admin", "name": "Admin Bia", "email": "admin@x", "role": "admin", "is_active": True}


def produto(pid, name, cat, ptype="drink", **extra):
    return {"id": pid, "name": name, "price": 10.0, "type": ptype, "category_id": cat, "is_available": True, **extra}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs.append(dict(ADMIN))
    fake.categories.docs += [{"id": "h", "name": "Hambúrgueres"}, {"id": "r", "name": "Refrigerante"},
                             {"id": "s", "name": "Sucos"}, {"id": "a", "name": "Adicionais"}]
    fake.products.docs += [
        produto("amos", "Amós", "h", "food"), produto("coca", "Coca-Cola 350ml ", "r"),
        produto("suco", "Suco de Laranja", "s"), produto("fanta", "Fanta 2l", "a")]
    fake.stock.docs.append({"id": "s-coca", "product_id": "coca", "quantity": 10, "unit": "un", "min_quantity": 0})

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    return fake


def pedir(*itens, **extra):
    status, r = call("POST", "/api/public/pedido", headers={"x-forwarded-for": "203.0.113.78"}, body={
        "customer_name": "Ana", "customer_phone": "16999990000", "delivery_type": "retirada", "payment_method": "pix",
        "items": [{"product_id": p, "name": "x", "price": 1, "quantity": q, **e} for p, q, e in itens], **extra})
    assert status == 200, r
    return r


def admin(method, path, body=None):
    return call(method, path, token=token_for("u-admin"), body=body)


def visto(criado):
    return call("GET", f"/api/public/pedido/{criado['tracking_token']}")[1]["status"]


@pytest.mark.parametrize("nome, categoria, simples", [
    *[(n, "Refrigerante", True) for n in (
        "Coca-Cola 350ml", "Fanta Uva 350ml", "Coca-cola zero 350ml", "Schweppers Citrus 350ml", "Monster Mango Loco",
        "Monster Original", "Água ", "Água com Gás ", " H2O Limoneto ", "H2O Limão", "Coca-cola 600ml", "Sprite 2L",
        "Coca-cola Zero 2l", "Água tonica antartica", "Guaraná Antártica lata 350")],
    *[(n, "Sucos", False) for n in ("Suco de LImão ", "Laranja com morango ", "Abacaxi com Hortelã")],
    ("Suco de Laranja", None, False), ("Caipirinha 500ml", "Bebidas", False), ("Gin tônica", "Drinks", False),
    ("Suco Del Valle lata", "Sucos", True), ("Heineken long neck", "Drinks", True), ("Coca-Cola", "Bebidas", True),
    ("Novidade da casa", "Bebidas", False),
])
def test_quem_pega_pelo_nome_e_categoria(nome, categoria, simples):
    assert bebidas_caixa.is_simple({"type": "drink", "name": nome}, categoria) is simples


def test_escolha_do_cadastro_manda():
    assert bebidas_caixa.is_simple({"type": "drink", "name": "Coca lata", "site_drink_by": "bar"}) is False
    assert bebidas_caixa.is_simple({"type": "drink", "name": "Suco", "site_drink_by": "caixa"}) is True
    assert bebidas_caixa.is_simple({"type": "food", "name": "Batata 2l", "site_drink_by": "caixa"}) is False


def test_lata_fora_do_bar_suco_no_bar_e_aviso_no_caixa(db):
    pedir(("amos", 1, {"combo_drink_id": "coca"}), ("coca", 2, {}), ("suco", 1, {}))
    lanche, combo, coca, suco = db.orders.docs[0]["items"]
    for lata in (combo, coca):
        assert lata["counter_item"] and lata["cashier_pick"] and "sent_to_kitchen_at" not in lata
    for preparo in (lanche, suco):
        assert not preparo["counter_item"] and preparo["status"] == "pending" and preparo["sent_to_kitchen_at"]
    aberto = admin("GET", "/api/orders/open")[1][0]
    assert aberto["pick_drinks"] == "PEGAR BEBIDAS: 3x Coca-Cola 350ml"
    assert "pick_drinks" not in db.orders.docs[0]


def test_painel_entregas_mostra_e_cancelada_sai_do_aviso(db):
    pedir(("amos", 1, {}), ("coca", 1, {}))
    order = db.orders.docs[0]
    order.update(delivery_type="delivery")
    _, quadro = admin("GET", "/api/deliveries/settlement")
    assert quadro["waiting"][0]["pick_drinks"] == "PEGAR BEBIDAS: 1x Coca-Cola 350ml"
    order["items"][1]["status"] = "cancelled"
    assert bebidas_caixa.notice(order) is None


def test_pronto_depende_so_do_que_e_preparado(db):
    criado = pedir(("amos", 1, {}), ("coca", 1, {}))
    assert visto(criado) == "pending"
    order = db.orders.docs[0]
    admin("PUT", f"/api/orders/{order['id']}/item/{order['items'][0]['id']}/status", {"status": "ready"})
    assert visto(criado) == "ready"


def test_suco_do_bar_segura_o_pronto(db):
    criado = pedir(("amos", 1, {}), ("suco", 1, {}))
    order = db.orders.docs[0]
    admin("PUT", f"/api/orders/{order['id']}/item/{order['items'][0]['id']}/status", {"status": "ready"})
    assert visto(criado) == "preparing"


def test_pedido_so_com_lata_ja_esta_pronto_e_nao_entregue(db):
    assert visto(pedir(("coca", 1, {}))) == "ready"
    assert andamento.etapa(db.orders.docs[0]) == "ready"


def test_bebida_escolhida_dentro_do_lanche_entra_no_aviso(db):
    db.products.docs[0]["option_groups"] = [{"id": "g", "name": "Refri", "required": False, "max": 1, "show_if": None,
                                             "options": [{"id": "o", "name": "Fanta 2l", "price": 0, "product_id": "fanta"}]}]
    pedir(("amos", 2, {"choices": {"g": ["o"]}}))
    order = db.orders.docs[0]
    assert order["items"][0]["status"] == "pending"
    assert bebidas_caixa.notice(order) == "PEGAR BEBIDAS: 2x Fanta 2l"


def test_estoque_da_lata_baixa_no_fechamento(db, monkeypatch):
    monkeypatch.setattr(server, "client", _Client())
    pedir(("coca", 2, {}))
    order = db.orders.docs[0]
    assert db.stock.docs[0]["quantity"] == 10
    db.cash_registers.docs.append({"id": "r1", "is_open": True, "opened_at": "2020-01-01T00:00:00+00:00",
                                     "total_sales": 0.0, "initial_amount": 0.0, "deposits": 0, "withdrawals": 0})
    status, r = admin("POST", f"/api/orders/{order['id']}/close", {
        "payments": [{"method": "pix", "amount": order["total"]}]})
    assert status == 200, r
    assert db.stock.docs[0]["quantity"] == 8


def test_mesa_nao_muda(db):
    db.tables.docs.append({"id": "t1", "number": 1, "status": "available"})
    status, r = admin("POST", "/api/orders", {"table_id": "t1", "table_number": 1, "items": [
        {"product_id": "coca", "product_name": "Coca", "quantity": 1, "unit_price": 10, "type": "drink"}]})
    assert status == 200, r
    item = db.orders.docs[0]["items"][0]
    assert item["status"] == "pending" and not item["counter_item"] and "cashier_pick" not in item


def test_cadastro_guarda_e_confere(db):
    assert admin("PUT", "/api/products/coca", {"site_drink_by": "bar"})[0] == 200
    assert db.products.docs[1]["site_drink_by"] == "bar"
    assert admin("PUT", "/api/products/coca", {"site_drink_by": "x"})[0] == 422
    pedir(("coca", 1, {}))
    assert db.orders.docs[0]["items"][0]["status"] == "pending"
