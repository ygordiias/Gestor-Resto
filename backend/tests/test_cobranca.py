"""Forma de pagamento do site e aviso de cobrança em texto. Teste OFFLINE."""
import pytest

import cobranca
from _offline_app import call, server, token_for
from test_caixa_pedido_site import caixa, db, pedido  # noqa: F401 (db é fixture)
from test_pedido_publico_seguro import db as loja, pedido as pedir  # noqa: F401


@pytest.mark.parametrize("campos, texto", [
    ({"payment_method": "credit"}, "COBRAR R$ 73,00 — crédito na maquininha"),
    ({"payment_method": "debit"}, "COBRAR R$ 73,00 — débito na maquininha"),
    ({"payment_method": "voucher", "voucher_brand": "pluxee"}, "COBRAR R$ 73,00 — voucher Pluxee/Sodexo"),
    ({"payment_method": "cash", "change_for": 100}, "COBRAR R$ 73,00 — dinheiro, levar troco para R$ 100,00 (troco R$ 27,00)"),
    ({"payment_method": "pix"}, "COBRAR R$ 73,00 — Pix na maquininha"),
    ({"payment_method": "cash"}, "COBRAR R$ 73,00 — dinheiro, sem troco"),
    # Já pagou uma parte: cobra só o que falta e o troco muda junto.
    ({"payment_method": "cash", "change_for": 100, "paid_amount": 23},
     "COBRAR R$ 50,00 — dinheiro, levar troco para R$ 100,00 (troco R$ 50,00)"),
    ({"payment_method": "pix_online"}, "PIX PENDENTE — aguardando pagamento"),
    ({"payment_method": "pix_online", "payment_status": "expired"}, "PIX VENCIDO — cobrar R$ 73,00 na entrega ou cancelar"),
    ({"payment_method": "pix_online", "payment_status": "paid", "paid_amount": 73}, "PAGO VIA PIX — NÃO COBRAR NADA DO CLIENTE"),
    ({"payment_method": "pix_online", "payment_status": "paid", "paid_amount": 70},
     "COBRAR R$ 3,00 — diferença do pedido (o resto já foi pago via Pix)"),
    ({"is_comp": True}, "CORTESIA — NÃO COBRAR NADA DO CLIENTE"),
    ({"status": "cancelled"}, "PEDIDO CANCELADO — NÃO COBRAR"),
])
def test_textos(campos, texto):
    assert cobranca.aviso(pedido(**campos))["text"] == texto


def test_valor_zero_quando_nao_e_para_cobrar():
    assert cobranca.aviso(pedido(payment_method="pix_online"))["amount"] == 0
    assert cobranca.aviso(pedido(payment_method="credit")) == {
        "text": "COBRAR R$ 73,00 — crédito na maquininha", "amount": 73.0, "collect": True}


@pytest.mark.parametrize("forma, bandeira, erro", [
    ("voucher", None, "bandeira"), ("voucher", "outra", "bandeira"), ("pix_online", None, "Pix pelo site"),
    ("credito_online", None, "forma de pagamento"),
])
def test_site_recusa_escolha_invalida(loja, forma, bandeira, erro):  # noqa: F811
    st, corpo = pedir(payment_method=forma, voucher_brand=bandeira)
    assert st == 400 and erro in corpo["detail"] and loja.orders.docs == []


def test_chave_do_pix_nao_liga_antes_da_parte_2(loja, monkeypatch):  # noqa: F811
    monkeypatch.setenv("PIX_ONLINE_ENABLED", "true")
    assert call("GET", "/api/public/config")[1]["online_pix_enabled"] is False
    monkeypatch.setattr(cobranca, "PIX_ONLINE_PRONTO", True)
    assert call("GET", "/api/public/config")[1]["online_pix_enabled"] is True


def test_voucher_grava_a_bandeira_e_o_cliente_ve_a_forma(loja):  # noqa: F811
    st, criado = pedir(payment_method="voucher", voucher_brand="alelo")
    assert st == 200 and loja.orders.docs[0]["voucher_brand"] == "alelo"
    st, corpo = call("GET", f"/api/public/pedido/{criado['tracking_token']}", headers={"x-forwarded-for": "203.0.113.10"})
    assert corpo["payment"] == "Voucher Alelo, na entrega"
    assert "COBRAR" not in str(corpo)


def test_dinheiro_respeita_o_maior_troco(loja):  # noqa: F811
    loja.settings.docs.append({"_id": "delivery", "enabled": True, "min_order": 0, "max_change": 50})
    st, corpo = pedir(payment_method="cash", change_for=100)  # total 37
    assert st == 400 and "troco de até R$ 50,00" in corpo["detail"]
    assert pedir(payment_method="cash", change_for=80)[0] == 200


def test_caixa_recebe_o_aviso_e_o_garcom_nao(db):  # noqa: F811
    db.orders.docs[0].update(payment_method="credit")
    db.users.docs.append({"id": "u-g", "name": "Zé", "email": "g@x", "role": "waiter", "is_active": True})
    assert caixa("GET", "/api/orders/open")[1][0]["charge"]["text"].startswith("COBRAR R$ 73,00")
    assert "charge" not in call("GET", "/api/orders/open", token=token_for("u-g"))[1][0]
    assert call("GET", "/api/deliveries/settlement", token=token_for("u-g"))[0] == 403
    assert "charge" not in db.orders.docs[0]


@pytest.mark.parametrize("pessoa, ve_cobranca, ve_acerto", [
    ({"role": "waiter", "liberados": ["caixa"]}, True, 200),
    ({"role": "waiter", "liberados": ["pedidos_online"]}, True, 403),
    ({"role": "cashier", "retirados": ["caixa"]}, True, 403),  # ainda tem pedidos_online
    ({"role": "cashier", "retirados": ["caixa", "pedidos_online"]}, False, 403),
    ({"role": "admin"}, True, 200), ({"role": "admin", "retirados": ["caixa", "pedidos_online"]}, False, 403),
    ({"role": "kitchen"}, False, 403),
])
def test_cobranca_e_acerto_seguem_o_codigo_nao_o_cargo(db, pessoa, ve_cobranca, ve_acerto):  # noqa: F811
    db.orders.docs[0].update(payment_method="credit", customer_name="Joana Prado", customer_phone="16988887777",
                             address="Rua das Flores, 123")
    db.users.docs.append({"id": "u-x", "name": "Xis", "email": "x@x", "is_active": True, **pessoa})
    st, lista = call("GET", "/api/orders/open", token=token_for("u-x"))
    assert st == 200 and ("charge" in lista[0]) is ve_cobranca and ("customer_phone" in lista[0]) is ve_cobranca
    assert ("address" in lista[0]) is ve_cobranca and (lista[0]["customer_name"] == "Joana Prado") is ve_cobranca
    assert call("GET", "/api/deliveries/settlement", token=token_for("u-x"))[0] == ve_acerto
    # A mesma regra no tempo real: a sala da pessoa é a completa ou a restrita, nunca as duas.
    salas = server.socket_rooms_for({"id": "u-x", **pessoa})
    assert (server.SOCKET_PEDIDOS_COMPLETA in salas) is ve_cobranca
    assert (server.SOCKET_PEDIDOS_RESTRITA in salas) is not ve_cobranca


def test_acerto_do_motoboy_separa_cada_forma(db):  # noqa: F811
    db.orders.docs[:] = [
        pedido("a", payment_method="credit"), pedido("b", payment_method="cash", change_for=100),
        pedido("c", payment_method="voucher", voucher_brand="vr"), pedido("d", payment_method="voucher", voucher_brand="alelo"),
        pedido("e", payment_method="debit"), pedido("r", payment_method="debit", delivery_type="retirada")]
    for oid in "abcd":
        assert caixa("POST", f"/api/orders/{oid}/delivery/dispatch")[0] == 200
    st, q = caixa("GET", "/api/deliveries/settlement")
    assert st == 200
    assert [o["id"] for o in q["waiting"]] == ["e"] and [o["id"] for o in q["out"]] == list("abcd")
    esperado = [("Dinheiro", 73.0), ("Crédito", 73.0), ("Voucher Alelo", 73.0), ("Voucher VR", 73.0)]
    assert [(x["label"], x["amount"]) for x in q["to_receive"]] == esperado and q["received"] == []
    for oid in "abcd":
        assert caixa("POST", f"/api/orders/{oid}/delivery/return")[0] == 200
    q = caixa("GET", "/api/deliveries/settlement")[1]
    assert q["out"] == [] and q["to_receive"] == []
    assert [(x["label"], x["amount"]) for x in q["received"]] == esperado  # dinheiro já sem o troco
    formas = caixa("GET", "/api/cash-register/preview")[1]["payment_methods"]
    assert (formas["cash"], formas["credit"], formas["voucher"], formas["debit"]) == (73.0, 73.0, 146.0, 0.0)
