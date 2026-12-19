"""Destaque no site: carrossel do topo da loja (Cardápio > Editar > "Destaque no site" + texto do selo).

- Sem produto marcado: o cardápio público não traz destaque (o carrossel não aparece).
- Produto marcado: vem com featured=True e o texto do selo (vazio = "DESTAQUE").
- Selo com no máximo 20 letras; espaços repetidos somem.
Teste OFFLINE (banco falso em memória).
Rodar: cd backend && python -m pytest tests/test_destaque_site.py
"""
import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

ADMIN = {"id": "u-admin", "name": "Admin", "email": "admin@x", "role": "admin", "is_active": True}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs.append(dict(ADMIN))
    fake.categories.docs.append({"id": "c1", "name": "Lanches", "type": "food"})
    fake.products.docs += [
        {"id": "p-amos", "name": "Amós", "price": 30.0, "type": "food", "category_id": "c1", "is_available": True},
        {"id": "p-davi", "name": "Davi", "price": 28.0, "type": "food", "category_id": "c1", "is_available": True},
    ]
    monkeypatch.setattr(server, "db", fake)
    return fake


def editar(body, pid="p-amos"):
    return call("PUT", f"/api/products/{pid}", token=token_for(ADMIN["id"]), body=body)


def cardapio():
    status, body = call("GET", "/api/public/cardapio")
    assert status == 200
    return {p["id"]: p for p in body["products"]}


def test_sem_produto_marcado_nada_e_destaque(db):
    produtos = cardapio()
    assert not any(p["featured"] for p in produtos.values())
    assert all(p["featured_label"] is None for p in produtos.values())


def test_produto_marcado_vem_com_o_texto_do_selo(db):
    assert editar({"site_featured": True, "site_featured_label": "  PROMOÇÃO   DO DIA "})[0] == 200
    p = cardapio()["p-amos"]
    assert p["featured"] is True and p["featured_label"] == "PROMOÇÃO DO DIA"
    assert cardapio()["p-davi"]["featured"] is False


def test_selo_vazio_usa_destaque_e_desmarcar_tira_do_carrossel(db):
    editar({"site_featured": True, "site_featured_label": ""})
    assert cardapio()["p-amos"]["featured_label"] == "DESTAQUE"
    editar({"site_featured": False})
    assert cardapio()["p-amos"]["featured"] is False


def test_selo_longo_e_recusado(db):
    status, body = editar({"site_featured": True, "site_featured_label": "X" * 21})
    assert status == 422 and "20 letras" in body["detail"]
    assert "site_featured" not in next(p for p in db.products.docs if p["id"] == "p-amos")


def test_so_true_de_verdade_liga_o_destaque(db):
    editar({"site_featured": "sim"})
    assert cardapio()["p-amos"]["featured"] is False


def test_criar_produto_ja_em_destaque(db):
    body = {"name": "Sansão", "price": 32.0, "type": "food", "category_id": "c1",
            "site_featured": True, "site_featured_label": "NOVO"}
    status, criado = call("POST", "/api/products", token=token_for(ADMIN["id"]), body=body)
    assert status == 200
    novo = cardapio()[criado["id"]]
    assert novo["featured"] is True and novo["featured_label"] == "NOVO"
