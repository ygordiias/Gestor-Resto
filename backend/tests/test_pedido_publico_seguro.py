"""Hotfix do pedido público: link secreto, cardápio enxuto e limite por IP.

Teste OFFLINE (banco falso em memória, sem servidor e sem rede).
Rodar: cd backend && python -m pytest tests/test_pedido_publico_seguro.py
"""
import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server

PRODUTO = {
    "id": "p-sansao", "name": "Sansão", "description": "Pão, carne 180 g, queijo", "price": 32.0,
    "image_url": "https://exemplo/sansao.jpg", "category_id": "c-hamb", "type": "food", "is_available": True,
    # Campos internos que o site nunca pode ver:
    "cost": 11.5, "preparation_time": 12, "counter_item": False, "recipe_id": "r-1",
    "deletion_history": [], "created_at": "2026-01-01T00:00:00+00:00",
}
OCULTO = {"id": "p-off", "name": "Fora do cardápio", "price": 1.0, "category_id": "c-hamb",
          "type": "food", "is_available": False}
CATEGORIA = {"id": "c-hamb", "name": "Hambúrgueres", "type": "food", "icon": "🍔",
             "description": "nota interna", "created_at": "2026-01-01T00:00:00+00:00"}
# option_groups: só id, nome, acréscimo e regras das escolhas (product_options.public_groups).
# accompaniment: o que vem incluso no site ("batata 100 g") ou None.
CAMPOS_PRODUTO = {"id", "name", "description", "price", "image_url", "category_id", "is_available", "option_groups",
                  "accompaniment", "featured", "featured_label", "original_price", "combo"}
NAO_ENCONTRADO = "Peça o link do seu pedido pelo WhatsApp."


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.products.docs.extend([dict(PRODUTO), dict(OCULTO)])
    fake.categories.docs.append(dict(CATEGORIA))
    fake.delivery_zones.docs.append({"id": "z-centro", "name": "Centro", "fee": 5.0, "is_active": True})
    monkeypatch.setattr(server, "db", fake)
    return fake


def pedido(ip="203.0.113.10", **extra):
    body = {"customer_name": "Ana Cliente", "customer_phone": "16999990000", "delivery_type": "delivery",
            "address": "Rua das Flores, 10", "delivery_zone_id": "z-centro", "payment_method": "pix",
            "items": [{"product_id": "p-sansao", "name": "x", "price": 0, "quantity": 1}], **extra}
    return call("POST", "/api/public/pedido", body=body, headers={"x-forwarded-for": ip})


def acompanhar(codigo, ip="203.0.113.10"):
    return call("GET", f"/api/public/pedido/{codigo}", headers={"x-forwarded-for": ip})


# ---------- link secreto ----------

def test_pedido_devolve_link_secreto_aleatorio(db):
    s1, p1 = pedido()
    s2, p2 = pedido()
    assert s1 == s2 == 200
    assert len(p1["tracking_token"]) >= 20 and p1["tracking_token"] != p2["tracking_token"]
    assert p1["order_code"].startswith("EM-")
    assert db.orders.docs[0]["tracking_token"] == p1["tracking_token"]


def test_link_secreto_mostra_o_pedido_sem_dados_do_cliente(db):
    _, criado = pedido()
    status, body = acompanhar(criado["tracking_token"])
    assert status == 200
    assert body["order_code"] == criado["order_code"]
    assert body["items"] == [{"name": "Sansão", "quantity": 1, "status": "pending"}]
    texto = str(body)
    for dado in ("Ana Cliente", "16999990000", "Rua das Flores", "tracking_token", "customer"):
        assert dado not in texto


def test_codigo_sequencial_nao_abre_nada(db):
    _, criado = pedido()
    status, body = acompanhar(criado["order_code"])  # EM-0001
    assert status == 404 and body == {"detail": NAO_ENCONTRADO}


def test_pedido_antigo_sem_link_secreto_nao_abre(db):
    db.orders.docs.append({"id": "o-velho", "order_code": "EM-0042", "status": "delivered", "total": 50.0,
                           "items": [{"product_name": "Davi", "quantity": 1, "status": "delivered"}]})
    assert acompanhar("EM-0042") == (404, {"detail": NAO_ENCONTRADO})


def test_codigo_inventado_tem_a_mesma_resposta(db):
    pedido()
    assert acompanhar("x" * 22) == (404, {"detail": NAO_ENCONTRADO})
    assert acompanhar("abc") == (404, {"detail": NAO_ENCONTRADO})


def test_indice_unico_do_link_secreto():
    import db_indexes
    nomes = {spec[2]: spec for spec in db_indexes.INDEXES}
    spec = nomes["orders_tracking_token_unique"]
    assert spec[0] == "orders" and spec[3]["unique"] is True
    assert spec[3]["partialFilterExpression"] == {"tracking_token": {"$type": "string"}}


# ---------- cardápio enxuto ----------

def test_cardapio_so_com_campos_do_site(db):
    status, body = call("GET", "/api/public/cardapio")
    assert status == 200
    assert [p["id"] for p in body["products"]] == ["p-sansao"]
    assert set(body["products"][0]) == CAMPOS_PRODUTO
    assert body["categories"] == [{"id": "c-hamb", "name": "Hambúrgueres", "icon": "🍔"}]
    texto = str(body)
    for interno in ("cost", "11.5", "recipe", "preparation_time", "counter_item", "deletion", "created_at",
                    "nota interna"):
        assert interno not in texto


def test_categorias_publicas_enxutas(db):
    status, body = call("GET", "/api/public/cardapio/categorias")
    assert status == 200 and body == [{"id": "c-hamb", "name": "Hambúrgueres", "icon": "🍔"}]


# ---------- limite por IP ----------

def test_limite_de_pedidos_por_ip(db):
    for _ in range(10):
        assert pedido(ip="198.51.100.1")[0] == 200
    status, body = pedido(ip="198.51.100.1")
    assert status == 429 and "Espere" in body["detail"]
    assert len(db.orders.docs) == 10  # o 11º não foi gravado
    assert pedido(ip="198.51.100.2")[0] == 200  # outro IP
    assert all("198.51.100" not in d["_id"] for d in db.public_rate_limits.docs)  # só o hash do IP


def test_ip_forjado_no_comeco_do_forwarded_nao_escapa(db):
    for i in range(10):
        assert pedido(ip=f"10.0.0.{i}, 198.51.100.3")[0] == 200
    assert pedido(ip="10.0.0.99, 198.51.100.3")[0] == 429


def test_limite_de_consultas_do_acompanhar(db):
    _, criado = pedido()
    token = criado["tracking_token"]
    for _ in range(server.PUBLIC_TRACKING_LIMIT[0]):
        assert acompanhar(token, ip="198.51.100.4")[0] == 200
    status, body = acompanhar(token, ip="198.51.100.4")
    assert status == 429
    assert acompanhar(token, ip="198.51.100.5")[0] == 200


def test_tentativas_de_adivinhar_codigo_tambem_contam(db):
    for i in range(server.PUBLIC_TRACKING_LIMIT[0]):
        assert acompanhar(f"EM-{i:04d}", ip="198.51.100.6")[0] == 404
    assert acompanhar("EM-9999", ip="198.51.100.6")[0] == 429


# ---------- link para a equipe (botão "Copiar link do pedido" no caixa) ----------

def test_caixa_recebe_o_codigo_secreto_para_copiar_o_link(db):
    from _offline_app import token_for
    db.users.docs.append({"id": "u-caixa", "name": "Caixa", "email": "c@x", "role": "cashier", "is_active": True})
    _, criado = pedido()
    status, order = call("GET", f"/api/orders/{criado['order_id']}", token_for("u-caixa"))
    assert status == 200
    assert order["tracking_token"] == criado["tracking_token"] and order["origin"] == "web"


def test_sem_login_nao_ve_o_pedido_pela_rota_da_equipe(db):
    _, criado = pedido()
    status, body = call("GET", f"/api/orders/{criado['order_id']}")
    assert status in (401, 403)
    assert criado["tracking_token"] not in str(body)
