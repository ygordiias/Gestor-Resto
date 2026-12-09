"""CMV de insumos comprados por peso/volume: custo pela unidade de compra,
estoque próprio em kg/L não vale como custo da venda nem baixa, alerta de custo
maior que o preço (casos A, B e C) e iFood/99 com a mesma regra do relatório.

Teste OFFLINE. Rodar: cd backend && python -m pytest tests/test_cmv_custo_por_peso.py
"""
import asyncio

import pytest

import cmv
import nostfood_integration as nostfood
from _offline_app import call, server
from test_cmv_custo_exclusao import db, product, qty, recipe, report, stock, tok  # noqa: F401


# ------------------------------------------------------------------ custo pela compra (puro)
@pytest.mark.parametrize("stock_unit,pu,price,size,punit,expected", [
    ("gram", "kg", 30, None, None, 0.03),        # mussarela R$ 30/kg, estoque em g
    ("kg", "kg", 70, None, None, 70.0),          # contra filé, estoque em kg
    ("ml", "L", 12, None, None, 0.012),
    ("liter", "L", 12, None, None, 12.0),
    ("unit", "un", 4.2, None, None, 4.2),        # carne 150 g comprada por unidade
    ("unit", "pacote", 30, 12, "un", 2.5),       # pacote com 12 un
    ("gram", "pacote", 20, 500, "g", 0.04),      # pacote de 500 g
    ("gram", "pacote", 60.72, "2,024", "kg", 0.03),  # 2,024 kg (vírgula)
    ("kg", "pacote", 60.72, 2.024, "kg", 30.0),
    ("ml", "pacote", 9, 1, "L", 0.009),
    ("unit", "un", "4,20", None, None, 4.2),
    ("gram", "kg", 0, None, None, 0.0),
])
def test_unit_cost_from_purchase(stock_unit, pu, price, size, punit, expected):
    assert cmv.unit_cost_from_purchase(stock_unit, pu, price, size, punit) == pytest.approx(expected)


@pytest.mark.parametrize("stock_unit,pu,price,size,punit", [
    ("liter", "kg", 30, None, None),     # kg num insumo em litro
    ("unit", "kg", 30, None, None),
    ("gram", "un", 3, None, None),
    ("gram", "pacote", 20, 500, "ml"),   # pacote em ml num insumo em g
    ("unit", "pacote", 20, 500, "g"),
    ("gram", "pacote", 20, 0, "g"),
    ("gram", "pacote", 20, None, "g"),
    ("gram", "pacote", 20, 500, None),
    ("gram", "caixa", 20, None, None),
    ("gram", "kg", None, None, None),
    ("gram", "kg", -1, None, None),
    ("xx", "kg", 1, None, None),
])
def test_unit_cost_from_purchase_errors(stock_unit, pu, price, size, punit):
    with pytest.raises((cmv.UnitError, ValueError)):
        cmv.unit_cost_from_purchase(stock_unit, pu, price, size, punit)


def test_parse_number():
    assert cmv.parse_number("2,024") == 2.024
    assert cmv.parse_number("1.234,5") == 1234.5
    assert cmv.parse_number("2.5") == 2.5
    assert cmv.parse_number(3) == 3.0
    assert cmv.parse_number("") is None and cmv.parse_number(None) is None


# ------------------------------------------------------------------ cadastro do insumo
def _stock_body(**kw):
    body = {"name": "Mussarela", "quantity": 5000, "unit": "gram", "min_quantity": 0,
            "max_quantity": 10000, "stock_type": "raw_material", "unit_cost": 0}
    body.update(kw)
    return body


def test_create_stock_with_purchase_calculates_unit_cost(db):
    status, body = call("POST", "/api/stock", token=tok(), body=_stock_body(purchase_unit="kg", purchase_price=30))
    assert status == 200, body
    assert body["unit_cost"] == pytest.approx(0.03) and body["purchase_unit"] == "kg"
    assert body["purchase_price"] == 30 and body["pack_size"] is None


def test_create_stock_with_package(db):
    status, body = call("POST", "/api/stock", token=tok(), body=_stock_body(
        name="Pão", unit="unit", purchase_unit="pacote", purchase_price=30, pack_size=12, pack_unit="un"))
    assert status == 200 and body["unit_cost"] == pytest.approx(2.5) and body["pack_unit"] == "un"


def test_create_stock_incompatible_purchase_is_422(db):
    status, body = call("POST", "/api/stock", token=tok(), body=_stock_body(purchase_unit="L", purchase_price=10))
    assert status == 422 and "Compra do insumo" in body["detail"]
    assert db.stock.docs == []


def test_create_stock_without_purchase_keeps_typed_cost(db):
    status, body = call("POST", "/api/stock", token=tok(), body=_stock_body(unit="unit", unit_cost=4.2))
    assert status == 200 and body["unit_cost"] == 4.2 and body["purchase_unit"] is None


def test_update_purchase_price_recalculates_and_reports_usage(db):
    s = stock(db, "muss", "gram", 0.03, name="Mussarela", purchase_unit="kg", purchase_price=30)
    product(db, "x-muss", 6.0)
    recipe(db, "x-muss", {"stock_item_id": "muss", "quantity": 80, "unit": "g"})
    assert report()["x-muss"]["cost"] == pytest.approx(2.4)

    status, body = call("PUT", "/api/stock/muss", token=tok(), body={"purchase_price": 45})
    assert status == 200, body
    assert s["unit_cost"] == pytest.approx(0.045) and body["unit_cost"] == pytest.approx(0.045)
    assert [p["id"] for p in body["usage"]["recipe_products"]] == ["x-muss"]
    assert report()["x-muss"]["cost"] == pytest.approx(3.6)  # recalculado sem gravar nada no produto


def test_update_stock_unit_recalculates_from_purchase(db):
    s = stock(db, "muss", "gram", 0.03, purchase_unit="kg", purchase_price=30)
    assert call("PUT", "/api/stock/muss", token=tok(), body={"unit": "kg"})[0] == 200
    assert s["unit_cost"] == pytest.approx(30.0)


def test_update_clearing_purchase_keeps_manual_cost(db):
    s = stock(db, "muss", "gram", 0.03, purchase_unit="kg", purchase_price=30)
    status, _ = call("PUT", "/api/stock/muss", token=tok(), body={"purchase_unit": None, "unit_cost": 0.05})
    assert status == 200 and s["purchase_unit"] is None and s["purchase_price"] is None
    assert s["unit_cost"] == 0.05


def test_update_old_item_without_purchase_is_unchanged(db):
    s = stock(db, "carne150", "unit", 4.2, name="Carne 150g")
    assert call("PUT", "/api/stock/carne150", token=tok(), body={"quantity": 50})[0] == 200
    assert s["unit_cost"] == 4.2 and "purchase_unit" not in s


def test_update_bad_purchase_is_422_and_writes_nothing(db):
    s = stock(db, "muss", "gram", 0.03, purchase_unit="kg", purchase_price=30)
    status, _ = call("PUT", "/api/stock/muss", token=tok(), body={"purchase_unit": "un", "purchase_price": 3})
    assert status == 422 and s["purchase_unit"] == "kg" and s["unit_cost"] == 0.03


def test_update_missing_stock_is_404(db):
    assert call("PUT", "/api/stock/nao-existe", token=tok(), body={"quantity": 1})[0] == 404


# ------------------------------------------------------------------ origem do custo e alertas
def test_bulk_own_stock_is_not_the_sale_cost_case_a(db):
    stock(db, "muss", "kg", 30.0, name="Mussarela", product_id="acr-muss")
    product(db, "acr-muss", 5.0, name="Acréscimo mussarela")
    row = report()["acr-muss"]
    assert row["cost"] is None and row["cost_source"] is None and row["cost_kind"] is None
    assert row["cost_alert"]["case"] == "A"
    assert "Mussarela" in row["cost_alert"]["message"] and "Informe a porção na receita" in row["cost_alert"]["message"]
    assert row["own_stock_id"] == "muss" and row["own_stock_unit"] == "kg"


def test_case_a_with_manual_cost_uses_manual_but_keeps_alert(db):
    stock(db, "muss", "kg", 30.0, name="Mussarela", product_id="acr-muss")
    product(db, "acr-muss", 5.0, cost=2.4)
    row = report()["acr-muss"]
    assert row["cost"] == 2.4 and row["cost_kind"] == "manual" and row["cost_alert"]["case"] == "A"


def test_unit_own_stock_still_counts(db):
    stock(db, "coca-est", "unit", 3.5, product_id="coca")
    product(db, "coca", 8.0, category="cat-bebida")
    row = report()["coca"]
    assert row["cost"] == 3.5 and row["cost_kind"] == "calculado" and row["cost_alert"] is None


def test_case_b_manual_cost_per_kg(db):
    product(db, "acr-bacon", 6.0, cost=45.0)
    row = report()["acr-bacon"]
    assert row["cost_kind"] == "manual" and row["cost_alert"]["case"] == "B"
    assert "verifique se o custo foi cadastrado por kg" in row["cost_alert"]["message"]


def test_case_c_recipe_line_without_unit(db):
    stock(db, "contra", "kg", 70.0, name="Contra filé")
    product(db, "acr-contra", 15.0)
    recipe(db, "acr-contra", {"stock_item_id": "contra", "quantity": 100})  # 100 vira 100 kg
    row = report()["acr-contra"]
    assert row["cost_kind"] == "calculado" and row["cost_alert"]["case"] == "C"
    assert "Contra filé 100" in row["cost_alert"]["message"]


def test_general_alert_and_no_alert(db):
    stock(db, "muss", "unit", 30.0, name="Mussarela (fatia?)")
    product(db, "acr", 5.0)
    recipe(db, "acr", {"stock_item_id": "muss", "quantity": 1, "unit": "un"})
    row = report()["acr"]
    assert row["cost_alert"]["case"] == "geral"
    assert "verifique se o custo foi cadastrado por kg" in row["cost_alert"]["message"]

    stock(db, "muss-g", "gram", 0.03, name="Mussarela")
    product(db, "acr-ok", 5.0)
    recipe(db, "acr-ok", {"stock_item_id": "muss-g", "quantity": 80, "unit": "g"})
    row = report()["acr-ok"]
    assert row["cost"] == pytest.approx(2.4) and row["cost_alert"] is None and row["cost_kind"] == "calculado"


def test_manual_cost_below_price_has_no_alert(db):
    product(db, "carne", 12.0, cost=4.2, name="Carne 150g")
    row = report()["carne"]
    assert row["cost"] == 4.2 and row["cost_kind"] == "manual" and row["cost_alert"] is None


def test_product_cmv_endpoint_has_alert(db):
    stock(db, "muss", "kg", 30.0, name="Mussarela", product_id="acr-muss")
    product(db, "acr-muss", 5.0)
    status, body = call("GET", "/api/products/acr-muss/cmv", token=tok())
    assert status == 200 and body["cost_alert"]["case"] == "A" and "Mussarela" in body["cost_alert"]["message"]


# ------------------------------------------------------------------ baixa e devolução
def test_bulk_own_stock_is_not_deducted_and_failure_is_recorded(db):
    stock(db, "muss", "kg", 30.0, name="Mussarela", product_id="acr-muss", quantity=5.0)
    product(db, "acr-muss", 5.0)
    asyncio.run(server.deduct_stock("acr-muss", 2, order_code="o1"))
    asyncio.run(server.deduct_stock("acr-muss", 1, order_code="o2"))
    assert qty(db, "muss") == 5.0
    (f,) = db.stock_deduction_failures.docs
    assert f["kind"] == "porcao_nao_informada" and f["occurrences"] == 2 and f["resolved"] is False
    assert "informe a porção na receita" in f["detail"] and f["last_orders"] == ["o2", "o1"]
    assert server.FAILURE_KINDS["porcao_nao_informada"] == "Porção não informada"


def test_bulk_own_stock_is_not_restored(db):
    stock(db, "muss", "gram", 0.03, name="Mussarela", product_id="acr-muss", quantity=5000.0)
    product(db, "acr-muss", 5.0)
    asyncio.run(server.restore_stock("acr-muss", 1, order_code="o1"))
    assert qty(db, "muss") == 5000.0
    assert db.stock_deduction_failures.docs[0]["operation"] == "devolucao"


def test_unit_own_stock_still_deducts(db):
    stock(db, "coca-est", "unit", 3.5, product_id="coca", quantity=10.0)
    product(db, "coca", 8.0)
    asyncio.run(server.deduct_stock("coca", 2))
    assert qty(db, "coca-est") == 8.0 and db.stock_deduction_failures.docs == []


def test_validate_stock_warns_missing_portion(db):
    stock(db, "muss", "kg", 30.0, name="Mussarela", product_id="acr-muss", quantity=0.0)
    product(db, "acr-muss", 5.0)
    warnings = asyncio.run(server.validate_stock(
        [{"product_id": "acr-muss", "quantity": 3, "product_name": "Acréscimo mussarela"}]))
    assert warnings == ["Acréscimo mussarela: informe a porção na receita (não baixa do estoque)"]


def test_creating_recipe_resolves_failure_and_starts_deducting(db):
    stock(db, "muss", "kg", 30.0, name="Mussarela", product_id="acr-muss", quantity=5.0)
    product(db, "acr-muss", 5.0)
    asyncio.run(server.deduct_stock("acr-muss", 1, order_code="o1"))
    status, body = call("POST", "/api/recipes", token=tok(), body={
        "product_id": "acr-muss", "ingredients": [{"stock_item_id": "muss", "quantity": 80, "unit": "g"}]})
    assert status == 200, body
    f = db.stock_deduction_failures.docs[0]
    assert f["resolved"] is True and f["resolved_note"] == "receita criada"
    asyncio.run(server.deduct_stock("acr-muss", 2, order_code="o2"))
    assert qty(db, "muss") == pytest.approx(5.0 - 0.16)
    row = report()["acr-muss"]
    assert row["cost"] == pytest.approx(2.4) and row["cost_alert"] is None


# ------------------------------------------------------------------ iFood / 99: mesma regra
def _cost(item):
    return asyncio.run(nostfood._item_unit_cost(item))


def test_marketplace_cost_uses_same_rule(db, monkeypatch):
    monkeypatch.setattr(nostfood, "S", server)
    stock(db, "coca-est", "unit", 3.5, product_id="coca")
    product(db, "coca", 8.0, cost=1.0)
    stock(db, "muss", "kg", 30.0, product_id="acr-muss")
    product(db, "acr-muss", 5.0)
    stock(db, "carne", "kg", 40.0)
    product(db, "burger", 30.0, cost=99)
    recipe(db, "burger", {"stock_item_id": "carne", "quantity": 150, "unit": "g"})
    product(db, "porcao", 40.0, cost=12.0)
    product(db, "agua", 5.0)

    assert _cost({"product_id": "coca"}) == (3.5, "estoque")  # antes: custo manual 1,00
    assert _cost({"product_id": "acr-muss"}) == (0.0, "sem_custo")  # antes ignorava; agora não usa R$ 30/kg
    assert _cost({"product_id": "burger"}) == (pytest.approx(6.0), "ficha_tecnica")
    assert _cost({"product_id": "porcao"}) == (12.0, "custo_produto")
    assert _cost({"product_id": "agua"}) == (0.0, "sem_custo")
    assert _cost({"product_id": "x", "unlinked": True}) == (0.0, "sem_ligacao")
