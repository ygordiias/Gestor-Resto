"""Estoque automático: baixa pelo nome (delivery, combo, adicionais), regras da casa, entrada por voz e nota. OFFLINE."""
import asyncio
import logging

import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

import estoque_auto
import estoque_nomes as en
import nostfood_integration as nf

# Nomes como estão no estoque da loja.
ESTOQUE = ["Coca-cola 2l", "Coca-cola ZERO 2l", "Coca-cola 350ml", "Coca-cola ZERO 350ml", "Coca-cola 600ml",
           "Coca-cola ZERO 600ml", "Monster Mango Loco", "Monster Original", "Fanta Laranja 2l", "Fanta Laranja 350ml",
           "Fanta Uva 2L", "Fanta Uva 350ml", "Monster Rosa", "Monster branco", "Monster zero", "Sprite 2l", "Tônica zero",
           "Sprite 350ml", "Schweppes 350ml", "Tônica", "Água 500ml", "Água c\\ Gás 500ml", "H2O Limoneto", "H2O Limão",
           "Guaraná Antartica 350ml"]
MASSA = [("Hamburguer 150g", "unit"), ("Pão Brioche", "unit"), ("Queijo Prato", "kg"), ("Batata", "kg")]


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs.extend({"id": f"u-{r}", "name": r, "email": f"{r}@x", "role": r, "is_active": True}
                           for r in ("superadmin", "waiter"))
    fake.stock.docs.extend({"id": n, "name": n, "stock_type": "finished_product", "quantity": 20, "unit": "unit",
                            "unit_cost": 0, "min_quantity": 0} for n in ESTOQUE)
    fake.stock.docs.extend({"id": n, "name": n, "stock_type": "raw_material", "quantity": 100, "unit": u,
                            "unit_cost": 0, "min_quantity": 0} for n, u in MASSA)
    fake.products.docs.extend({"id": f"p-{n}", "name": n, "type": t} for n, t in (
        ("Combo Amós", "food"), ("Batata Frita", "food"), ("Gideão", "food"), ('Abraão: O "pai da fé', "food"),
        ("Coca-cola Zero 2l", "drink"), ("Coca-cola 2l", "drink"), ("Água ", "drink"), ("Salomao - O Principe do Sabor", "food"),
        ("Salomao - O Rei do Sabor", "food")))
    monkeypatch.setattr(server, "db", fake)
    from db_indexes import ensure_indexes
    asyncio.run(ensure_indexes(fake, logging.getLogger("t")))
    return fake


def saldo(db, nome):
    return next(s["quantity"] for s in db.stock.docs if s["id"] == nome)


def app(nome, q=1, addons=(), obs=None):
    return {"id": "i", "unlinked": True, "product_id": "nostfood-unlinked:x", "external_name": nome, "product_name": nome,
            "quantity": q, "addons": [{"name": a, "quantity": 1} for a in addons], "observation": obs}


def tok(r="superadmin"):
    return token_for(f"u-{r}")


ITENS = [{"id": n, "name": n} for n in ESTOQUE]


@pytest.mark.parametrize("vendido,estoque", [
    ("Coca Cola 2l", "Coca-cola 2l"), ("Coca Cola Zero Lata 350ml", "Coca-cola ZERO 350ml"), ("Coca-Cola 350ml ", "Coca-cola 350ml"),
    ("Coca-Cola lata", "Coca-cola 350ml"), ("Schweppes Citrus Lata 350 Ml", "Schweppes 350ml"), ("Sprite 2 L", "Sprite 2l"),
    ("Agua Crystal 500Ml", "Água 500ml"), ("Água Crystal C/ Gás 500 Ml", "Água c\\ Gás 500ml"), ("Água ", "Água 500ml"),
    ("Monster Tradicional 473Ml", "Monster Original"), ("Monster Ultra White", "Monster branco"),
    ("H2O Limoneto 500ml", "H2O Limoneto"), ("Guaraná Antártica lata 350", "Guaraná Antartica 350ml"),
    ("Coca-Cola Zero 2L", "Coca-cola ZERO 2l"), ("Água tonica antartica", "Tônica"), ("Coca Cola Zero 600ml", "Coca-cola ZERO 600ml"),
    ("Fanta 350ml", None), ("Suco de Laranja", None), ("Coca", None), ("Energético Monster Pipeline Punch 473ml", None),
    ("Pedido manual", None), ("Batata Frita- Média", None)])
def test_nome_do_app_acha_o_estoque(vendido, estoque):
    achado = en.casar(vendido, ITENS)
    assert (achado["name"] if achado else None) == estoque


def test_produto_pelo_nome():
    prods = [{"name": n} for n in ("Gideão", 'Abraão: O "pai da fé', "Salomao - O Principe do Sabor", "Salomao - O Rei do Sabor",
                                   "Batata Frita", "Batata Frita- Média ")]
    nome = lambda x: (en.casar_produto(x, prods) or {}).get("name")
    assert nome("Gideão - Coragem em cada Mordida") == "Gideão"
    assert nome("Abraão") == nome("Abraão - O Pai da Fé") == 'Abraão: O "pai da fé'
    assert nome("Salomão - O Principe do Sabor") == "Salomao - O Principe do Sabor"
    assert nome("Salomão") is None and nome("Batata Frita- individual") is None and nome("Pedido manual") is None


@pytest.mark.parametrize("obs,saiu", [
    (None, "Coca-cola 350ml"), ("Sem molho e sem maionese", "Coca-cola 350ml"), ("coca zero", "Coca-cola ZERO 350ml"),
    ("Coca zero de refrigerante", "Coca-cola ZERO 350ml"), ("o refrigerante c poder manda guaraná Antarctica", "Guaraná Antartica 350ml"),
    ("Fanta laranja ou Fanta uva ou sprite.", "Coca-cola 350ml")])
def test_combo_amos_baixa_um_refri(db, obs, saiu):
    item = app("Combo Amós", 2, obs=obs)
    assert asyncio.run(nf.safe_deduct({"id": "o"}, item)) and item["stock_deducted"] and not item["stock_pending"]
    assert saldo(db, saiu) == 18 and sum(s["quantity"] for s in db.stock.docs) == 25 * 20 + 4 * 100 - 2
    asyncio.run(server.restore_item_stock(item, 2))
    assert saldo(db, saiu) == 20


def test_guarana_sem_marca_tambem_serve(db):
    item = app("Combo Amós", obs="Se o refrigerante puder ser guaraná, agradeço")
    asyncio.run(nf.safe_deduct({"id": "o"}, item))
    assert saldo(db, "Guaraná Antartica 350ml") == 19


def test_regra_da_casa_carne_e_pao(db):
    assert call("PUT", "/api/estoque/consumo", token=tok(), body={"nome": "Combo Amós", "refri": True, "partes": [
        {"stock_item_id": "Hamburguer 150g", "quantidade": 1}, {"stock_item_id": "Pão Brioche", "quantidade": 1}]})[0] == 200
    asyncio.run(nf.safe_deduct({"id": "o"}, app("Combo Amós", 3)))
    assert (saldo(db, "Hamburguer 150g"), saldo(db, "Pão Brioche"), saldo(db, "Coca-cola 350ml")) == (97, 97, 17)
    # O mesmo lanche vendido no salão (sem acento no cadastro) segue a mesma regra.
    asyncio.run(server.deduct_item_stock({"product_id": "p-Combo Amós", "product_name": "Combo Amós"}, 1))
    assert saldo(db, "Pão Brioche") == 96
    assert call("PUT", "/api/estoque/consumo", token=tok(), body={"nome": "X", "partes": [{"stock_item_id": "nao", "quantidade": 1}]})[0] == 422


def test_receita_e_regra_nao_baixam_em_dobro(db):
    db.recipes.docs.append({"product_id": "p-Gideão", "ingredients": [{"stock_item_id": "Pão Brioche", "quantity": 1, "unit": "un"}]})
    call("PUT", "/api/estoque/consumo", token=tok(), body={"nome": "Gideão", "partes": [
        {"stock_item_id": "Pão Brioche", "quantidade": 1}, {"stock_item_id": "Hamburguer 150g", "quantidade": 2}]})
    asyncio.run(server.deduct_item_stock({"product_id": "p-Gideão", "product_name": "Gideão"}, 1))
    assert (saldo(db, "Pão Brioche"), saldo(db, "Hamburguer 150g")) == (99, 98)
    asyncio.run(nf.safe_deduct({"id": "o"}, app("Gideão - Coragem em cada Mordida")))
    assert (saldo(db, "Pão Brioche"), saldo(db, "Hamburguer 150g")) == (98, 96)


def test_adicional_do_app_baixa_batata_e_refri(db):
    call("PUT", "/api/estoque/consumo", token=tok(), body={"nome": "Batata frita", "partes": [{"stock_item_id": "Batata", "quantidade": 0.1}]})
    item = app("Abraão", 2, addons=["+ Batata frita + Coca-Cola lata"])
    asyncio.run(nf.safe_deduct({"id": "o"}, item))
    assert saldo(db, "Batata") == 99.8 and saldo(db, "Coca-cola 350ml") == 18


def test_bebida_do_salao_sem_ligacao_e_com_ligacao(db):
    asyncio.run(server.deduct_item_stock({"product_id": "p-Coca-cola Zero 2l", "product_name": "Coca-cola Zero 2l"}, 1))
    assert saldo(db, "Coca-cola ZERO 2l") == 19
    next(s for s in db.stock.docs if s["id"] == "Coca-cola 2l")["product_id"] = "p-Coca-cola 2l"
    asyncio.run(server.deduct_item_stock({"product_id": "p-Coca-cola 2l", "product_name": "Coca-cola 2l"}, 1))
    assert saldo(db, "Coca-cola 2l") == 19  # só uma vez


def test_nome_desconhecido_continua_pendente_e_teste_nao_mexe(db):
    item = app("Pedido manual")
    assert asyncio.run(nf.safe_deduct({"id": "o"}, item)) is False and item["stock_pending"]
    asyncio.run(nf.safe_deduct({"id": "o", "is_test": True}, app("Combo Amós")))
    assert saldo(db, "Coca-cola 350ml") == 20


# ------------------------------------------------------------------ fala
@pytest.mark.parametrize("texto,esperado", [
    ("comprei 24 de Guaraná Antarctica 12 de monster mongoloko e 30 de Coca lata zero",
     [("Guaraná Antartica 350ml", 24), ("Monster Mango Loco", 12), ("Coca-cola ZERO 350ml", 30)]),
    ("duzentos pães brioche e vinte e quatro coca lata", [("Pão Brioche", 200), ("Coca-cola 350ml", 24)]),
    ("6 coca 2 litros, 6 fanta uva 2 litros e uma dúzia de coca 600", [("Coca-cola 2l", 6), ("Fanta Uva 2L", 6), ("Coca-cola 600ml", 12)]),
    ("pão brioche 200\nhamburguer 150g 100", [("Pão Brioche", 200), ("Hamburguer 150g", 100)]),
    ("2 fardos de 12 de sprite lata", [("Sprite 350ml", 24)]), ("cento e cinquenta hambúrguer de 150 gramas", [("Hamburguer 150g", 150)]),
    ("5 quilos e meio de nada", None), ("3 kg de queijo prato", [("Queijo Prato", 3)]), ("500 gramas de queijo prato", [("Queijo Prato", 0.5)]),
    ("mil e duzentos pão brioche", [("Pão Brioche", 1200)])])
def test_entende_a_lista_falada(db, texto, esperado):
    st, r = call("POST", "/api/estoque/entradas/interpretar", token=tok(), body={"texto": texto})
    assert st == 200
    if esperado:
        assert [(x["stock_item_id"], x["quantidade"]) for x in r["linhas"]] == esperado


def test_fardo_sem_conta_e_item_desconhecido_pedem_conferencia(db):
    _, r = call("POST", "/api/estoque/entradas/interpretar", token=tok(), body={"texto": "2 fardos de coca lata, 5 detergente"})
    a, b = r["linhas"]
    assert a["stock_item_id"] == "Coca-cola 350ml" and a["quantidade"] is None and a["conferir"]
    assert b["stock_item_id"] is None and b["conferir"]
    _, r = call("POST", "/api/estoque/entradas/interpretar", token=tok(), body={"texto": "10 kg de hamburguer 150g"})
    assert r["linhas"][0]["quantidade"] is None and "Digite" in r["linhas"][0]["aviso"]


def test_entrada_soma_custo_medio_nao_repete_e_desfaz(db):
    corpo = {"request_id": "req-0001", "origem": "nota", "linhas": [
        {"stock_item_id": "Pão Brioche", "quantidade": 200, "custo_total": 390, "nome_lido": "PAO BRIOCHE PCT 4", "quantidade_lida": 50}]}
    for _ in range(2):
        st, e = call("POST", "/api/estoque/entradas", token=tok(), body=corpo)
        assert st == 200
    assert saldo(db, "Pão Brioche") == 300
    pao = next(s for s in db.stock.docs if s["id"] == "Pão Brioche")
    assert pao["unit_cost"] == 1.95
    # Aprendeu: 1 na nota = 4 no estoque.
    _, r = call("POST", "/api/estoque/entradas/interpretar", token=tok(),
                body={"itens": [{"nome": "PAO BRIOCHE PCT 4", "quantidade": 10, "unidade": "PC", "valor_total": 90}]})
    assert r["linhas"][0]["quantidade"] == 40 and not r["linhas"][0]["conferir"]
    call("POST", "/api/estoque/entradas", token=tok(), body={"request_id": "req-0002", "linhas": [
        {"stock_item_id": "Pão Brioche", "quantidade": 100, "custo_total": 235}]})
    assert next(s for s in db.stock.docs if s["id"] == "Pão Brioche")["unit_cost"] == 2.05  # (300×1,95 + 235) / 400
    assert call("POST", "/api/estoque/entradas/req-0002/desfazer", token=tok())[0] == 200
    assert call("POST", "/api/estoque/entradas/req-0002/desfazer", token=tok())[0] == 409
    pao = next(s for s in db.stock.docs if s["id"] == "Pão Brioche")
    assert (pao["quantity"], pao["unit_cost"]) == (300, 1.95)


def test_lista_o_que_cada_venda_baixa(db):
    db.orders.docs.append({"id": "o", "created_at": estoque_auto._agora(), "items": [app("Combo Amós", 5), app("Pedido manual", 1),
                                                                                    app("Coca Cola 2l", 2)]})
    st, r = call("GET", "/api/estoque/consumo", token=tok())
    assert st == 200 and r["refri_padrao"] == "Coca-cola 350ml"
    por = {x["nome"]: x for x in r["linhas"]}
    assert r["linhas"][0]["nome"] == "Pedido manual"  # o que não baixa nada vem primeiro
    assert por["Combo Amós"]["refri"] and por["Combo Amós"]["vendidos"] == 5
    assert por["Coca Cola 2l"]["baixa"][0]["id"] == "Coca-cola 2l"


@pytest.mark.parametrize("m,r", [("GET", "/api/estoque/consumo"), ("PUT", "/api/estoque/consumo"), ("GET", "/api/estoque/entradas"),
                                 ("POST", "/api/estoque/entradas"), ("POST", "/api/estoque/entradas/interpretar")])
def test_garcom_nao_mexe(db, m, r):
    assert call(m, r, token=tok("waiter"))[0] == 403


def test_ligar_o_produto_depois_nao_devolve_em_dobro(db):
    next(s for s in db.stock.docs if s["id"] == "Coca-cola 2l")["product_id"] = "p-Coca-cola 2l"
    item = app("Coca Cola 2l")
    asyncio.run(nf.safe_deduct({"id": "o"}, item))
    item.update({"unlinked": False, "product_id": "p-Coca-cola 2l"})
    asyncio.run(server.restore_item_stock(item, 1))
    assert saldo(db, "Coca-cola 2l") == 20
