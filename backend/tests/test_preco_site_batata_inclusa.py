"""Preço do pedido direto (site/WhatsApp) e acompanhamento incluso (batata 100 g).

- Produto com "Preço no site": o site e o pedido do site usam esse preço; salão e caixa, o normal.
- "Acompanha no site": cada lanche do pedido direto leva a batata 100 g a R$ 0,00,
  com baixa no estoque e visível na cozinha. Nunca nos pedidos do salão.
- CMV: o canal Web/WhatsApp usa o preço do site e soma o custo da batata inclusa.
Teste OFFLINE (banco falso em memória). Sem horário configurado, a loja conta como aberta.
Rodar: cd backend && python -m pytest tests/test_preco_site_batata_inclusa.py
"""
import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

ADMIN = {"id": "u-admin", "name": "Admin Bia", "email": "admin@x", "role": "admin", "is_active": True}
CAIXA = {"id": "u-caixa", "name": "Caixa Ana", "email": "caixa@x", "role": "cashier", "is_active": True}
COZINHA = {"id": "u-coz", "name": "Cozinha Zé", "email": "coz@x", "role": "kitchen", "is_active": True}
IP = {"x-forwarded-for": "203.0.113.40"}

BEBER = [{"id": "g-beb", "name": "Quer bebida?", "required": False, "max": 1, "options": [
    {"id": "o-coca", "name": "Coca-Cola lata", "price": "6,00", "product_id": "p-coca"}]}]


def produto(pid, name, price, ptype="food", **extra):
    return {"id": pid, "name": name, "price": price, "type": ptype, "category_id": "c1", "is_available": True, **extra}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA), dict(COZINHA)]
    fake.categories.docs.append({"id": "c1", "name": "Lanches", "type": "food"})
    fake.products.docs += [
        produto("p-amos", "Amós", 30.0, cost=12.0),
        produto("p-b100", "Batata 100 g", 6.0, cost=1.5),
        produto("p-coca", "Coca-Cola lata", 7.0, "drink"),
    ]
    fake.stock.docs += [
        {"id": "s-b100", "product_id": "p-b100", "quantity": 50, "unit": "un", "min_quantity": 0},
        {"id": "s-coca", "product_id": "p-coca", "quantity": 10, "unit": "un", "min_quantity": 0},
    ]

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    return fake


def as_(user, method, path, body=None):
    return call(method, path, token=token_for(user["id"]), body=body)


def editar(body, pid="p-amos"):
    return as_(ADMIN, "PUT", f"/api/products/{pid}", body)


def doc(db, pid):
    return next(p for p in db.products.docs if p["id"] == pid)


def pedido(*itens):
    body = {"customer_name": "Cliente", "customer_phone": "16900000000", "delivery_type": "retirada",
            "payment_method": "pix", "items": list(itens)}
    return call("POST", "/api/public/pedido", body=body, headers=IP)


def amos(quantity=1, choices=None):
    return {"product_id": "p-amos", "name": "x", "price": 1, "quantity": quantity, "choices": choices}


def saldo(db, sid):
    return next(s for s in db.stock.docs if s["id"] == sid)["quantity"]


def site_config(db):
    assert editar({"site_price": "38,00", "site_side_product_id": "p-b100", "option_groups": BEBER})[0] == 200


# ---------------------------------------------------------------- cadastro
def test_admin_salva_preco_no_site_e_acompanhamento(db):
    status, body = editar({"site_price": "38,5", "site_side_product_id": "p-b100"})
    assert status == 200, body
    assert (doc(db, "p-amos")["site_price"], doc(db, "p-amos")["site_side_product_id"]) == (38.5, "p-b100")
    # Vazio volta ao preço do salão e tira o acompanhamento.
    assert editar({"site_price": "", "site_side_product_id": ""})[0] == 200
    assert (doc(db, "p-amos")["site_price"], doc(db, "p-amos")["site_side_product_id"]) == (None, None)


@pytest.mark.parametrize("body, trecho", [
    ({"site_price": "abc"}, "Preço no site inválido"),
    ({"site_price": 0}, "maior que zero"),
    ({"site_side_product_id": "p-amos"}, "acompanhar ele mesmo"),
    ({"site_side_product_id": "p-nao-existe"}, "não existe mais"),
])
def test_cadastro_recusa_valor_invalido(db, body, trecho):
    status, resp = editar(body)
    assert status == 422 and trecho in resp["detail"]


def test_produto_novo_com_preco_no_site(db):
    body = {**produto("x", "Davi", 28.0), "site_price": 33.0, "site_side_product_id": "p-b100"}
    body.pop("id")
    status, criado = as_(ADMIN, "POST", "/api/products", body)
    assert status == 200 and criado["site_price"] == 33.0 and criado["site_side_product_id"] == "p-b100"


def test_so_admin_muda_o_preco_no_site(db):
    assert as_(CAIXA, "PUT", "/api/products/p-amos", {"site_price": 1})[0] == 403


# ---------------------------------------------------------------- site
def test_cardapio_do_site_mostra_o_preco_do_site_e_a_batata(db):
    site_config(db)
    db.products.docs.append(produto("p-agua", "Água", 7.0, "drink"))
    _, body = call("GET", "/api/public/cardapio")
    amos_ = next(p for p in body["products"] if p["id"] == "p-amos")
    assert amos_["price"] == 38.0 and amos_["accompaniment"] == "batata 100 g"
    assert "p-b100" not in str(amos_) and "site_price" not in amos_
    agua = next(p for p in body["products"] if p["id"] == "p-agua")
    assert agua["price"] == 7.0 and agua["accompaniment"] is None  # sem preço do site: o do salão


def test_pedido_do_site_cobra_o_preco_do_site_e_leva_a_batata_a_zero(db):
    site_config(db)
    status, body = pedido(amos(quantity=2, choices={"g-beb": ["o-coca"]}))
    assert status == 200, body
    item = db.orders.docs[-1]["items"][0]
    assert item["unit_price"] == 44.0 and body["subtotal"] == 88.0  # (38 + 6 da Coca) x 2
    assert [(o["group_name"], o["name"], o["price"]) for o in item["options"]] == [
        ("Quer bebida?", "Coca-Cola lata", 6.0), ("Acompanha", "Batata 100 g", 0.0)]


def test_sem_acompanhamento_nao_entra_batata(db):
    editar({"site_price": 38})
    pedido(amos())
    item = db.orders.docs[-1]["items"][0]
    assert item["unit_price"] == 38.0 and item["options"] == []


def test_batata_inclusa_baixa_no_estoque_quando_sai_da_cozinha(db):
    site_config(db)
    pedido(amos(quantity=3))
    order = db.orders.docs[-1]
    status, _ = as_(COZINHA, "PUT", f"/api/orders/{order['id']}/item/{order['items'][0]['id']}/status",
                    {"status": "delivered"})
    assert status == 200
    assert saldo(db, "s-b100") == 47


def test_acompanhar_mostra_a_batata(db):
    site_config(db)
    _, criado = pedido(amos())
    _, body = call("GET", f"/api/public/pedido/{criado['tracking_token']}", headers=IP)
    assert body["items"][0]["options"] == ["Batata 100 g"]


def test_cliente_nao_manda_a_batata_nem_escolhe_o_grupo_acompanha(db):
    site_config(db)
    status, body = pedido(amos(choices={"acompanha": ["acompanha"]}))
    assert status == 400 and "Atualize o cardápio" in body["detail"]


def test_salao_continua_com_o_preco_normal_e_sem_batata(db):
    site_config(db)
    db.tables.docs.append({"id": "t-1", "number": 5, "status": "available"})
    status, order = as_(ADMIN, "POST", "/api/orders", {
        "table_id": "t-1", "table_number": 5,
        "items": [{"product_id": "p-amos", "product_name": "Amós", "quantity": 1, "unit_price": 30.0, "type": "food"}]})
    assert status == 200, order
    item = order["items"][0]
    assert item["unit_price"] == 30.0 and not item.get("options")


# ---------------------------------------------------------------- CMV
def test_cmv_margem_do_site_com_preco_do_site_e_custo_da_batata(db):
    site_config(db)
    _, rows = as_(ADMIN, "GET", "/api/cmv/report")
    row = next(r for r in rows if r["product_id"] == "p-amos")
    assert (row["sale_price"], row["site_price"], row["site_price_set"]) == (30.0, 38.0, True)
    assert row["site_side"] == {"name": "Batata 100 g", "cost": 1.5}
    salao, site = row["channels"]["salao"], row["channels"]["site_whatsapp"]
    assert (salao["price"], salao["profit"]) == (30.0, 18.0)          # 30 - 12
    assert (site["price"], site["extra_cost"], site["profit"]) == (38.0, 1.5, 24.5)  # 38 - 12 - 1,50
    _, one = as_(ADMIN, "GET", "/api/products/p-amos/cmv")
    assert one["channels"]["site_whatsapp"]["profit"] == 24.5


def test_cmv_batata_sem_custo_deixa_a_margem_do_site_em_branco(db):
    site_config(db)
    doc(db, "p-b100")["cost"] = 0
    _, rows = as_(ADMIN, "GET", "/api/cmv/report")
    row = next(r for r in rows if r["product_id"] == "p-amos")
    assert row["channels"]["site_whatsapp"]["margin"] is None
    assert row["channels"]["salao"]["margin"] == 60.0


# ---------------------------------------------------------------- formato antigo
# Antes do preço do site, cada opção podia ter "includes_fries". Produto salvo assim
# continua carregando, salvando, aparecendo no site e vendendo; o campo é só ignorado.
COMO_ANTIGO = [{"id": "g-como", "name": "Como você quer?", "required": True, "max": 1, "show_if": None,
                "includes_fries": True, "options": [
                    {"id": "o-so", "name": "Só o lanche", "price": 0.0, "product_id": None, "includes_fries": False},
                    {"id": "o-bat", "name": "+ batata", "price": 8.0, "product_id": None, "includes_fries": True},
                    {"id": "o-ref", "name": "+ batata + refri", "price": 14.0, "product_id": "p-coca",
                     "includes_fries": True}]}]


def _sem_includes_fries(groups):
    assert all("includes_fries" not in g for g in groups)
    assert all("includes_fries" not in o for g in groups for o in g["options"])


def test_produto_salvo_com_includes_fries_continua_funcionando(db):
    import copy
    doc(db, "p-amos")["option_groups"] = copy.deepcopy(COMO_ANTIGO)

    # GET /api/products carrega (o admin vê o que está salvo).
    status, lista = as_(ADMIN, "GET", "/api/products")
    assert status == 200, lista
    salvo = next(p for p in lista if p["id"] == "p-amos")
    assert [o["id"] for o in salvo["option_groups"][0]["options"]] == ["o-so", "o-bat", "o-ref"]

    # PUT devolvendo os grupos como vieram (com includes_fries) salva e limpa o campo antigo.
    status, body = editar({"name": "Amós", "option_groups": salvo["option_groups"]})
    assert status == 200, body
    grupos = doc(db, "p-amos")["option_groups"]
    _sem_includes_fries(grupos)
    assert [(o["id"], o["price"]) for o in grupos[0]["options"]] == [("o-so", 0.0), ("o-bat", 8.0), ("o-ref", 14.0)]

    # Mesmo sem ter sido salvo de novo, o site e o pedido funcionam com o formato antigo.
    doc(db, "p-amos")["option_groups"] = copy.deepcopy(COMO_ANTIGO)
    status, cardapio = call("GET", "/api/public/cardapio")
    assert status == 200, cardapio
    item = next(p for p in cardapio["products"] if p["id"] == "p-amos")
    _sem_includes_fries(item["option_groups"])
    assert [o["name"] for o in item["option_groups"][0]["options"]] == ["Só o lanche", "+ batata", "+ batata + refri"]

    status, criado = pedido(amos(2, {"g-como": ["o-ref"]}))
    assert status == 200, criado
    order = db.orders.docs[-1]
    linha = order["items"][0]
    assert (linha["unit_price"], linha["quantity"]) == (44.0, 2)  # 30 do salão (sem preço no site) + 14
    assert [(o["name"], o["price"]) for o in linha["options"]] == [("+ batata + refri", 14.0)]
    assert all("includes_fries" not in o for o in linha["options"])
