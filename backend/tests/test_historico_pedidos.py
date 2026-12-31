"""Histórico de pedidos (historico_pedidos.py), trava de fechamento duplo e status dos itens (fechamento.py).

Teste OFFLINE, banco falso. Rodar: cd backend && python -m pytest tests/test_historico_pedidos.py
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

import fechamento
import historico_pedidos as H
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

PESSOAS = {"ana": "admin", "carla": "cashier", "beto": "cashier", "yuri": "waiter", "cris": "kitchen"}
AGORA = datetime.now(timezone.utc)


def iso(horas=0):
    return (AGORA - timedelta(hours=horas)).isoformat()


def site(**extra):
    return {"id": "s11", "order_code": "EM-0011", "order_number": 12, "source": "online", "origin": "web",
            "delivery_type": "delivery", "payment_method": "pix", "payment_status": "pending", "total": 48.0,
            "subtotal": 42.0, "delivery_fee": 6.0, "status": "pending", "is_closed": False, "created_at": iso(1),
            "customer_name": "José Teste", "customer_phone": "16990000011", "tracking_token": "segredo-do-link-123",
            "address": "Rua São Exemplo, 120 — apto 3, portão azul", "delivery_zone": {"id": "z", "name": "Centro"},
            "items": [{"id": "i1", "product_id": "p1", "product_name": "Ester", "quantity": 1, "unit_price": 42.0,
                       "status": "preparing"},
                      {"id": "i2", "product_id": "p2", "product_name": "Suco", "quantity": 1, "unit_price": 5.0,
                       "status": "cancelled"}], **extra}


def fechado(id_, horas=0.01, **extra):
    return site(**{"id": id_, "is_closed": True, "status": "delivered", "closed_at": iso(horas), "closed_by_id": "carla",
                   "closed_by_name": "Carla", **extra})


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [{"id": i, "name": i.title(), "email": f"{i}@x", "role": r, "is_active": True}
                        for i, r in PESSOAS.items()]
    fake.cash_registers.docs.append({"id": "r1", "is_open": True, "opened_at": iso(3), "initial_amount": 100.0,
                                     "total_sales": 0.0, "opened_by": "Carla"})
    fake.baixas = []

    class Sessao:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def start_transaction(self):
            return self

    class Cliente:
        async def start_session(self):
            return Sessao()

    async def noop(*a, **k):
        return None

    async def baixar(item, quantidade, order_code=""):
        await asyncio.sleep(0)
        fake.baixas.append((order_code, item["id"], quantidade))

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server, "client", Cliente())
    monkeypatch.setattr(server.sio, "emit", noop)
    monkeypatch.setattr(server, "deduct_item_stock", baixar)
    monkeypatch.setattr(server, "refresh_table_after_order", noop)
    monkeypatch.setattr(server, "release_physical_tab", noop)
    return fake


def lista(quem="carla", **params):
    from urllib.parse import urlencode
    return call("GET", f"/api/order-history?{urlencode(params)}", token_for(quem))


def ids(resposta):
    status, corpo = resposta
    assert status == 200, corpo
    return [o["id"] for o in corpo["orders"]]


# ---------------------------------------------------------------- acesso e só leitura
@pytest.mark.parametrize("quem,codigo", [("carla", 200), ("ana", 200), ("yuri", 403), ("cris", 403)])
def test_so_caixa_e_gerente(db, quem, codigo):
    db.orders.docs.append(fechado("a"))
    assert lista(quem)[0] == codigo
    assert call("GET", "/api/order-history/a", token_for(quem))[0] == codigo


def test_so_existem_rotas_de_leitura():
    rotas = [(r.path, r.methods) for r in server.app.other_asgi_app.routes if "/order-history" in getattr(r, "path", "")]
    assert len(rotas) == 2 and all(m <= {"GET", "HEAD"} for _, m in rotas)


def test_consultar_nao_muda_nada(db):
    import copy
    db.orders.docs.append(fechado("a"))
    antes = copy.deepcopy(db.orders.docs)
    lista(); lista(q="EM-0011"); call("GET", "/api/order-history/a", token_for("carla"))
    assert db.orders.docs == antes


# ---------------------------------------------------------------- lista e filtros
def test_padrao_hoje_e_ontem_do_mais_novo_para_o_mais_antigo(db):
    db.orders.docs += [fechado("ontem", 24), fechado("agora"), fechado("velho", 24 * 5), site(id="aberto"),
                       fechado("teste", is_test=True)]
    assert ids(lista()) == ["agora", "ontem"]
    velho = (AGORA - timedelta(days=7)).date().isoformat()
    assert "velho" in ids(lista(start=velho))


def test_dia_de_operacao_vira_as_5h():
    from datetime import date
    # 30/12 às 00:40 em São Paulo ainda é a noite do dia 29.
    agora = datetime(2026, 12, 30, 3, 40, tzinfo=timezone.utc)
    assert H.periodo(None, None, 5, agora) == (date(2026, 12, 28), date(2026, 12, 29))
    filtro, _ = H.montar_filtro(date(2026, 12, 29), date(2026, 12, 29), 5, None, None, None)
    assert filtro["$and"][1]["closed_at"] == {"$gte": "2026-12-29T08:00:00+00:00", "$lt": "2026-12-30T08:00:00+00:00"}


def test_filtros_de_tipo_e_origem(db):
    db.orders.docs += [
        fechado("site-e"), fechado("site-r", delivery_type="pickup"),
        fechado("mesa", source=None, origin=None, delivery_type=None, order_code=None, table_number=5),
        fechado("99", origin="nostfood", platform="nostfood", external_source="nostfood", external_origin_platform="99food"),
        fechado("nost", origin="nostfood", platform="nostfood", external_source="nostfood", external_origin_platform=None),
        fechado("mao", origin="ifood", platform="ifood", delivery_type="pickup")]
    assert set(ids(lista(kind="entrega"))) == {"site-e", "99", "nost"}
    assert set(ids(lista(kind="retirada"))) == {"site-r", "mao"}
    assert ids(lista(kind="salao")) == ["mesa"]
    assert set(ids(lista(origin="site"))) == {"site-e", "site-r"}
    assert ids(lista(origin="salao")) == ["mesa"]
    assert (ids(lista(origin="99")), ids(lista(origin="nostfood")), ids(lista(origin="ifood"))) == (["99"], ["nost"], ["mao"])
    rotulos = {o["id"]: (o["kind"], o["origin_label"]) for o in lista()[1]["orders"]}
    assert rotulos["99"] == ("entrega", "99") and rotulos["mesa"] == ("salao", "Salão")


@pytest.mark.parametrize("params", [{"start": "30/12"}, {"start": "2026-12-30", "end": "2026-12-01"}, {"kind": "x"}, {"origin": "x"}])
def test_filtro_invalido(db, params):
    assert lista(**params)[0] == 400


def test_pagina_de_50(db):
    db.orders.docs += [fechado(f"p{i:03d}", 0.01 + i / 1000) for i in range(60)]
    status, um = lista()
    assert (len(um["orders"]), um["total"], um["has_more"]) == (50, 60, True)
    dois = lista(page=2)[1]
    assert (len(dois["orders"]), dois["has_more"]) == (10, False)
    assert not {o["id"] for o in um["orders"]} & {o["id"] for o in dois["orders"]}


@pytest.mark.parametrize("busca", ["EM-0011", "em 11", "em0011", "11", "jose", "JOSÉ", "sao exemplo", "Rua São Exemplo, 120",
                                   "(16) 99000-0011", "+55 16 99000-0011", "0000011", "centro jose"])
def test_busca_acha_em_qualquer_dia(db, busca):
    outro = {"order_code": "EM-0110", "order_number": 40, "customer_name": "Maria", "customer_phone": "16988887777",
             "address": "Av. Outra, 9", "delivery_zone": {"name": "Vila"}}
    db.orders.docs += [fechado("alvo", 24 * 20), fechado("outro", **outro)]
    resposta = lista(q=busca)
    assert ids(resposta) == ["alvo"] and resposta[1]["all_days"] is True


def test_busca_de_aplicativo_e_texto_com_simbolos(db):
    db.orders.docs.append(fechado("99", order_code=None, order_number=77, external_source="nostfood", platform="nostfood",
                                  external_origin_platform="99food", external_display_code="252001",
                                  customer_phone="(16) 98888-7777"))
    assert ids(lista(q="99 #252001")) == ["99"]
    assert ids(lista(q="16988887777")) == ["99"]
    assert ids(lista(q=".*")) == [] and ids(lista(q="((((")) == []


# ---------------------------------------------------------------- detalhe
def test_detalhe_com_endereco_pagamento_e_quem_fez(db):
    db.orders.docs.append(fechado("a", delivery_out_at=iso(0.5), delivery_out_by_name="Beto", partial_payments=[
        {"kind": "final", "status": "active", "created_at": iso(0.01), "created_by_name": "Carla",
         "payments": [{"method": "pix", "amount": 48.0}]}]))
    status, d = call("GET", "/api/order-history/a", token_for("carla"))
    assert status == 200, d
    assert d["address"] == {"street": "Rua São Exemplo, 120", "complement": "apto 3, portão azul", "neighborhood": "Centro",
                            "city": None, "cep": None, "removed": False}
    assert [(p["method"], p["amount"], p["by"]) for p in d["payments"]] == [("pix", 48.0, "Carla")]
    assert [(p["step"], p["by"]) for p in d["steps"]] == [("created", None), ("out", "Beto"), ("closed", "Carla")]


def test_detalhe_de_aplicativo_e_troco_do_motoboy(db):
    db.orders.docs.append(fechado("n", external_source="nostfood", address="Rua X, 5, casa, Vila, São Carlos", delivery_zone=None,
                                  customer_address={"street": "Rua X", "number": "5", "complement": "casa",
                                                    "neighborhood": "Vila", "city": "São Carlos", "cep": "13560-000"}))
    d = call("GET", "/api/order-history/n", token_for("carla"))[1]
    assert (d["address"]["street"], d["address"]["neighborhood"], d["address"]["city"]) == ("Rua X, 5", "Vila", "São Carlos")
    linhas = H.pagamentos({"total": 73.0}, [{"method": "cash", "amount": 100.0, "created_by_name": "Ana"}])
    assert (linhas[0]["amount"], linhas[0]["change"]) == (100.0, 27.0)


def test_pedido_aberto_nao_abre_no_historico(db):
    db.orders.docs.append(site())
    assert call("GET", "/api/order-history/s11", token_for("carla"))[0] == 404


def test_pedido_antigo_acha_o_nome_pela_conta_e_avisa_dado_apagado(db):
    antigo = fechado("a", closed_by_name=None, personal_data_removed_at=iso())
    antigo.pop("address")
    db.orders.docs.append(antigo)
    assert lista()[1]["orders"][0]["closed_by"] == "Carla"
    d = call("GET", "/api/order-history/a", token_for("carla"))[1]
    assert d["address"]["removed"] is True and d["address"]["street"] is None


# ---------------------------------------------------------------- "Já fechado por"
def test_texto_do_ja_fechado():
    agora = datetime(2026, 12, 31, 1, 0, tzinfo=timezone.utc)  # 30/12 às 22:00
    o = {"is_closed": True, "status": "delivered", "closed_at": "2026-12-31T00:43:00+00:00", "closed_by_name": "Carla"}
    assert fechamento.ja_fechado(o, agora) == "Já fechado por Carla às 21:43"
    assert fechamento.ja_fechado({**o, "closed_at": "2026-12-29T23:00:00+00:00"}, agora) == "Já fechado por Carla em 29/12 às 20:00"
    assert fechamento.ja_fechado({**o, "closed_by_name": None}, agora) == "Já fechado às 21:43"
    assert fechamento.ja_fechado({**o, "status": "cancelled", "cancelled_by_name": "nostfood"}, agora) == "Já cancelado por NostFood às 21:43"


PIX = {"payments": [{"method": "pix", "amount": 48.0}]}


def test_segundo_caixa_ve_quem_fechou(db):
    db.orders.docs.append(site())
    assert call("POST", "/api/orders/s11/close", token_for("carla"), body=PIX)[0] == 200
    status, corpo = call("POST", "/api/orders/s11/close", token_for("beto"), body=PIX)
    assert status == 409 and corpo["detail"].startswith("Já fechado por Carla às ")
    assert len(db.payments.docs) == 1 and db.cash_registers.docs[0]["total_sales"] == 48.0
    assert db.orders.docs[0]["closed_by_name"] == "Carla"
    for metodo, rota, corpo in [("POST", "delivery/return", {}), ("POST", "delivery/dispatch", {}), ("POST", "complete-online", {}),
                                ("PATCH", "cancel", {"reason": "x"})]:
        st, r = call(metodo, f"/api/orders/s11/{rota}", token_for("ana"), body=corpo)
        assert st in (400, 409) and r["detail"].startswith("Já fechado por Carla às "), (rota, st, r)


def ao_mesmo_tempo(*chamadas):
    async def rodar():
        return await asyncio.gather(*[c() for c in chamadas], return_exceptions=True)
    r = asyncio.run(rodar())
    return [x for x in r if not isinstance(x, Exception)], [x for x in r if isinstance(x, HTTPException)]


CARLA, BETO = ({"id": i, "name": i.title(), "role": "cashier"} for i in ("carla", "beto"))


@pytest.mark.parametrize("pedido,fechar", [
    (site(origin="ifood", platform="ifood"), lambda u: server.complete_online_order("s11", current_user=u)),
    (site(payment_method="cash", delivery_out_at=iso(0.5), delivery_cash={
        "status": "out", "change_amount": 0, "out_register_id": "r1", "total": 48.0}),
     lambda u: server.confirm_delivery_cash_return("s11", None, current_user=u)),
    (site(), lambda u: server.close_order("s11", PIX, current_user=u)),
])
def test_dois_caixas_juntos_um_fecha_e_o_estoque_baixa_uma_vez(db, pedido, fechar, monkeypatch):
    import copy
    db.orders.docs.append(copy.deepcopy(pedido))
    real = db.orders.find_one

    async def com_troca(*a, **k):  # os dois leem o pedido ainda aberto
        r = await real(*a, **k)
        await asyncio.sleep(0)
        return r

    monkeypatch.setattr(db.orders, "find_one", com_troca)
    certos, erros = ao_mesmo_tempo(lambda: fechar(CARLA), lambda: fechar(BETO))
    assert len(certos) == 1 and len(erros) == 1
    assert erros[0].status_code == 409 and erros[0].detail.startswith("Já fechado por "), erros[0].detail
    assert db.baixas == [("s11", "i1", 1)]


# ---------------------------------------------------------------- status dos itens (EM-0011)
def test_fechar_entrega_os_itens(db):
    db.orders.docs.append(site())
    assert call("POST", "/api/orders/s11/close", token_for("carla"), body=PIX)[0] == 200
    ester, suco = db.orders.docs[0]["items"]
    assert (ester["status"], ester["status_before_close"], ester["stock_deducted"]) == ("delivered", "preparing", True)
    assert "ready_at" not in ester  # não inventa tempo de preparo
    assert suco["status"] == "cancelled"


def test_cozinha_atrasada_nao_desfaz_o_entregue(db):
    db.orders.docs.append(fechado("a", items=[{"id": "i1", "product_id": "p1", "quantity": 1, "status": "delivered"}]))
    st, r = call("PUT", "/api/orders/a/item/i1/status", token_for("cris"), body={"status": "ready"})
    assert st == 409 and r["detail"].startswith("Já fechado por Carla")
    assert db.orders.docs[0]["items"][0]["status"] == "delivered"
