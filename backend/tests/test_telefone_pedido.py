"""Telefone nos pedidos online: obrigatório e válido, visível só para caixa/admin, nunca inteiro no log.

Teste OFFLINE (banco falso em memória).
Rodar: cd backend && python -m pytest tests/test_telefone_pedido.py
"""
import asyncio
import logging

import pytest

import telefone
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

PERFIS = ("admin", "cashier", "waiter", "kitchen", "bar", "grill")
FONE = "16981218683"


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [{"id": r, "name": r, "email": f"{r}@x", "role": r, "is_active": True} for r in PERFIS]
    fake.categories.docs.append({"id": "c", "name": "Lanches"})
    fake.products.docs.append({"id": "p", "name": "Davi", "price": 30.0, "type": "food", "category_id": "c",
                               "is_available": True})
    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.store_hours, "status", lambda *a, **k: {"is_open": True, "label": ""})
    return fake


def pedir(**campos):
    return call("POST", "/api/public/pedido", body={
        "customer_name": "Ana Souza", "customer_phone": "(16) 98121-8683", "delivery_type": "retirada",
        "payment_method": "pix", "items": [{"product_id": "p", "name": "x", "price": 1, "quantity": 1}], **campos})


@pytest.mark.parametrize("digitado,salvo", [
    ("(16) 98121-8683", FONE), ("16981218683", FONE), ("+55 16 98121-8683", FONE),
    ("(16) 3371-2345", "1633712345"), ("55 16 3371-2345", "1633712345"), ("(55) 99912-3456", "55999123456")])
def test_aceita_celular_e_fixo_e_guarda_so_digitos(db, digitado, salvo):
    assert pedir(customer_phone=digitado)[0] == 200
    assert db.orders.docs[-1]["customer_phone"] == salvo


@pytest.mark.parametrize("valor,msg", [
    (None, telefone.MSG_OBRIGATORIO), ("", telefone.MSG_OBRIGATORIO), ("  ", telefone.MSG_OBRIGATORIO),
    ("98121-8683", telefone.MSG_INVALIDO),            # sem DDD
    ("(20) 98121-8683", telefone.MSG_INVALIDO),       # DDD que não existe
    ("(16) 88121-8683", telefone.MSG_INVALIDO),       # 9 dígitos sem começar com 9
    ("(16) 9121-8683", telefone.MSG_INVALIDO),        # celular sem o nono dígito
    ("(16) 98121-86831", telefone.MSG_INVALIDO), ("0800 123 4567", telefone.MSG_INVALIDO)])
def test_recusa_telefone_vazio_ou_invalido_com_mensagem_clara(db, valor, msg):
    status, body = pedir(customer_phone=valor)
    assert status == 400 and body["detail"] == msg
    assert db.orders.docs == []


def test_pedido_sem_o_campo_tambem_e_recusado(db):
    status, body = call("POST", "/api/public/pedido", body={
        "customer_name": "Ana", "delivery_type": "retirada", "payment_method": "pix",
        "items": [{"product_id": "p", "name": "x", "price": 1, "quantity": 1}]})
    assert status == 400 and body["detail"] == telefone.MSG_OBRIGATORIO


@pytest.mark.parametrize("perfil", PERFIS)
def test_telefone_so_para_caixa_e_admin(db, perfil):
    pedir()
    pedido = db.orders.docs[-1]
    pedido.update(table_id="m1", tab_number=200)
    rotas = ["/api/orders/open", f"/api/orders/{pedido['id']}", "/api/orders/table/m1"]
    if perfil in ("kitchen", "bar", "grill"):
        # PR 3: comandas da mesa são das telas de Mesas e Caixa; nenhuma tela de setor usa.
        assert call("GET", "/api/tables/m1/tabs", token_for(perfil))[0] == 403
    else:
        rotas.append("/api/tables/m1/tabs")
    for rota in rotas:
        status, body = call("GET", rota, token_for(perfil))
        assert status == 200
        visto = body[0] if isinstance(body, list) else body
        assert visto["order_code"] == pedido["order_code"] and len(visto["items"]) == 1
        if perfil in ("admin", "cashier"):
            assert visto["customer_phone"] == FONE and visto["customer_name"] == "Ana Souza"
        else:
            assert FONE not in str(body) and visto["customer_name"] == "Ana"


def test_acompanhamento_nao_mostra_o_telefone(db):
    _, criado = pedir()
    status, body = call("GET", f"/api/public/pedido/{criado['tracking_token']}")
    assert status == 200 and FONE not in str(body) and "customer_phone" not in body
    assert FONE not in str(criado)


def test_pedido_antigo_sem_telefone_continua_funcionando(db):
    _, criado = pedir()
    del db.orders.docs[-1]["customer_phone"]
    for perfil in ("cashier", "kitchen"):
        status, body = call("GET", "/api/orders/open", token_for(perfil))
        assert status == 200 and len(body) == 1
    assert call("GET", f"/api/public/pedido/{criado['tracking_token']}")[0] == 200


def test_telefone_inteiro_nao_vai_para_o_log(db, caplog):
    with caplog.at_level(logging.DEBUG):
        pedir()
        pedir(customer_phone="1698121868")
        asyncio.run(server.send_whatsapp_message("5516981218683", "Estoque baixo"))
    assert "(16) 9****-8683" in caplog.text
    assert "81218683" not in caplog.text and "98121-8683" not in caplog.text and "1698121868" not in caplog.text


@pytest.mark.parametrize("valor,saida", [
    (FONE, "(16) 9****-8683"), ("+55 (16) 98121-8683", "(16) 9****-8683"), ("1633712345", "(16) ****-2345"),
    ("123", "****"), (None, "****")])
def test_mascara(valor, saida):
    assert telefone.mascarar(valor) == saida
