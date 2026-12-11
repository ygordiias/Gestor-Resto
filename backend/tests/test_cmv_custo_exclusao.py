"""CMV (origem do custo, unidades, margem por canal) e exclusão lógica de cardápio e estoque.

Teste OFFLINE. Rodar: cd backend && python -m pytest tests/test_cmv_custo_exclusao.py
"""
import asyncio

import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

import cmv

ROLES = ["superadmin", "admin", "waiter", "cashier", "kitchen", "bar"]
USERS = {r: {"id": f"u-{r}", "name": f"Nome {r}", "email": f"{r}@x", "role": r, "is_active": True} for r in ROLES}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs.extend(dict(u) for u in USERS.values())
    fake.categories.docs.extend([
        {"id": "cat-lanche", "name": "Lanches", "type": "food", "icon": "🍔"},
        {"id": "cat-bebida", "name": "Bebidas", "type": "drink"},
    ])
    fake.finance_settings.docs.append({"_id": "config", "taxa_plataforma_pct": {"ifood": 23.0, "99food": 15.0}})
    monkeypatch.setattr(server, "db", fake)
    return fake


def tok(role="admin"):
    return token_for(USERS[role]["id"])


def product(db, pid, price, cost=0, category="cat-lanche", **kw):
    doc = {"id": pid, "name": kw.pop("name", pid), "category_id": category, "price": price, "cost": cost,
           "type": "food", "is_available": True, **kw}
    db.products.docs.append(doc)
    return doc


def stock(db, sid, unit, unit_cost, quantity=100.0, **kw):
    doc = {"id": sid, "name": kw.pop("name", sid), "unit": unit, "unit_cost": unit_cost, "quantity": quantity,
           "min_quantity": 0, "max_quantity": 1000, "stock_type": "raw_material", **kw}
    db.stock.docs.append(doc)
    return doc


def recipe(db, pid, *ingredients):
    doc = {"id": f"r-{pid}", "product_id": pid, "ingredients": list(ingredients)}
    db.recipes.docs.append(doc)
    return doc


def report(role="admin"):
    status, body = call("GET", "/api/cmv/report", token=tok(role))
    assert status == 200, body
    return {r["product_id"]: r for r in body}


def qty(db, sid):
    return next(s for s in db.stock.docs if s["id"] == sid)["quantity"]


# ------------------------------------------------------------------ unidades (puro)
@pytest.mark.parametrize("q,unit,stock_unit,expected", [
    (150, "g", "kg", 0.15),
    (1.5, "kg", "kg", 1.5),
    (1, "kg", "gram", 1000),
    (30, "g", "gram", 30),
    (300, "ml", "liter", 0.3),
    (2, "L", "liter", 2),
    (2, "un", "unit", 2),
    (150, None, "kg", 150),   # receita antiga sem unidade: exatamente como antes
    (0.2, "", "kg", 0.2),
])
def test_unit_conversion(q, unit, stock_unit, expected):
    assert cmv.to_stock_qty(q, unit, stock_unit) == pytest.approx(expected)


@pytest.mark.parametrize("unit,stock_unit", [("g", "liter"), ("ml", "kg"), ("un", "gram"), ("kg", "unit"), ("xx", "kg")])
def test_unit_conversion_incompatible(unit, stock_unit):
    with pytest.raises(cmv.UnitError):
        cmv.to_stock_qty(1, unit, stock_unit)


@pytest.mark.parametrize("alias,canon", [("gram", "g"), ("liter", "L"), ("l", "L"), ("unit", "un"), ("g", "g"), ("", None)])
def test_unit_aliases(alias, canon):
    assert cmv.normalize_unit(alias) == canon


def test_compatible_units():
    assert cmv.compatible_units("kg") == ["g", "kg"]
    assert cmv.compatible_units("liter") == ["ml", "L"]
    assert cmv.compatible_units("unit") == ["un"]


def test_suspicious_unit_only_without_unit():
    assert cmv.suspicious_unit(150, None, "kg")
    assert cmv.suspicious_unit(200, None, "liter")
    assert cmv.suspicious_unit(0.15, None, "gram")
    assert cmv.suspicious_unit(0.15, None, "kg") is None
    assert cmv.suspicious_unit(150, "g", "kg") is None
    assert cmv.suspicious_unit(3, None, "unit") is None


def test_unit_cost_four_decimals():
    assert cmv.round_unit_cost(0.04237) == 0.0424
    assert cmv.round_unit_cost("0.00005") == 0.0001
    with pytest.raises(ValueError):
        cmv.round_unit_cost(-1)


# ------------------------------------------------------------------ origem do custo (puro)
def test_cost_source_order():
    p = {"id": "p", "price": 30, "cost": 9}
    rec = {"ingredients": [{"stock_item_id": "s", "quantity": 1}]}
    own = {"unit_cost": 4.5}
    assert cmv.product_cost(p, rec, {"total_cost": 7.0}, own)["cost_source"] == "receita"
    assert cmv.product_cost(p, rec, {"total_cost": 7.0}, own)["cost"] == 7.0
    assert cmv.product_cost(p, None, None, own) == {"cost": 4.5, "cost_source": "estoque", "incomplete_ingredients": []}
    assert cmv.product_cost(p, None, None, None)["cost_source"] == "manual"
    assert cmv.product_cost(p, None, None, {"unit_cost": 0})["cost_source"] == "manual"
    assert cmv.product_cost(p, None, None, {"unit_cost": 4.5, "deleted": True})["cost_source"] == "manual"
    assert cmv.product_cost({"cost": 0}, None, None, None) == {"cost": None, "cost_source": None, "incomplete_ingredients": []}
    # Receita vazia não conta como receita.
    assert cmv.product_cost(p, {"ingredients": []}, None, own)["cost_source"] == "estoque"


def test_channel_margins():
    m = cmv.channel_margins(50.0, 20.0, {"ifood": 23, "99food": 15})
    assert m["salao"] == {"label": "Salão", "price": 50.0, "extra_cost": 0.0, "fee_pct": 0.0, "fee": 0.0,
                          "profit": 30.0, "margin": 60.0}
    assert m["site_whatsapp"]["profit"] == 30.0
    assert m["99food"]["fee"] == 7.5 and m["99food"]["profit"] == 22.5 and m["99food"]["margin"] == 45.0
    assert m["ifood"]["fee"] == 11.5 and m["ifood"]["profit"] == 18.5 and m["ifood"]["margin"] == 37.0
    none = cmv.channel_margins(50.0, None, {"ifood": 23})
    assert all(c["profit"] is None and c["margin"] is None for c in none.values())


# ------------------------------------------------------------------ relatório
def test_report_cost_sources_and_units(db):
    stock(db, "carne", "kg", 40.0)
    stock(db, "pao", "unit", 1.2)
    stock(db, "coca-est", "unit", 3.5, product_id="coca")
    product(db, "burger", 30.0, cost=99)  # receita ganha do custo manual
    recipe(db, "burger", {"stock_item_id": "carne", "quantity": 150, "unit": "g"},
           {"stock_item_id": "pao", "quantity": 1, "unit": "un"})
    product(db, "coca", 8.0, category="cat-bebida")
    product(db, "porcao", 40.0, cost=12.0)
    product(db, "agua", 5.0, category="cat-bebida")

    rows = report()
    burger = rows["burger"]
    assert burger["cost_source"] == "receita" and burger["cost"] == pytest.approx(7.2)  # 0,15 kg x 40 + 1,20
    assert burger["has_cost"] and burger["incomplete_ingredients"] == []
    assert burger["category_name"] == "Lanches"
    assert burger["channels"]["ifood"]["profit"] == pytest.approx(30 - 6.9 - 7.2)
    assert rows["coca"]["cost_source"] == "estoque" and rows["coca"]["cost"] == 3.5
    assert rows["porcao"]["cost_source"] == "manual" and rows["porcao"]["cost"] == 12.0
    agua = rows["agua"]
    assert agua["has_cost"] is False and agua["cost"] is None and agua["cost_source"] is None
    assert agua["margin"] is None and agua["profit"] is None  # nada de "100%" para quem não tem custo
    assert all(c["margin"] is None for c in agua["channels"].values())


def test_report_legacy_recipe_without_unit_is_unchanged(db):
    stock(db, "carne", "kg", 40.0)
    product(db, "sansao", 35.0)
    recipe(db, "sansao", {"stock_item_id": "carne", "quantity": 0.2})
    assert report()["sansao"]["cost"] == pytest.approx(8.0)


def test_report_incomplete_recipe(db):
    stock(db, "queijo", "kg", 0)  # custo 0
    stock(db, "carne", "kg", 40.0)
    product(db, "salomao", 38.0, cost=10)
    recipe(db, "salomao", {"stock_item_id": "queijo", "quantity": 50, "unit": "g"},
           {"stock_item_id": "sumiu", "quantity": 1})
    row = report()["salomao"]
    assert row["cost_source"] == "receita"
    assert row["has_cost"] is False and row["cost"] is None  # receita só com insumos sem custo
    names = {i["name"] for i in row["incomplete_ingredients"]}
    assert "queijo" in names and "insumo removido" in names

    recipe_partial = next(r for r in db.recipes.docs if r["product_id"] == "salomao")
    recipe_partial["ingredients"].append({"stock_item_id": "carne", "quantity": 100, "unit": "g"})
    row = report()["salomao"]
    assert row["has_cost"] and row["cost"] == pytest.approx(4.0) and len(row["incomplete_ingredients"]) == 2


def test_report_excludes_deleted_products(db):
    product(db, "velho", 10.0, cost=3, deleted=True)
    product(db, "novo", 10.0, cost=3)
    rows = report()
    assert "velho" not in rows and "novo" in rows


def test_product_cmv_endpoint(db):
    stock(db, "coca-est", "unit", 3.5, product_id="coca")
    product(db, "coca", 8.0, category="cat-bebida")
    status, body = call("GET", "/api/products/coca/cmv", token=tok())
    assert status == 200 and body["cost_source"] == "estoque" and body["channels"]["99food"]["fee_pct"] == 15.0


# ------------------------------------------------------------------ receita: validação e unit-check
def test_recipe_rejects_incompatible_unit(db):
    stock(db, "leite", "liter", 6.0, name="Leite")
    product(db, "milk", 15.0)
    status, body = call("POST", "/api/recipes", token=tok(), body={
        "product_id": "milk", "ingredients": [{"stock_item_id": "leite", "quantity": 200, "unit": "g"}]})
    assert status == 422 and "Leite" in body["detail"]
    status, body = call("POST", "/api/recipes", token=tok(), body={
        "product_id": "milk", "ingredients": [{"stock_item_id": "leite", "quantity": 200, "unit": "ml"}]})
    assert status == 200, body
    assert body["total_cost"] == pytest.approx(1.2)
    assert body["ingredients"] == [{"stock_item_id": "leite", "quantity": 200.0, "unit": "ml"}]


def test_recipe_rejects_missing_stock_item(db):
    product(db, "x", 10.0)
    status, _ = call("POST", "/api/recipes", token=tok(), body={
        "product_id": "x", "ingredients": [{"stock_item_id": "nao-existe", "quantity": 1}]})
    assert status == 422


def test_unit_check_lists_without_changing(db):
    stock(db, "carne", "kg", 40.0, name="Carne")
    product(db, "sansao", 35.0, name="Sansão")
    recipe(db, "sansao", {"stock_item_id": "carne", "quantity": 150})
    before = [dict(i) for i in db.recipes.docs[0]["ingredients"]]
    status, body = call("GET", "/api/recipes/unit-check", token=tok())
    assert status == 200
    assert [(r["product_name"], r["ingredient_name"], r["quantity"]) for r in body] == [("Sansão", "Carne", 150)]
    assert db.recipes.docs[0]["ingredients"] == before


# ------------------------------------------------------------------ baixa de estoque antes/depois
def test_deduct_legacy_recipe_without_unit(db):
    stock(db, "carne", "kg", 40.0, quantity=10.0)
    recipe(db, "sansao", {"stock_item_id": "carne", "quantity": 0.2})
    asyncio.run(server.deduct_stock("sansao", 3))
    assert qty(db, "carne") == pytest.approx(10.0 - 0.6)  # igual a antes: 0,2 x 3 na unidade do insumo
    asyncio.run(server.restore_stock("sansao", 3))
    assert qty(db, "carne") == pytest.approx(10.0)


def test_deduct_with_units(db):
    stock(db, "carne", "kg", 40.0, quantity=10.0)
    stock(db, "leite", "liter", 6.0, quantity=5.0)
    stock(db, "pao", "unit", 1.2, quantity=50)
    recipe(db, "burger", {"stock_item_id": "carne", "quantity": 150, "unit": "g"},
           {"stock_item_id": "leite", "quantity": 100, "unit": "ml"},
           {"stock_item_id": "pao", "quantity": 1, "unit": "un"})
    asyncio.run(server.deduct_stock("burger", 2))
    assert qty(db, "carne") == pytest.approx(9.7)
    assert qty(db, "leite") == pytest.approx(4.8)
    assert qty(db, "pao") == pytest.approx(48)
    asyncio.run(server.restore_stock("burger", 2))
    assert (qty(db, "carne"), qty(db, "leite"), qty(db, "pao")) == pytest.approx((10.0, 5.0, 50))


def test_deduct_shortage_never_blocks_and_goes_negative(db):
    stock(db, "carne", "kg", 40.0, quantity=0.1, name="Carne")
    stock(db, "pao", "unit", 1.2, quantity=0)
    recipe(db, "burger", {"stock_item_id": "carne", "quantity": 150, "unit": "g"},
           {"stock_item_id": "pao", "quantity": 1, "unit": "un"})
    asyncio.run(server.deduct_stock("burger", 1))  # não levanta
    assert qty(db, "carne") == pytest.approx(-0.05)
    assert qty(db, "pao") == -1


def test_deduct_legacy_own_stock_shortage_goes_negative(db):
    stock(db, "coca-est", "unit", 3.5, quantity=1, product_id="coca")
    asyncio.run(server.deduct_stock("coca", 3))
    assert qty(db, "coca-est") == -2


def test_deduct_missing_ingredient_does_not_block_others(db):
    stock(db, "pao", "unit", 1.2, quantity=10)
    recipe(db, "burger", {"stock_item_id": "sumiu", "quantity": 1}, {"stock_item_id": "pao", "quantity": 1, "unit": "un"})
    asyncio.run(server.deduct_stock("burger", 2))
    assert qty(db, "pao") == 8


def test_validate_stock_only_warns_and_sums_items(db):
    stock(db, "carne", "kg", 40.0, quantity=0.2, name="Carne")
    stock(db, "coca-est", "unit", 3.5, quantity=0, product_id="coca")
    recipe(db, "burger", {"stock_item_id": "carne", "quantity": 150, "unit": "g"})
    recipe(db, "duplo", {"stock_item_id": "carne", "quantity": 100, "unit": "g"})
    items = [{"product_id": "burger", "product_name": "Burger", "quantity": 1},
             {"product_id": "duplo", "product_name": "Duplo", "quantity": 1},
             {"product_id": "coca", "product_name": "Coca", "quantity": 1}]
    warnings = asyncio.run(server.validate_stock(items))
    assert len(warnings) == 2
    assert warnings[0].startswith("Carne: precisa de 0.25, saldo 0.2")
    assert warnings[1].startswith("Coca: precisa de 1, saldo 0")
    assert asyncio.run(server.validate_stock(items[:1])) == []
    assert (qty(db, "carne"), qty(db, "coca-est")) == (0.2, 0)  # conferir não baixa nada


def test_deduct_own_stock_item_and_deleted_items(db):
    stock(db, "coca-est", "unit", 3.5, quantity=10, product_id="coca")
    asyncio.run(server.deduct_stock("coca", 2))
    assert qty(db, "coca-est") == 8
    db.stock.docs[0]["deleted"] = True  # item excluído não recebe mais baixa
    asyncio.run(server.deduct_stock("coca", 2))
    assert qty(db, "coca-est") == 8

    stock(db, "carne", "kg", 40.0, quantity=10.0, deleted=True)
    stock(db, "pao", "unit", 1.2, quantity=50)
    recipe(db, "burger", {"stock_item_id": "carne", "quantity": 150, "unit": "g"},
           {"stock_item_id": "pao", "quantity": 1, "unit": "un"})
    asyncio.run(server.deduct_stock("burger", 1))
    assert qty(db, "carne") == 10.0 and qty(db, "pao") == 49


# ------------------------------------------------------------------ estoque: custo com 4 casas
def test_stock_unit_cost_four_decimals(db):
    status, body = call("POST", "/api/stock", token=tok(), body={
        "name": "Queijo", "quantity": 1000, "unit": "gram", "unit_cost": 0.04237})
    assert status == 200 and body["unit_cost"] == 0.0424
    sid = body["id"]
    assert call("PUT", f"/api/stock/{sid}", token=tok(), body={"unit_cost": 0.123456})[0] == 200
    assert db.stock.docs[0]["unit_cost"] == 0.1235
    assert call("PUT", f"/api/stock/{sid}", token=tok(), body={"unit_cost": -1})[0] == 422
    assert call("POST", "/api/stock", token=tok(), body={
        "name": "X", "quantity": 1, "unit": "gram", "unit_cost": -0.5})[0] == 422


# ------------------------------------------------------------------ exclusão lógica: cardápio
def test_delete_and_restore_product(db):
    product(db, "burger", 30.0, cost=10)
    product(db, "coca", 8.0)
    assert call("DELETE", "/api/products/burger", token=tok(), body={})[0] == 422  # motivo obrigatório

    status, body = call("DELETE", "/api/products/burger", token=tok(), body={"reason": "Saiu do cardápio"})
    assert status == 200, body
    doc = next(p for p in db.products.docs if p["id"] == "burger")  # continua no banco
    assert doc["deleted"] is True and doc["deleted_reason"] == "Saiu do cardápio"
    assert doc["deleted_by"]["id"] == "u-admin" and doc["deleted_at"]
    assert [p["id"] for p in call("GET", "/api/products", token=tok("waiter"))[1]] == ["coca"]
    assert [p["id"] for p in call("GET", "/api/public/cardapio")[1]["products"]] == ["coca"]
    assert [p["id"] for p in call("GET", "/api/products/deleted", token=tok())[1]] == ["burger"]
    assert call("GET", "/api/products/burger", token=tok())[0] == 200  # relatórios antigos ainda acham
    assert call("DELETE", "/api/products/burger", token=tok(), body={"reason": "de novo"})[0] == 409
    assert not server._sellable(doc)

    status, body = call("POST", "/api/products/burger/restore", token=tok("superadmin"), body={"reason": "Voltou"})
    assert status == 200, body
    assert doc["deleted"] is False and doc["deleted_by"] is None
    assert [h["action"] for h in doc["deletion_history"]] == ["excluido", "restaurado"]
    assert doc["deletion_history"][1]["by"]["id"] == "u-superadmin"
    assert sorted(p["id"] for p in call("GET", "/api/products", token=tok())[1]) == ["burger", "coca"]
    assert call("POST", "/api/products/burger/restore", token=tok(), body={})[0] == 409
    assert call("DELETE", "/api/products/nada", token=tok(), body={"reason": "teste"})[0] == 404


def test_put_product_cannot_bypass_deletion(db):
    product(db, "burger", 30.0)
    assert call("PUT", "/api/products/burger", token=tok(), body={"deleted": True, "cost": 4.5})[0] == 200
    doc = db.products.docs[0]
    assert "deleted" not in doc and doc["cost"] == 4.5
    assert call("PUT", "/api/products/burger", token=tok(), body={"cost": -1})[0] == 422


def test_deleted_product_cannot_be_sold_online(db):
    product(db, "burger", 30.0, deleted=True)
    status, _ = call("POST", "/api/public/pedido", body={
        "customer_name": "Ana", "customer_phone": "16999999999", "delivery_type": "retirada",
        "payment_method": "pix", "items": [{"product_id": "burger", "name": "Burger", "price": 30, "quantity": 1}]})
    assert status == 400
    assert not db.orders.docs


# ------------------------------------------------------------------ exclusão lógica: estoque
def test_delete_stock_used_in_recipe_needs_confirmation(db):
    stock(db, "carne", "kg", 40.0)
    stock(db, "sal", "kg", 2.0)
    product(db, "burger", 30.0, name="Burger")
    product(db, "antigo", 30.0, name="Antigo", deleted=True)
    recipe(db, "burger", {"stock_item_id": "carne", "quantity": 150, "unit": "g"})
    recipe(db, "antigo", {"stock_item_id": "carne", "quantity": 100, "unit": "g"})

    status, body = call("GET", "/api/stock/carne/usage", token=tok())
    assert status == 200 and body["recipe_products"] == [{"id": "burger", "name": "Burger"}]

    status, body = call("DELETE", "/api/stock/carne", token=tok(), body={"reason": "Trocou fornecedor"})
    assert status == 409 and body["detail"]["recipe_products"] == [{"id": "burger", "name": "Burger"}]
    assert not db.stock.docs[0].get("deleted")

    status, body = call("DELETE", "/api/stock/carne", token=tok(), body={"reason": "Trocou fornecedor", "confirm": True})
    assert status == 200, body
    assert [s["id"] for s in call("GET", "/api/stock", token=tok())[1]] == ["sal"]
    assert [s["id"] for s in call("GET", "/api/stock/deleted", token=tok())[1]] == ["carne"]
    # A receita continua com o custo do insumo excluído, marcado como excluído.
    rows = report()
    assert rows["burger"]["cost"] == pytest.approx(6.0)
    assert rows["burger"]["ingredients_detail"][0]["deleted"] is True
    assert rows["burger"]["incomplete_ingredients"] == [{"name": "carne (excluído)", "problem": "insumo excluído"}]

    # Insumo sem uso: exclui sem confirmação.
    assert call("DELETE", "/api/stock/sal", token=tok(), body={"reason": "Não usa mais"})[0] == 200

    status, body = call("POST", "/api/stock/carne/restore", token=tok(), body={})
    assert status == 200
    assert [h["action"] for h in db.stock.docs[0]["deletion_history"]] == ["excluido", "restaurado"]
    assert [s["id"] for s in call("GET", "/api/stock", token=tok())[1]] == ["carne"]


def test_put_stock_cannot_bypass_deletion(db):
    stock(db, "carne", "kg", 40.0)
    assert call("PUT", "/api/stock/carne", token=tok(), body={"deleted": True, "quantity": 3})[0] == 200
    assert "deleted" not in db.stock.docs[0] and db.stock.docs[0]["quantity"] == 3


# ------------------------------------------------------------------ permissões
@pytest.mark.parametrize("role", ["cashier", "waiter", "kitchen", "bar"])
@pytest.mark.parametrize("method,path,body", [
    ("DELETE", "/api/products/p1", {"reason": "teste de perfil"}),
    ("POST", "/api/products/p1/restore", {}),
    ("GET", "/api/products/deleted", None),
    ("PUT", "/api/products/p1", {"cost": 1}),
    ("DELETE", "/api/stock/s1", {"reason": "teste de perfil", "confirm": True}),
    ("POST", "/api/stock/s1/restore", {}),
    ("GET", "/api/stock/deleted", None),
    ("GET", "/api/stock/s1/usage", None),
    ("PUT", "/api/stock/s1", {"unit_cost": 1}),
    ("GET", "/api/cmv/report", None),
    ("GET", "/api/recipes/unit-check", None),
    ("POST", "/api/recipes", {"product_id": "p1", "ingredients": []}),
])
def test_only_admin(db, role, method, path, body):
    product(db, "p1", 10.0, deleted=method == "POST" and "restore" in path)
    stock(db, "s1", "kg", 1.0, deleted=method == "POST" and "restore" in path)
    assert call(method, path, token=tok(role), body=body)[0] == 403
    assert not any(h for p in db.products.docs for h in p.get("deletion_history", []))
    assert not any(h for s in db.stock.docs for h in s.get("deletion_history", []))


@pytest.mark.parametrize("role", ["admin", "superadmin"])
def test_admin_and_superadmin_delete(db, role):
    product(db, "p1", 10.0)
    stock(db, "s1", "kg", 1.0)
    assert call("DELETE", "/api/products/p1", token=tok(role), body={"reason": "teste"})[0] == 200
    assert call("DELETE", "/api/stock/s1", token=tok(role), body={"reason": "teste"})[0] == 200
    assert db.products.docs[0]["deleted_by"]["role"] == role
    assert db.stock.docs[0]["deleted_by"]["role"] == role


# ------------------------------------------------------------------ falta de saldo nunca bloqueia (fluxo completo)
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
def sales_db(db, monkeypatch):
    db.cash_registers.docs.append({"id": "reg-1", "is_open": True, "total_sales": 0.0, "initial_amount": 100.0,
                                   "deposits": 0, "withdrawals": 0, "opened_at": "2026-12-06T00:00:00+00:00"})
    db.tables.docs.append({"id": "t-1", "number": 1, "capacity": 4, "status": "available", "current_order_id": None})

    async def noop(*a, **k):
        return None

    async def no_tables():
        return []

    monkeypatch.setattr(server, "client", _Client())
    monkeypatch.setattr(server, "get_tables", no_tables)
    monkeypatch.setattr(server.sio, "emit", noop)
    stock(db, "carne", "kg", 40.0, quantity=0.1, name="Carne")
    stock(db, "coca-est", "unit", 3.5, quantity=0, product_id="coca")
    product(db, "burger", 30.0, name="Burger")
    product(db, "coca", 8.0, name="Coca", category="cat-bebida", counter_item=True)
    recipe(db, "burger", {"stock_item_id": "carne", "quantity": 150, "unit": "g"})
    return db


def test_counter_sale_without_stock_closes_and_goes_negative(sales_db):
    status, sale = call("POST", "/api/orders/counter", token=tok("cashier"), body={"items": [
        {"product_id": "burger", "quantity": 1}, {"product_id": "coca", "quantity": 2}]})
    assert status == 200, sale
    assert len(sale["stock_warnings"]) == 2  # avisa, não bloqueia
    status, closed = call("POST", f"/api/orders/{sale['id']}/close", token=tok("cashier"),
                          body={"payments": [{"method": "cash", "amount": 50.0}]})
    assert status == 200, closed
    order = next(o for o in sales_db.orders.docs if o["id"] == sale["id"])
    assert order["is_closed"] is True
    assert all(i["stock_deducted"] for i in order["items"])
    assert qty(sales_db, "carne") == pytest.approx(-0.05)
    assert qty(sales_db, "coca-est") == -2
    assert "stock_warnings" not in order  # aviso só na resposta, não no pedido


def test_waiter_order_without_stock_is_accepted(sales_db):
    status, body = call("POST", "/api/orders", token=tok("waiter"), body={
        "table_id": "t-1", "table_number": 1, "items": [
            {"product_id": "coca", "product_name": "Coca", "quantity": 1, "unit_price": 8.0, "type": "drink"}]})
    assert status == 200, body
    assert body["stock_warnings"] and body["stock_warnings"][0].startswith("Coca")


def test_kds_delivered_without_stock_is_not_stuck(sales_db):
    status, sale = call("POST", "/api/orders/counter", token=tok("cashier"),
                        body={"items": [{"product_id": "burger", "quantity": 1}]})
    assert status == 200, sale
    item_id = sale["items"][0]["id"]
    status, body = call("PUT", f"/api/orders/{sale['id']}/item/{item_id}/status", token=tok("kitchen"),
                        body={"status": "delivered"})
    assert status == 200, body
    order = next(o for o in sales_db.orders.docs if o["id"] == sale["id"])
    assert order["items"][0]["status"] == "delivered" and order["items"][0]["stock_deducted"] is True
    assert qty(sales_db, "carne") == pytest.approx(-0.05)


def test_recipe_accepts_pr5_unit_names(db):
    stock(db, "carne", "kg", 40.0)
    product(db, "burger", 30.0)
    status, body = call("POST", "/api/recipes", token=tok(), body={
        "product_id": "burger", "ingredients": [{"stock_item_id": "carne", "quantity": 150, "unit": "gram"}]})
    assert status == 200, body
    assert body["ingredients"][0]["unit"] == "g" and body["total_cost"] == pytest.approx(6.0)


# ------------------------------------------------------------------ falhas de baixa (stock_deduction_failures)
def failures(db):
    return db.stock_deduction_failures.docs


def test_failures_recorded_with_partial_deduction(db):
    stock(db, "pao", "unit", 1.2, quantity=10, name="Pão")
    stock(db, "queijo", "kg", 40.0, quantity=5, name="Queijo", deleted=True)
    stock(db, "leite", "kg", 6.0, quantity=5, name="Leite")  # receita em ml: unidade incompatível
    product(db, "burger", 30.0, name="Burger")
    recipe(db, "burger", {"stock_item_id": "sumiu", "quantity": 1},
           {"stock_item_id": "queijo", "quantity": 30, "unit": "g"},
           {"stock_item_id": "leite", "quantity": 100, "unit": "ml"},
           {"stock_item_id": "pao", "quantity": 1, "unit": "un"})
    asyncio.run(server.deduct_stock("burger", 2, order_code="o-1"))
    # Baixa parcial: só o pão baixa.
    assert (qty(db, "pao"), qty(db, "queijo"), qty(db, "leite")) == (8, 5, 5)
    by_kind = {f["kind"]: f for f in failures(db)}
    assert set(by_kind) == {"insumo_inexistente", "insumo_excluido", "unidade_incompativel"}
    f = by_kind["insumo_excluido"]
    assert (f["product_id"], f["product_name"], f["stock_item_id"], f["stock_item_name"]) == \
        ("burger", "Burger", "queijo", "Queijo")
    assert f["occurrences"] == 1 and f["last_orders"] == ["o-1"] and f["resolved"] is False
    assert f["operation"] == "baixa"
    assert by_kind["insumo_inexistente"]["stock_item_id"] == "sumiu"


def test_failures_grouped_by_product_item_kind(db):
    stock(db, "queijo", "kg", 40.0, deleted=True)
    product(db, "burger", 30.0)
    product(db, "cheese", 25.0)
    recipe(db, "burger", {"stock_item_id": "queijo", "quantity": 30, "unit": "g"})
    recipe(db, "cheese", {"stock_item_id": "queijo", "quantity": 50, "unit": "g"})
    for n in range(12):
        asyncio.run(server.deduct_stock("burger", 1, order_code=f"o-{n}"))
    asyncio.run(server.deduct_stock("cheese", 1, order_code="o-x"))
    assert len(failures(db)) == 2  # um grupo por produto + insumo + tipo
    burger = next(f for f in failures(db) if f["product_id"] == "burger")
    assert burger["occurrences"] == 12
    assert burger["last_orders"][0] == "o-11" and len(burger["last_orders"]) == 10


def test_restore_records_failure_too(db):
    stock(db, "pao", "unit", 1.2, quantity=10)
    product(db, "burger", 30.0)
    recipe(db, "burger", {"stock_item_id": "sumiu", "quantity": 1}, {"stock_item_id": "pao", "quantity": 1, "unit": "un"})
    asyncio.run(server.restore_stock("burger", 1, order_code="o-1"))
    assert qty(db, "pao") == 11
    assert [(f["kind"], f["operation"]) for f in failures(db)] == [("insumo_inexistente", "devolucao")]


def test_no_failure_without_recipe_and_stock_nor_for_shortage(db):
    product(db, "agua", 5.0)
    asyncio.run(server.deduct_stock("agua", 3, order_code="o-1"))  # sem receita e sem estoque
    stock(db, "carne", "kg", 40.0, quantity=0)
    product(db, "burger", 30.0)
    recipe(db, "burger", {"stock_item_id": "carne", "quantity": 150, "unit": "g"})
    asyncio.run(server.deduct_stock("burger", 1, order_code="o-2"))  # falta de saldo: baixa e fica negativo
    assert qty(db, "carne") == pytest.approx(-0.15)
    assert failures(db) == []
    assert report()["agua"]["has_cost"] is False  # aparece como sem custo no CMV


def test_validate_stock_warns_about_recipe_problems_without_recording(db):
    stock(db, "pao", "unit", 1.2, quantity=10)
    recipe(db, "burger", {"stock_item_id": "sumiu", "quantity": 1}, {"stock_item_id": "pao", "quantity": 1, "unit": "un"})
    warnings = asyncio.run(server.validate_stock([{"product_id": "burger", "product_name": "Burger", "quantity": 1}]))
    assert len(warnings) == 1 and warnings[0].startswith("Burger: insumo não encontrado")
    assert failures(db) == []


def test_record_failure_never_raises(db, monkeypatch):
    class Broken:
        async def find_one(self, *a, **k):
            raise RuntimeError("banco fora")

    monkeypatch.setattr(db, "_cols", {**db._cols, "stock_deduction_failures": Broken()})
    asyncio.run(server.record_stock_failure("insumo_inexistente", "p", "teste"))  # não levanta


def test_unexpected_error_on_close_is_recorded_and_never_blocks(sales_db, monkeypatch):
    status, sale = call("POST", "/api/orders/counter", token=tok("cashier"),
                        body={"items": [{"product_id": "burger", "quantity": 1}]})
    assert status == 200, sale

    async def broken_deduct(*a, **k):
        raise RuntimeError("falha inesperada")

    monkeypatch.setattr(server, "deduct_stock", broken_deduct)
    status, closed = call("POST", f"/api/orders/{sale['id']}/close", token=tok("cashier"),
                          body={"payments": [{"method": "cash", "amount": 50.0}]})
    assert status == 200, closed
    order = next(o for o in sales_db.orders.docs if o["id"] == sale["id"])
    assert order["is_closed"] is True and order["items"][0]["stock_deducted"] is False
    f = failures(sales_db)[0]
    assert f["kind"] == "erro_inesperado" and f["product_id"] == "burger" and f["last_orders"] == [sale["id"]]
    assert "RuntimeError" in f["detail"]


def test_failures_panel_list_and_resolve(db):
    db.orders.docs.append({"id": "o-1", "order_number": 42, "business_date": "2026-12-08", "table_number": 7})
    stock(db, "queijo", "kg", 40.0, deleted=True, name="Queijo")
    product(db, "burger", 30.0, name="Burger")
    recipe(db, "burger", {"stock_item_id": "queijo", "quantity": 30, "unit": "g"})
    asyncio.run(server.deduct_stock("burger", 1, order_code="o-1"))

    status, body = call("GET", "/api/stock/deduction-failures", token=tok())
    assert status == 200 and len(body) == 1
    f = body[0]
    assert f["kind_label"] == "Insumo excluído" and f["occurrences"] == 1
    assert f["last_order"]["order_number"] == 42 and f["last_order"]["table_number"] == 7

    status, _ = call("POST", f"/api/stock/deduction-failures/{f['id']}/resolve", token=tok())
    assert status == 200
    doc = failures(db)[0]
    assert doc["resolved"] is True and doc["resolved_by"]["id"] == "u-admin"
    assert call("GET", "/api/stock/deduction-failures", token=tok())[1] == []
    assert len(call("GET", "/api/stock/deduction-failures?include_resolved=true", token=tok())[1]) == 1
    assert call("POST", f"/api/stock/deduction-failures/{f['id']}/resolve", token=tok())[0] == 404

    # Depois de resolvido, nova ocorrência abre um grupo novo.
    asyncio.run(server.deduct_stock("burger", 1, order_code="o-2"))
    assert len([d for d in failures(db) if not d["resolved"]]) == 1


@pytest.mark.parametrize("role", ["cashier", "waiter", "kitchen", "bar"])
def test_failures_panel_admin_only(db, role):
    assert call("GET", "/api/stock/deduction-failures", token=tok(role))[0] == 403
    assert call("POST", "/api/stock/deduction-failures/x/resolve", token=tok(role))[0] == 403


def test_stock_unit_ml(db):
    assert cmv.to_stock_qty(1, "L", "ml") == 1000
    assert cmv.to_stock_qty(300, "ml", "ml") == 300
    assert cmv.compatible_units("ml") == ["ml", "L"]
    status, body = call("POST", "/api/stock", token=tok(), body={"name": "Xarope", "quantity": 500, "unit": "ml",
                                                                 "unit_cost": 0.05})
    assert status == 200 and body["unit"] == "ml"
