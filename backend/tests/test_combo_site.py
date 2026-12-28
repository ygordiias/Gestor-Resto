"""Transformar em combo no site (combo.py): cardápio, pedido, desconto, bar, estoque e configuração.
Teste OFFLINE. Rodar: cd backend && python -m pytest tests/test_combo_site.py
"""
import pytest

import combo
import order_billing as billing
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

ADMIN = {"id": "u-admin", "name": "Admin Bia", "email": "admin@x", "role": "admin", "is_active": True}
GARCOM = {"id": "u-g", "name": "Garçom Leo", "email": "g@x", "role": "waiter", "is_active": True}


def produto(pid, name, price, cat, ptype="food", **extra):
    return {"id": pid, "name": name, "price": price, "type": ptype, "category_id": cat, "is_available": True, **extra}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(GARCOM)]
    fake.categories.docs += [{"id": "c-h", "name": "Hambúrgueres"}, {"id": "c-p", "name": "Porções"},
                             {"id": "c-s", "name": "Sucos"}, {"id": "c-r", "name": "Refrigerante"}]
    fake.products.docs += [
        produto("amos", "Amós ", 27.9, "c-h"), produto("combo-amos", "Combo Amós", 49.5, "c-h"),
        produto("batata", "Batata Frita", 19.9, "c-p"),
        produto("suco", "Suco de Laranja", 9.9, "c-s", "drink"),
        produto("suco2", "Suco de laranja ", 9.9, "apagada", "drink"),
        produto("coca", "Coca-Cola lata ", 7.5, "c-r", "drink"),
        produto("off", "Fanta", 7.5, "c-r", "drink", is_available=False),
        produto("oculta", "Sprite", 7.5, "c-r", "drink", site_visible=False),
    ]
    fake.stock.docs += [{"id": "s-coca", "product_id": "coca", "quantity": 10, "unit": "un", "min_quantity": 0}]

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    return fake


def as_(user, method, path, body=None):
    return call(method, path, token=token_for(user["id"]), body=body)


def pedido(pid="amos", drink="coca", quantity=1, **extra):
    return call("POST", "/api/public/pedido", headers={"x-forwarded-for": "203.0.113.77"}, body={
        "customer_name": "Ana", "customer_phone": "16999990000", "delivery_type": "retirada", "payment_method": "pix",
        "items": [{"product_id": pid, "name": "x", "price": 0.01, "quantity": quantity, "combo_drink_id": drink}],
        **extra})


def desconto(valor):
    return as_(ADMIN, "PUT", "/api/promotions/combo", {"discount": valor})


def test_cardapio_marca_lanches_e_lista_bebidas_da_loja(db):
    _, body = call("GET", "/api/public/cardapio")
    assert {p["id"] for p in body["products"] if p["combo"]} == {"amos"}
    assert body["combo"]["discount"] == 0
    assert body["combo"]["drinks"] == [  # refrigerante primeiro; repetida, desligada e oculta fora
        {"id": "coca", "name": "Coca-Cola lata", "menu_price": 7.5, "on_promo": False, "price": 7.5},
        {"id": "suco", "name": "Suco de Laranja", "menu_price": 9.9, "on_promo": False, "price": 9.9}]


def test_lanche_com_bebida_nas_proprias_escolhas_ja_e_combo(db):
    db.products.docs[0]["option_groups"] = [{"id": "g", "name": "Refri", "required": False, "max": 1, "show_if": None, "options": [
        {"id": "o", "name": "Suco", "price": 0, "product_id": "suco"}]}]
    _, body = call("GET", "/api/public/cardapio")
    assert not any(p["combo"] for p in body["products"])


def test_pedido_cria_item_proprio_da_bebida_ligado_ao_lanche(db):
    status, criado = pedido(quantity=2)
    assert status == 200, criado
    order = db.orders.docs[0]
    lanche, bebida = order["items"]
    assert (bebida["product_id"], bebida["type"], bebida["quantity"], bebida["unit_price"]) == ("coca", "drink", 2, 7.5)
    assert bebida["combo"] == {"item_id": lanche["id"], "name": "Amós"}
    assert "promo_id" not in bebida and bebida["cashier_pick"] is True  # lata: quem pega é o caixa
    assert order["total"] == 70.8
    _, visto = call("GET", f"/api/public/pedido/{criado['tracking_token']}")
    assert [i["name"] for i in visto["items"]] == ["Amós ", "Combo Amós: + Coca-Cola lata"]


def test_estoque_baixa_a_bebida_uma_vez(db):
    db.products.docs[5]["site_drink_by"] = "bar"  # a da lata, que sai pelo caixa, está em test_bebidas_caixa.py
    pedido(quantity=2)
    order = db.orders.docs[0]
    for item in list(order["items"]):
        assert as_(ADMIN, "PUT", f"/api/orders/{order['id']}/item/{item['id']}/status", {"status": "delivered"})[0] == 200
    assert db.stock.docs[0]["quantity"] == 8


def test_desconto_do_combo_no_cardapio_no_pedido_e_no_caixa(db):
    status, salvo = desconto(1.5)
    assert (status, salvo["discount"]) == (200, 1.5)
    _, body = call("GET", "/api/public/cardapio")
    assert body["combo"]["drinks"][0]["price"] == 6.0
    assert next(p for p in body["products"] if p["id"] == "coca")["price"] == 7.5  # avulsa não muda
    pedido(quantity=2)
    order = db.orders.docs[0]
    bebida = order["items"][1]
    assert (bebida["unit_price"], bebida["promo_original_price"], bebida["promo_name"]) == (6.0, 7.5, "Desconto do combo")
    assert billing.line_promo_cents(bebida) == 300 and order["total"] == 67.8


def test_desconto_maior_que_a_bebida_nao_fica_negativo(db):
    desconto(50)
    assert pedido()[0] == 200
    assert db.orders.docs[0]["items"][1]["unit_price"] == 0
    assert db.orders.docs[0]["total"] == 27.9


def test_soma_com_promocao_da_bebida(db):
    db.promotions.docs.append({"id": "pr", "name": "Refri 20%", "is_active": True, "discount_type": "percent",
                               "discount_value": 20, "category_ids": ["c-r"], "product_ids": [], "weekdays": [],
                               "start_date": "2020-01-01", "end_date": "2099-12-31", "start_time": None,
                               "end_time": None, "channels": ["cardapio"]})
    desconto(1)
    _, body = call("GET", "/api/public/cardapio")
    pedido()
    bebida = db.orders.docs[0]["items"][1]
    assert body["combo"]["drinks"][0]["price"] == bebida["unit_price"] == 5.0
    assert bebida["promo_original_price"] == 7.5 and bebida["promo_id"] == "combo:pr"


@pytest.mark.parametrize("pid, drink", [("amos", "off"), ("amos", "oculta"), ("amos", "batata"), ("amos", "nada"),
                                        ("combo-amos", "coca"), ("batata", "coca")])
def test_recusa_bebida_fora_da_loja_e_produto_que_nao_vira_combo(db, pid, drink):
    assert pedido(pid, drink)[0] == 400
    assert not db.orders.docs


def test_sem_combo_o_pedido_nao_muda(db):
    assert pedido(drink=None)[0] == 200
    assert len(db.orders.docs[0]["items"]) == 1


@pytest.mark.parametrize("valor", [-1, 101, "abc", None, True, float("nan")])
def test_desconto_invalido(valor):
    with pytest.raises(combo.ComboError):
        combo.normalize_discount(valor)


def test_so_quem_mexe_no_cardapio_configura(db):
    assert as_(ADMIN, "GET", "/api/promotions/combo") == (
        200, {"discount": 0, "excluded_product_ids": [], "snacks": [{"id": "amos", "name": "Amós"}]})
    assert as_(GARCOM, "PUT", "/api/promotions/combo", {"discount": 1})[0] == 403
    assert desconto(-1)[0] == 400


# ---------- não oferecer combo em ----------

def excluir(*ids):
    return as_(ADMIN, "PUT", "/api/promotions/combo", {"excluded_product_ids": list(ids)})


def com_combo():
    return {p["id"] for p in call("GET", "/api/public/cardapio")[1]["products"] if p["combo"]}


def test_acrescimos_ja_nascem_na_lista_sem_ninguem_salvar(db):
    db.products.docs += [produto("piscina", "Piscina de cheddar ", 12.0, "c-h"),
                         produto("bacon", "Adicional de bacon", 6.0, "c-h")]
    assert sorted(as_(ADMIN, "GET", "/api/promotions/combo")[1]["excluded_product_ids"]) == ["bacon", "piscina"]
    assert com_combo() == {"amos"}
    assert pedido("piscina")[0] == 400 and not db.orders.docs
    assert pedido("piscina", None)[0] == 200  # sozinha continua à venda
    assert not db.settings.docs


def test_lista_salva_manda_e_nao_mexe_no_desconto(db):
    db.products.docs.append(produto("piscina", "Piscina de cheddar", 12.0, "c-h"))
    desconto(1)
    assert com_combo() == {"amos"}  # salvar só o desconto mantém a lista padrão
    status, salvo = excluir("amos")
    assert status == 200 and salvo["excluded_product_ids"] == ["amos"] and salvo["discount"] == 1
    assert com_combo() == {"piscina"}
    assert pedido("amos")[0] == 400
    assert excluir()[1]["excluded_product_ids"] == []
    assert com_combo() == {"amos", "piscina"}


@pytest.mark.parametrize("corpo", [{"excluded_product_ids": ["coca"]}, {"excluded_product_ids": "amos"},
                                   {"excluded_product_ids": [1]}, {}])
def test_lista_invalida(db, corpo):
    assert as_(ADMIN, "PUT", "/api/promotions/combo", corpo)[0] == 400
