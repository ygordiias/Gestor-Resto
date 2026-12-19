"""Loja em seções: ordem das categorias, mínimo/quantidade dos adicionais, promoção no card e
andamento do pedido para o link de acompanhar.

Teste OFFLINE (banco falso em memória).
Rodar: cd backend && python -m pytest tests/test_loja_secoes.py
"""
import pytest

import product_options
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

ADMIN = {"id": "u-admin", "name": "Admin", "email": "admin@x", "role": "admin", "is_active": True}
CAIXA = {"id": "u-caixa", "name": "Caixa", "email": "caixa@x", "role": "cashier", "is_active": True}
TURBINE = {"id": "g", "name": "Turbine seu lanche", "required": False, "max": 5, "show_if": None, "options": [
    {"id": "o-bacon", "name": "Bacon", "price": 7.5, "product_id": "p-bacon"},
    {"id": "o-ovo", "name": "Ovo", "price": 3.0, "product_id": None}]}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA)]
    fake.categories.docs += [{"id": c, "name": n} for c, n in (
        ("beb", "Bebidas"), ("adi", "Adicionais"), ("lan", "Lanches"), ("vazia", "Marmitas"))]
    base = {"type": "food", "is_available": True}
    fake.products.docs += [
        {"id": "p-davi", "name": "Davi", "price": 30.0, "category_id": "lan", "option_groups": [TURBINE], **base},
        {"id": "p-coca", "name": "Coca", "price": 7.0, "category_id": "beb", **base},
        {"id": "p-bacon", "name": "Bacon", "price": 7.5, "category_id": "adi", **base}]
    fake.stock.docs.append({"id": "s-bacon", "product_id": "p-bacon", "quantity": 10, "unit": "unit", "min_quantity": 0})
    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.store_hours, "status", lambda *a, **k: {"is_open": True, "label": ""})
    return fake


def cardapio():
    return call("GET", "/api/public/cardapio")[1]


def ordenar(ids, user=ADMIN):
    return call("PUT", "/api/categories/order", token_for(user["id"]), {"ids": ids})


def pedir(*picks):
    return call("POST", "/api/public/pedido", body={
        "customer_name": "Ana", "customer_phone": "16999990000", "delivery_type": "retirada", "payment_method": "pix",
        "items": [{"product_id": "p-davi", "name": "x", "price": 0, "quantity": 1, "choices": {"g": list(picks)}}]})


def test_ordem_das_categorias_vale_na_loja_e_no_gestor(db):
    assert [c["id"] for c in cardapio()["categories"]] == ["beb", "lan"]  # vazia e adicionais fora
    assert ordenar(["lan", "beb", "adi", "vazia"])[0] == 200
    assert [c["id"] for c in cardapio()["categories"]] == ["lan", "beb"]
    assert [c["id"] for c in call("GET", "/api/categories", token_for(CAIXA["id"]))[1]] == ["lan", "beb", "adi", "vazia"]
    assert all("sort_order" not in c for c in cardapio()["categories"])


def test_categoria_nova_vai_para_o_fim(db):
    ordenar(["lan", "beb", "adi", "vazia"])
    db.categories.docs.insert(0, {"id": "nova", "name": "Sucos"})
    assert call("GET", "/api/categories", token_for(ADMIN["id"]))[1][-1]["id"] == "nova"


def test_ordem_so_admin_e_so_categoria_que_existe(db):
    assert ordenar(["lan"], CAIXA)[0] == 403
    assert ordenar(["lan", "sumiu"])[0] == 400 and ordenar(["lan", "lan"])[0] == 400


def test_mesmo_adicional_duas_vezes_soma_preco_e_estoque(db):
    status, body = pedir("o-bacon", "o-bacon", "o-ovo")
    assert status == 200 and body["total"] == 48.0
    item = db.orders.docs[0]["items"][0]
    assert product_options.stock_parts(item) == ["p-davi", "p-bacon", "p-bacon"]
    publico = call("GET", f"/api/public/pedido/{body['tracking_token']}")[1]
    assert publico["items"][0]["options"] == ["2x Bacon", "Ovo"]


def test_passa_do_maximo_e_recusado(db):
    status, body = pedir(*["o-bacon"] * 6)
    assert status == 400 and "no máximo 5" in body["detail"]


def test_minimo_de_escolhas(db):
    grupo = {"name": "Sabores", "required": True, "min": 2, "max": 3, "options": [{"name": "A", "price": 0}, {"name": "B", "price": 0}]}
    assert call("PUT", "/api/products/p-davi", token_for(ADMIN["id"]), {"option_groups": [grupo]})[0] == 200
    g = cardapio()["products"][0]["option_groups"][0]
    assert (g["required"], g["min"], g["max"]) == (True, 2, 3)
    with pytest.raises(product_options.OptionsError, match="pelo menos 2"):
        product_options.resolve("Davi", [{**g, "show_if": None}], {g["id"]: [g["options"][0]["id"]]}, {})


def test_grupo_antigo_sem_minimo(db):
    g = cardapio()["products"][0]["option_groups"][0]
    assert (g["min"], g["max"]) == (0, 5)
    assert product_options.minimum_of({"required": True}) == 1


def test_promocao_do_cardapio_mostra_preco_riscado_igual_ao_cobrado(db):
    hoje = server.promotions.now_local().date().isoformat()
    db.promotions.docs.append({"id": "pr", "name": "Quinta", "is_active": True, "discount_type": "percent",
                               "discount_value": 10.0, "category_ids": ["lan"], "product_ids": [], "weekdays": [],
                               "start_date": hoje, "end_date": hoje, "start_time": None, "end_time": None,
                               "channels": ["cardapio"]})
    davi, coca = (next(p for p in cardapio()["products"] if p["id"] == i) for i in ("p-davi", "p-coca"))
    assert (davi["price"], davi["original_price"]) == (27.0, 30.0)
    assert (coca["price"], coca["original_price"]) == (7.0, None)
    assert pedir()[1]["total"] == davi["price"]


@pytest.mark.parametrize("itens,esperado", [
    (["pending", "pending"], "pending"), (["preparing", "pending"], "preparing"), (["ready", "pending"], "preparing"),
    (["ready", "ready"], "ready"), (["delivered", "ready"], "ready"), (["delivered", "cancelled"], "delivered")])
def test_andamento_vem_dos_itens_enquanto_o_pedido_esta_aberto(db, itens, esperado):
    _, criado = pedir()
    pedido = db.orders.docs[0]
    pedido["items"] = [{**pedido["items"][0], "status": s} for s in itens]
    pedido["items"].append({**pedido["items"][0], "status": "delivered", "counter_item": True})  # balcão não conta
    body = call("GET", f"/api/public/pedido/{criado['tracking_token']}")[1]
    assert body["status"] == esperado and body["finished_at"] is None


def test_pedido_fechado_diz_quando_terminou(db):
    _, criado = pedir()
    db.orders.docs[0].update(is_closed=True, status="delivered", closed_at="2026-12-18T22:00:00+00:00")
    body = call("GET", f"/api/public/pedido/{criado['tracking_token']}")[1]
    assert body["status"] == "delivered" and body["finished_at"] == "2026-12-18T22:00:00+00:00"
