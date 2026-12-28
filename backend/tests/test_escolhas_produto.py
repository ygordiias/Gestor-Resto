"""Adicionais e escolhas do produto (product_options.py) no cadastro, no site e no estoque.

Combo do EMAÚS: cada hambúrguer com "Como você quer?" (só o lanche / + batata / + batata + refri);
o refrigerante é escolhido entre os do estoque (sem saldo não aparece).
Teste OFFLINE (banco falso em memória). Sem horário configurado, a loja conta como aberta.
Rodar: cd backend && python -m pytest tests/test_escolhas_produto.py
"""
from datetime import datetime

import pytest

import promotions
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

ADMIN = {"id": "u-admin", "name": "Admin Bia", "email": "admin@x", "role": "admin", "is_active": True}
CAIXA = {"id": "u-caixa", "name": "Caixa Ana", "email": "caixa@x", "role": "cashier", "is_active": True}
COZINHA = {"id": "u-coz", "name": "Cozinha Zé", "email": "coz@x", "role": "kitchen", "is_active": True}
IP = {"x-forwarded-for": "203.0.113.30"}

GRUPOS = [
    {"id": "g-como", "name": "Como você quer?", "required": True, "max": 1, "options": [
        {"id": "o-so", "name": "Só o lanche", "price": 0},
        {"id": "o-bat", "name": "+ batata", "price": 8, "product_id": "p-bat"},
        {"id": "o-combo", "name": "+ batata + refri", "price": "14,00", "product_id": "p-bat"},
    ]},
    {"id": "g-refri", "name": "Refrigerante", "required": True, "max": 1, "show_if": "o-combo", "options": [
        {"id": "o-coca", "name": "Coca-Cola lata", "price": 0, "product_id": "p-coca"},
        {"id": "o-guara", "name": "Guaraná lata", "price": 0, "product_id": "p-guara"},
    ]},
    {"id": "g-add", "name": "Adicionais", "required": False, "max": 2, "options": [
        {"id": "o-bacon", "name": "Bacon", "price": 4},
        {"id": "o-cheddar", "name": "Cheddar", "price": 3},
        {"id": "o-ovo", "name": "Ovo", "price": 2.5},
    ]},
]


def produto(pid, name, price, ptype="food", **extra):
    return {"id": pid, "name": name, "price": price, "type": ptype, "category_id": "c1",
            "is_available": True, **extra}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA), dict(COZINHA)]
    fake.categories.docs.append({"id": "c1", "name": "Lanches", "type": "food"})
    fake.products.docs += [
        produto("p-amos", "Amós", 30.0),
        produto("p-bat", "Batata individual", 12.0),
        produto("p-coca", "Coca-Cola lata", 7.0, "drink"),
        produto("p-guara", "Guaraná lata", 7.0, "drink"),
    ]
    fake.stock.docs += [
        {"id": "s-bat", "product_id": "p-bat", "quantity": 20, "unit": "un", "min_quantity": 0},
        {"id": "s-coca", "product_id": "p-coca", "quantity": 10, "unit": "un", "min_quantity": 0},
        {"id": "s-guara", "product_id": "p-guara", "quantity": 0, "unit": "un", "min_quantity": 0},
    ]

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    return fake


def as_(user, method, path, body=None):
    return call(method, path, token=token_for(user["id"]), body=body)


def salvar_grupos(grupos=GRUPOS, pid="p-amos"):
    return as_(ADMIN, "PUT", f"/api/products/{pid}", {"option_groups": grupos})


def pedido(*itens):
    body = {"customer_name": "Cliente", "customer_phone": "16900000000", "delivery_type": "retirada",
            "payment_method": "pix", "items": list(itens)}
    return call("POST", "/api/public/pedido", body=body, headers=IP)


def amos(choices=None, quantity=1, **extra):
    return {"product_id": "p-amos", "name": "x", "price": 1, "quantity": quantity, "choices": choices, **extra}


def saldo(db, sid):
    return next(s for s in db.stock.docs if s["id"] == sid)["quantity"]


def pedido_salvo(db):
    return db.orders.docs[-1]


# ---------------------------------------------------------------- cadastro
def test_admin_salva_as_escolhas_e_o_preco_com_virgula(db):
    status, body = salvar_grupos()
    assert status == 200, body
    salvo = next(p for p in db.products.docs if p["id"] == "p-amos")["option_groups"]
    assert [g["name"] for g in salvo] == ["Como você quer?", "Refrigerante", "Adicionais"]
    assert salvo[0]["options"][2] == {"id": "o-combo", "name": "+ batata + refri", "price": 14.0,
                                      "product_id": "p-bat"}
    assert salvo[1]["show_if"] == "o-combo"


def test_ids_faltando_sao_gerados(db):
    grupos = [{"name": "Ponto", "required": True, "options": [{"name": "Ao ponto", "price": 0},
                                                               {"name": "Bem passado", "price": 0}]}]
    assert salvar_grupos(grupos)[0] == 200
    g = next(p for p in db.products.docs if p["id"] == "p-amos")["option_groups"][0]
    assert g["id"] and all(o["id"] for o in g["options"]) and g["max"] == 1


def test_so_admin_edita_as_escolhas(db):
    status, _ = as_(CAIXA, "PUT", "/api/products/p-amos", {"option_groups": GRUPOS})
    assert status == 403


@pytest.mark.parametrize("grupos, trecho", [
    ([{"name": "Vazio", "options": []}], "precisa de pelo menos uma opção"),
    ([{"name": "G", "options": [{"name": "A"}]}], "Informe o acréscimo de “A”"),
    ([{"name": "G", "options": [{"name": "A", "price": -1}]}], "entre R$ 0,00"),
    ([{"name": "G", "max": 21, "options": [{"name": "A", "price": 0}]}], "máximo de escolhas vai de 1 a 20"),
    ([{"name": "G", "required": True, "min": 3, "max": 2, "options": [{"name": "A", "price": 0}]}], "mínimo de escolhas"),
    ([{"name": "G", "options": [{"name": "A", "price": 0}, {"name": "a", "price": 1}]}], "Opção repetida"),
    ([{"name": "G", "show_if": "o-x", "options": [{"id": "o-x", "name": "A", "price": 0}]}], "grupo anterior"),
    ([{"name": "", "options": [{"name": "A", "price": 0}]}], "Informe o nome do grupo"),
    ([{"name": "G", "options": [{"name": "A", "price": 0, "product_id": "p-nao-existe"}]}], "não existe mais"),
    ([{"name": "G", "options": [{"name": "A", "price": 0, "product_id": "p-amos"}]}], "próprio produto"),
])
def test_cadastro_recusa_escolha_mal_montada(db, grupos, trecho):
    status, body = salvar_grupos(grupos)
    assert status == 422 and trecho in body["detail"], body


def test_produto_novo_ja_com_escolhas(db):
    body = {**produto("x", "Davi", 28.0), "option_groups": GRUPOS[2:]}
    body.pop("id")
    status, criado = as_(ADMIN, "POST", "/api/products", body)
    assert status == 200 and criado["option_groups"][0]["name"] == "Adicionais"


# ---------------------------------------------------------------- site
def test_cardapio_mostra_so_nome_e_acrescimo_das_opcoes_com_saldo(db):
    salvar_grupos()
    _, body = call("GET", "/api/public/cardapio")
    amos_ = next(p for p in body["products"] if p["id"] == "p-amos")
    refri = amos_["option_groups"][1]
    assert refri == {"id": "g-refri", "name": "Refrigerante", "required": True, "min": 1, "max": 1, "show_if": "o-combo",
                     "options": [{"id": "o-coca", "name": "Coca-Cola lata", "price": 0.0}]}
    texto = str(amos_)
    for interno in ("p-bat", "p-coca", "product_id", "Guaraná"):
        assert interno not in texto
    # Batata e refri ligados como escolha não aparecem sozinhos (site_catalog.py).
    assert not {"p-bat", "p-coca"} & {p["id"] for p in body["products"]}


def test_produto_sem_escolhas_vem_com_a_lista_vazia(db):
    _, body = call("GET", "/api/public/cardapio")
    assert next(p for p in body["products"] if p["id"] == "p-bat")["option_groups"] == []


def test_sem_nenhum_refri_com_saldo_o_combo_com_refri_some(db):
    salvar_grupos()
    next(s for s in db.stock.docs if s["id"] == "s-coca")["quantity"] = 0
    _, body = call("GET", "/api/public/cardapio")
    amos_ = next(p for p in body["products"] if p["id"] == "p-amos")
    assert [o["name"] for o in amos_["option_groups"][0]["options"]] == ["Só o lanche", "+ batata"]
    assert [g["name"] for g in amos_["option_groups"]] == ["Como você quer?", "Adicionais"]


def test_escolha_obrigatoria_sem_opcao_tira_o_produto_do_site(db):
    grupos = [{"name": "Sabor", "required": True, "options": [{"name": "Guaraná", "price": 0, "product_id": "p-guara"}]}]
    salvar_grupos(grupos)
    _, body = call("GET", "/api/public/cardapio")
    assert "p-amos" not in [p["id"] for p in body["products"]]


# ---------------------------------------------------------------- pedido
def test_combo_com_refri_e_adicional_soma_o_preco_do_cadastro(db):
    salvar_grupos()
    status, body = pedido(amos({"g-como": ["o-combo"], "g-refri": ["o-coca"], "g-add": ["o-bacon"]},
                               quantity=2, notes="  sem   cebola "))
    assert status == 200, body
    item = pedido_salvo(db)["items"][0]
    assert item["unit_price"] == 48.0 and body["subtotal"] == 96.0  # 30 + 14 + 4, x2
    assert item["options_total"] == 18.0 and item["notes"] == "sem cebola"
    assert [(o["group_name"], o["name"], o["price"]) for o in item["options"]] == [
        ("Como você quer?", "+ batata + refri", 14.0), ("Refrigerante", "Coca-Cola lata", 0.0), ("Adicionais", "Bacon", 4.0)]


def test_so_o_lanche_custa_o_preco_do_lanche(db):
    salvar_grupos()
    status, body = pedido(amos({"g-como": ["o-so"]}))
    assert status == 200 and body["subtotal"] == 30.0


@pytest.mark.parametrize("choices, trecho", [
    (None, "Escolha uma opção em “Como você quer?” (Amós)"),
    ({"g-como": ["o-combo"]}, "Escolha uma opção em “Refrigerante” (Amós)"),
    ({"g-como": ["o-so"], "g-refri": ["o-coca"]}, "Atualize o cardápio"),
    ({"g-como": ["o-so", "o-bat"]}, "no máximo 1"),
    ({"g-como": ["o-so"], "g-add": ["o-bacon", "o-cheddar", "o-ovo"]}, "no máximo 2 em “Adicionais”"),
    ({"g-como": ["o-combo"], "g-refri": ["o-guara"]}, "Guaraná lata acabou"),
    ({"g-como": ["o-inventada"]}, "Atualize o cardápio"),
    ({"g-inventado": ["o-so"]}, "Atualize o cardápio"),
    ({"g-como": ["o-so", "o-so"]}, "Escolha inválida"),
])
def test_pedido_recusa_escolha_invalida(db, choices, trecho):
    salvar_grupos()
    status, body = pedido(amos(choices))
    assert status == 400 and trecho in body["detail"], body
    assert db.orders.docs == []


def test_observacao_longa_e_recusada(db):
    status, body = pedido({**amos(), "notes": "x" * 141})
    assert status == 400 and "até 140" in body["detail"]


def test_promocao_vale_para_o_lanche_e_o_acrescimo_soma_por_cima(db, monkeypatch):
    monkeypatch.setattr(promotions, "now_local", lambda: datetime(2026, 11, 24, 20, 0, tzinfo=promotions.LOCAL_TZ))
    salvar_grupos()
    status, promo = as_(ADMIN, "POST", "/api/promotions", {
        "name": "Amós 10%", "discount_type": "percent", "discount_value": 10,
        "category_ids": [], "product_ids": ["p-amos"], "start_date": "2026-11-01", "end_date": "2026-11-30",
        "weekdays": [2], "start_time": "19:00", "end_time": "21:00", "channels": ["cardapio"]})
    assert status == 201, promo
    status, body = pedido(amos({"g-como": ["o-bat"]}))
    assert status == 200, body
    item = pedido_salvo(db)["items"][0]
    # 30 - 10% = 27, + 8 da batata = 35; preço cheio 38: o desconto continua R$ 3.
    assert (item["unit_price"], item["promo_price"], item["promo_original_price"]) == (35.0, 35.0, 38.0)
    assert body["subtotal"] == 35.0


def test_acompanhar_mostra_as_escolhas(db):
    salvar_grupos()
    _, criado = pedido(amos({"g-como": ["o-combo"], "g-refri": ["o-coca"]}))
    _, body = call("GET", f"/api/public/pedido/{criado['tracking_token']}", headers=IP)
    assert body["items"][0]["options"] == ["+ batata + refri", "Coca-Cola lata"]


# ---------------------------------------------------------------- estoque
def test_entregue_na_cozinha_baixa_a_batata_e_o_refri_escolhido(db):
    salvar_grupos()
    pedido(amos({"g-como": ["o-combo"], "g-refri": ["o-coca"]}, quantity=2))
    order = pedido_salvo(db)
    status, body = as_(COZINHA, "PUT", f"/api/orders/{order['id']}/item/{order['items'][0]['id']}/status",
                       {"status": "delivered"})
    assert status == 200, body
    assert (saldo(db, "s-bat"), saldo(db, "s-coca"), saldo(db, "s-guara")) == (18, 8, 0)


def test_item_sem_escolhas_baixa_como_antes(db):
    # No bar; a lata que sai pelo caixa baixa no fechamento (test_bebidas_caixa.py).
    next(p for p in db.products.docs if p["id"] == "p-coca")["site_drink_by"] = "bar"
    pedido({"product_id": "p-coca", "name": "x", "price": 0, "quantity": 3})
    order = pedido_salvo(db)
    as_(COZINHA, "PUT", f"/api/orders/{order['id']}/item/{order['items'][0]['id']}/status", {"status": "delivered"})
    assert (saldo(db, "s-coca"), saldo(db, "s-bat")) == (7, 20)


def test_cancelar_item_devolve_a_batata_e_o_refri(db):
    salvar_grupos()
    db.users.docs[0]["password"] = server.get_password_hash("senha-do-admin")
    pedido(amos({"g-como": ["o-combo"], "g-refri": ["o-coca"]}))
    order = pedido_salvo(db)
    item_id = order["items"][0]["id"]
    as_(COZINHA, "PUT", f"/api/orders/{order['id']}/item/{item_id}/status", {"status": "delivered"})
    assert (saldo(db, "s-bat"), saldo(db, "s-coca")) == (19, 9)
    status, body = as_(CAIXA, "PATCH", f"/api/orders/{order['id']}/item/{item_id}/cancel", {
        "admin_email": "admin@x", "admin_password": "senha-do-admin", "reason": "teste", "restore_stock": True, "quantity": 1})
    assert status == 200, body
    assert (saldo(db, "s-bat"), saldo(db, "s-coca")) == (20, 10)
