"""Fase 1.3: Nº do pedido no Gestor por dia de operação (order_numbers.py).

Teste OFFLINE (banco falso em memória, sem servidor e sem rede).
Rodar: cd backend && python -m pytest tests/test_numero_pedido.py
"""
import asyncio
from datetime import datetime

import pytest

import order_numbers
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

SP = order_numbers.SAO_PAULO
# PR 3: Configurações, entrega, bot e cadastro de mesas são do superadmin.
ADMIN = {"id": "u-admin", "name": "Admin", "email": "admin@x", "role": "superadmin", "is_active": True}
CAIXA = {"id": "u-caixa", "name": "Caixa", "email": "caixa@x", "role": "cashier", "is_active": True}
GARCOM = {"id": "u-garcom", "name": "Garçom", "email": "g@x", "role": "waiter", "is_active": True}


def sp(*args):
    return datetime(*args, tzinfo=SP)


# ---------- dia de operação ----------

@pytest.mark.parametrize("instante, dia", [
    (sp(2026, 12, 5, 4, 59), "2026-12-04"),   # madrugada: ainda é a noite anterior
    (sp(2026, 12, 5, 5, 0), "2026-12-05"),    # virada às 05:00
    (sp(2026, 12, 6, 0, 40), "2026-12-05"),   # loja aberta depois da meia-noite
    (sp(2026, 12, 5, 23, 59), "2026-12-05"),
    (sp(2027, 1, 1, 1, 30), "2026-12-31"),    # virada de ano
])
def test_dia_de_operacao_vira_as_5h(instante, dia):
    assert order_numbers.business_date(instante) == dia


def test_dia_de_operacao_com_outro_horario_e_em_utc():
    assert order_numbers.business_date(sp(2026, 12, 5, 2, 0), start_hour=0) == "2026-12-05"
    assert order_numbers.business_date(sp(2026, 12, 5, 6, 59), start_hour=7) == "2026-12-04"
    # 07:30 UTC = 04:30 em São Paulo: ainda o dia anterior
    assert order_numbers.business_date(datetime(2026, 12, 5, 7, 30)) == "2026-12-04"


@pytest.mark.parametrize("valor, esperado", [
    (5, 5), (0, 0), (23, 23), ("6", 6), (5.0, 5), (24, None), (-1, None), (5.5, None),
    ("x", None), (None, None), (True, None),
])
def test_hora_de_virada_valida(valor, esperado):
    assert order_numbers.valid_start_hour(valor) == esperado


# ---------- contador ----------

def test_numeracao_por_dia_e_virada_as_5h():
    db = FakeDB()
    run = asyncio.run
    noite = [run(order_numbers.assign(db, sp(2026, 12, 5, h, m))) for h, m in ((19, 0), (23, 50))]
    madrugada = run(order_numbers.assign(db, sp(2026, 12, 6, 0, 40)))
    manha = run(order_numbers.assign(db, sp(2026, 12, 6, 5, 0)))
    assert [n["order_number"] for n in noite] == [1, 2]
    assert madrugada == {"order_number": 3, "business_date": "2026-12-05"}
    assert manha == {"order_number": 1, "business_date": "2026-12-06"}


def test_virada_configuravel_nas_configuracoes():
    db = FakeDB()
    db.settings.docs.append({"_id": "operations", "business_day_start_hour": 3})
    assert asyncio.run(order_numbers.assign(db, sp(2026, 12, 6, 3, 30)))["business_date"] == "2026-12-06"
    db.settings.docs[0]["business_day_start_hour"] = "lixo"  # inválido: volta ao padrão (5)
    assert asyncio.run(order_numbers.assign(db, sp(2026, 12, 6, 3, 30)))["business_date"] == "2026-12-05"


def test_pedidos_simultaneos_nunca_repetem_numero():
    db = FakeDB()
    agora = sp(2026, 12, 5, 20, 0)

    async def vinte():
        return await asyncio.gather(*[order_numbers.assign(db, agora) for _ in range(20)])
    numeros = [n["order_number"] for n in asyncio.run(vinte())]
    assert sorted(numeros) == list(range(1, 21))


# ---------- todo pedido criado recebe número ----------

@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA), dict(GARCOM)]
    fake.products.docs += [
        {"id": "p-burger", "name": "X-Burger", "price": 30.0, "category_id": "c1", "type": "food", "is_available": True},
    ]
    fake.tables.docs += [{"id": "t-1", "number": 5, "status": "available"},
                         {"id": "t-2", "number": 6, "status": "available"}]
    fake.physical_tabs.docs.append({"number": 210, "active_order_id": None, "table_id": None})

    async def noop(*a, **k):
        return None

    async def no_tables():
        return []

    async def code():
        return "EM-0001"
    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server, "validate_stock", noop)
    monkeypatch.setattr(server, "get_tables", no_tables)
    monkeypatch.setattr(server, "generate_order_code", code)
    monkeypatch.setattr(server.sio, "emit", noop)
    return fake


ITEM = {"product_id": "p-burger", "product_name": "X-Burger", "quantity": 1, "unit_price": 30.0, "type": "food"}


def as_(user, method, path, body=None):
    return call(method, path, token=token_for(user["id"]), body=body)


def test_todos_os_tipos_de_pedido_recebem_numero(db):
    # mesa (POST /orders)
    s, mesa = as_(GARCOM, "POST", "/api/orders", {"table_id": "t-1", "table_number": 5, "items": [ITEM]})
    assert s == 200, mesa
    # comanda física aberta na mesa
    s, comanda = as_(GARCOM, "POST", "/api/tables/t-2/tabs", {"tab_number": 210})
    assert s == 200, comanda
    # online lançado no caixa (iFood/99/balcão)
    s, online = as_(CAIXA, "POST", "/api/orders/online", {
        "platform": "other", "external_order_number": "B1", "delivery_type": "pickup", "items": [ITEM]})
    assert s == 200, online
    # site
    s, site = call("POST", "/api/public/pedido", body={
        "customer_name": "Cliente", "customer_phone": "16999999999", "delivery_type": "retirada",
        "payment_method": "pix", "items": [{"product_id": "p-burger", "name": "x", "price": 1, "quantity": 1}]})
    assert s == 200, site

    gravados = db.orders.docs
    assert len(gravados) == 4
    assert all(isinstance(o.get("order_number"), int) and o.get("business_date") for o in gravados)
    assert sorted(o["order_number"] for o in gravados) == [1, 2, 3, 4]
    site_doc = next(o for o in gravados if o.get("origin") == "web")
    assert site_doc["order_code"] == "EM-0001"  # o código do site continua
    # A resposta e o pedido aberto levam o número (a tela não precisa pedir de novo).
    assert mesa["order_number"] and online["order_number"]
    s, abertos = as_(GARCOM, "GET", "/api/orders/open")
    assert all(o.get("order_number") for o in abertos)


def test_itens_novos_na_mesma_comanda_nao_trocam_o_numero(db):
    _, primeiro = as_(GARCOM, "POST", "/api/orders", {"table_id": "t-1", "table_number": 5, "items": [ITEM]})
    _, depois = as_(GARCOM, "POST", "/api/orders", {"table_id": "t-1", "table_number": 5, "items": [ITEM]})
    assert len(db.orders.docs) == 1
    assert depois["order_number"] == primeiro["order_number"] == 1


# ---------- configuração da virada ----------

def test_salvar_horario_da_virada(db):
    s, _ = as_(ADMIN, "PUT", "/api/settings", {"operations": {"business_day_start_hour": "4"}})
    assert s == 200
    ops = next(d for d in db.settings.docs if d["_id"] == "operations")
    assert ops["business_day_start_hour"] == 4


def test_horario_invalido_nao_salva_nada(db):
    s, body = as_(ADMIN, "PUT", "/api/settings", {"restaurant": {"name": "Novo"},
                                                  "operations": {"business_day_start_hour": 25}})
    assert s == 400 and "0 a 23" in body["detail"]
    assert db.settings.docs == []  # nem o bloco do restaurante foi gravado
