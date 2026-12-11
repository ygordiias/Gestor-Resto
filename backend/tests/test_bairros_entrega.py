"""Bairros e taxas de entrega do pedido direto (delivery_zones.py).

Teste OFFLINE (banco falso em memória). Sem horário configurado, a loja conta como aberta.
Rodar: cd backend && python -m pytest tests/test_bairros_entrega.py
"""
import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

ADMIN = {"id": "u-admin", "name": "Admin Bia", "email": "admin@x", "role": "admin", "is_active": True}
CAIXA = {"id": "u-caixa", "name": "Caixa Ana", "email": "caixa@x", "role": "cashier", "is_active": True}
IP = {"x-forwarded-for": "203.0.113.20"}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA)]
    fake.categories.docs.append({"id": "c1", "name": "Lanches", "type": "food"})
    fake.products.docs.append({"id": "p1", "name": "X-Emaús", "price": 30.0, "type": "food",
                               "category_id": "c1", "is_available": True})

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    return fake


def admin(method, path, body=None):
    return call(method, path, token=token_for(ADMIN["id"]), body=body)


def novo_bairro(name="Centro", fee=5, **extra):
    status, body = admin("POST", "/api/delivery-zones", {"name": name, "fee": fee, **extra})
    assert status == 201, body
    return body


def pedido(**extra):
    body = {"customer_name": "Cliente", "customer_phone": "16900000000", "delivery_type": "delivery",
            "address": "Rua A, 10", "payment_method": "pix",
            "items": [{"product_id": "p1", "name": "x", "price": 1, "quantity": 1}], **extra}
    return call("POST", "/api/public/pedido", body=body, headers=IP)


# ---------------------------------------------------------------- cadastro
def test_cadastra_lista_em_ordem_e_edita(db):
    novo_bairro("Vila Nova", 7)
    centro = novo_bairro("  Centro  ", 5.5)
    assert centro["name"] == "Centro" and centro["fee"] == 5.5 and centro["is_active"] is True
    _, lista = admin("GET", "/api/delivery-zones")
    assert [z["name"] for z in lista] == ["Centro", "Vila Nova"]
    status, editado = admin("PUT", f"/api/delivery-zones/{centro['id']}", {"fee": 6})
    assert status == 200 and editado["fee"] == 6 and editado["name"] == "Centro"


def test_nome_repetido_sem_acento_ou_caixa(db):
    novo_bairro("São José", 5)
    status, body = admin("POST", "/api/delivery-zones", {"name": "sao  jose", "fee": 4})
    assert status == 409
    assert body["detail"] == "Esse bairro já está cadastrado"


@pytest.mark.parametrize("dados, mensagem", [
    ({"name": "", "fee": 5}, "Informe o nome do bairro"),
    ({"name": "Centro"}, "Informe a taxa de entrega (R$)"),
    ({"name": "Centro", "fee": "5"}, "Informe a taxa de entrega (R$)"),
    ({"name": "Centro", "fee": -1}, "Taxa de entrega inválida"),
    ({"name": "Centro", "fee": 201}, "Taxa de entrega inválida"),
    ({"name": "x" * 61, "fee": 5}, "Nome do bairro muito longo"),
])
def test_validacao(db, dados, mensagem):
    status, body = admin("POST", "/api/delivery-zones", dados)
    assert status == 400
    assert body["detail"].startswith(mensagem)


def test_excluir_e_so_admin(db):
    z = novo_bairro()
    status, _ = call("POST", "/api/delivery-zones", token=token_for(CAIXA["id"]), body={"name": "B", "fee": 1})
    assert status == 403
    status, _ = call("GET", "/api/delivery-zones")
    assert status in (401, 403)
    status, _ = admin("DELETE", f"/api/delivery-zones/{z['id']}")
    assert status == 200
    status, _ = admin("DELETE", f"/api/delivery-zones/{z['id']}")
    assert status == 404


# ---------------------------------------------------------------- site
def test_config_publica_sem_dado_fixo_e_sem_bairro_so_retirada(db):
    status, cfg = call("GET", "/api/public/config")
    assert status == 200
    assert cfg["whatsapp"] == "" and cfg["restaurant_name"] == ""
    assert cfg["delivery_zones"] == [] and cfg["delivery_enabled"] is False and cfg["pickup_enabled"] is True
    assert "delivery_fee" not in cfg


def test_config_publica_so_bairros_ativos_com_id_nome_e_taxa(db):
    novo_bairro("Centro", 5)
    novo_bairro("Distrito", 12, is_active=False)
    db.settings.docs.append({"_id": "public_config", "whatsapp": "5516999990000", "cnpj": "interno"})
    _, cfg = call("GET", "/api/public/config")
    assert [set(z) for z in cfg["delivery_zones"]] == [{"id", "name", "fee"}]
    assert cfg["delivery_zones"][0]["name"] == "Centro"
    assert cfg["delivery_enabled"] is True
    assert cfg["whatsapp"] == "5516999990000"
    assert "cnpj" not in cfg


def test_retirada_funciona_sem_nenhum_bairro(db):
    status, body = pedido(delivery_type="retirada", address=None)
    assert status == 200
    assert body["delivery_fee"] == 0 and body["total"] == 30
    assert db.orders.docs[0]["delivery_zone"] is None


def test_entrega_usa_a_taxa_do_bairro_e_guarda_copia(db):
    z = novo_bairro("Centro", 6.5)
    status, body = pedido(delivery_zone_id=z["id"])
    assert status == 200
    assert body["delivery_fee"] == 6.5 and body["total"] == 36.5
    order = db.orders.docs[0]
    assert order["delivery_zone"] == {"id": z["id"], "name": "Centro"}
    # Mudar a taxa depois não mexe no pedido feito.
    admin("PUT", f"/api/delivery-zones/{z['id']}", {"fee": 9})
    assert db.orders.docs[0]["delivery_fee"] == 6.5


@pytest.mark.parametrize("extra, mensagem", [
    ({}, "Escolha um bairro atendido pela entrega"),
    ({"delivery_zone_id": "nao-existe"}, "Escolha um bairro atendido pela entrega"),
    ({"address": "  "}, "Endereço obrigatório para entrega"),
    ({"delivery_type": "drone"}, "Escolha entrega ou retirada"),
])
def test_entrega_recusada(db, extra, mensagem):
    novo_bairro("Centro", 5)
    status, body = pedido(**extra)
    assert status == 400
    assert body["detail"] == mensagem
    assert db.orders.docs == []


def test_bairro_desativado_nao_aceita_entrega(db):
    z = novo_bairro("Centro", 5, is_active=False)
    status, body = pedido(delivery_zone_id=z["id"])
    assert status == 400
    assert body["detail"] == "Escolha um bairro atendido pela entrega"


def test_preco_da_taxa_enviado_pelo_navegador_e_ignorado(db):
    z = novo_bairro("Centro", 5)
    status, body = pedido(delivery_zone_id=z["id"], delivery_fee=0)
    assert status == 200
    assert body["delivery_fee"] == 5
