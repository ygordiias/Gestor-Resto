"""O que aparece na loja online: chave "Mostrar na loja online" e adicionais nunca sozinhos.

Teste OFFLINE (banco falso em memória).
Rodar: cd backend && python -m pytest tests/test_loja_visivel.py
"""
import pytest

import site_catalog
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

ADMIN = {"id": "u-admin", "name": "Admin", "email": "admin@x", "role": "admin", "is_active": True}
CAIXA = {"id": "u-caixa", "name": "Caixa", "email": "caixa@x", "role": "cashier", "is_active": True}


def produto(pid, nome, cat="c-lan", **extra):
    return {"id": pid, "name": nome, "price": 10.0, "type": "food", "category_id": cat, "is_available": True, **extra}


def escolha(pid, nome="Bacon"):
    return [{"id": "g1", "name": "Adicionais", "required": False, "max": 1, "show_if": None,
             "options": [{"id": f"o-{pid}", "name": nome, "price": 4.0, "product_id": pid}]}]


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA)]
    fake.categories.docs += [{"id": "c-lan", "name": "Lanches"}, {"id": "c-adi", "name": "Adicionais"},
                             {"id": "c-int", "name": "Cozinha"}]
    fake.products.docs += [
        produto("p-davi", "Davi", option_groups=escolha("p-bacon")),   # sem o campo site_visible: aparece
        produto("p-bacon", "Bacon"),                                  # ligado como escolha do Davi
        produto("p-alface", "Alface", "c-adi"),                       # categoria de adicionais
        produto("p-arroz", "arroz", "c-int", site_visible=False),     # chave desligada
        produto("p-jonas", "Jonas", site_visible=True),
    ]
    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.store_hours, "status", lambda *a, **k: {"is_open": True, "label": ""})
    return fake


def cardapio():
    status, body = call("GET", "/api/public/cardapio")
    assert status == 200
    return body


def na_loja():
    return {p["name"] for p in cardapio()["products"]}


def editar(pid, body):
    return call("PUT", f"/api/products/{pid}", token_for(ADMIN["id"]), body)


def pedir(pid, choices=None):
    return call("POST", "/api/public/pedido", body={
        "customer_name": "Ana", "customer_phone": "16999990000", "delivery_type": "retirada", "payment_method": "cash",
        "items": [{"product_id": pid, "name": "x", "price": 1, "quantity": 1, "choices": choices or {}}]})


def test_so_aparece_quem_esta_ligado_e_nao_e_adicional(db):
    assert na_loja() == {"Davi", "Jonas"}


def test_adicional_continua_dentro_do_lanche(db):
    davi = next(p for p in cardapio()["products"] if p["name"] == "Davi")
    assert [o["name"] for o in davi["option_groups"][0]["options"]] == ["Bacon"]


def test_categoria_sem_produto_na_loja_nao_vira_aba(db):
    assert [c["name"] for c in cardapio()["categories"]] == ["Lanches"]


def test_resposta_publica_nao_ganha_campo_interno(db):
    for p in cardapio()["products"]:
        assert "site_visible" not in p and "product_id" not in str(p["option_groups"])


def test_chave_liga_e_desliga(db):
    assert editar("p-jonas", {"site_visible": False})[0] == 200
    assert na_loja() == {"Davi"}
    assert editar("p-jonas", {"site_visible": True})[0] == 200
    assert "Jonas" in na_loja()


def test_adicional_nao_aparece_sozinho_nem_com_a_chave_ligada(db):
    editar("p-bacon", {"site_visible": True})
    editar("p-alface", {"site_visible": True})
    assert na_loja() == {"Davi", "Jonas"}


def test_deixou_de_ser_escolha_volta_a_aparecer(db):
    editar("p-davi", {"option_groups": []})
    assert "Bacon" in na_loja()


def test_lanche_excluido_nao_prende_o_adicional_e_lanche_pausado_prende(db):
    davi = next(p for p in db.products.docs if p["id"] == "p-davi")
    davi["is_available"] = False
    assert na_loja() == {"Jonas"}
    davi.update(is_available=True, deleted=True)
    assert na_loja() == {"Jonas", "Bacon"}


@pytest.mark.parametrize("valor", ["sim", 1, None])
def test_chave_so_aceita_verdadeiro_ou_falso(db, valor):
    assert editar("p-jonas", {"site_visible": valor})[0] == 422
    assert "Jonas" in na_loja()


def test_produto_novo_nasce_na_loja_e_pode_nascer_fora(db):
    base = {"name": "Elias", "price": 30, "type": "food", "category_id": "c-lan"}
    status, novo = call("POST", "/api/products", token_for(ADMIN["id"]), base)
    assert status == 200 and novo["site_visible"] is True
    call("POST", "/api/products", token_for(ADMIN["id"]), {**base, "name": "Interno", "site_visible": False})
    assert na_loja() == {"Davi", "Jonas", "Elias"}


@pytest.mark.parametrize("pid", ["p-bacon", "p-alface", "p-arroz"])
def test_pedido_recusa_item_fora_da_loja(db, pid):
    status, body = pedir(pid)
    assert status == 400 and body["detail"] == "Produto indisponível no cardápio"
    assert db.orders.docs == []


def test_pedido_do_lanche_com_o_adicional_funciona(db):
    status, body = pedir("p-davi", {"g1": ["o-p-bacon"]})
    assert status == 200 and body["total"] == 14.0


def test_gestor_sabe_o_que_aparece_e_por_que_nao(db):
    editar("p-jonas", {"is_available": False})
    status, v = call("GET", "/api/products/site-visibility", token_for(ADMIN["id"]))
    assert status == 200
    assert v["p-davi"] == {"visible": True, "reason": None, "used_in": []}
    assert v["p-bacon"] == {"visible": False, "reason": "adicional", "used_in": ["Davi"]}
    assert {k: v[k]["reason"] for k in ("p-alface", "p-arroz", "p-jonas")} == {
        "p-alface": "categoria_adicionais", "p-arroz": "desligado", "p-jonas": "indisponivel"}
    assert {pid for pid, x in v.items() if x["visible"]} == {p["id"] for p in cardapio()["products"]}
    assert call("GET", "/api/products/site-visibility", token_for(CAIXA["id"]))[0] == 403


def test_salao_continua_vendo_tudo(db):
    _, produtos = call("GET", "/api/products", token_for(CAIXA["id"]))
    assert len(produtos) == 5


@pytest.mark.parametrize("nome,adicional", [
    ("Adicionais", True), ("ADICIONAL", True), ("Acréscimos", True), ("Extras", True), ("Complementos", True),
    ("Lanches", False), ("Extraordinários", False), ("Bebidas", False), (None, False)])
def test_categoria_de_adicionais_pelo_nome(nome, adicional):
    assert site_catalog.is_addon_category(nome) is adicional
