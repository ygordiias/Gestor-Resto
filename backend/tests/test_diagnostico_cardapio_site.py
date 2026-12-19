"""backend/scripts/diagnostico_cardapio_site.py: suspeitas do cardápio da loja, somente leitura.

Teste OFFLINE com banco falso que FALHA em qualquer tentativa de escrita.
Rodar: cd backend && python -m pytest tests/test_diagnostico_cardapio_site.py
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import diagnostico_cardapio_site as dc  # noqa: E402

FOTO = "https://images.unsplash.com/photo-1608270586620-248524c67de9?w=400"
CATEGORIAS = [{"id": "l", "name": "Lanches"}, {"id": "a", "name": "Adicionais"}, {"id": "b", "name": "Bebidas"}]


def p(pid, nome, preco=10, cat="l", **extra):
    return {"id": pid, "name": nome, "price": preco, "category_id": cat, "is_available": True, **extra}


PRODUTOS = [
    p("davi", "Davi", 34, option_groups=[{"options": [{"id": "1", "name": "Bacon", "product_id": "bacon"},
                                                      {"id": "2", "name": "Creme de alho"}]}]),
    p("bacon", "Bacon", 4), p("alface", "Alface", 2, "a"), p("carne", "Carne 150g", 9), p("creme", "Creme de Alho", 3),
    p("xbacon", "X-Bacon da Casa", 30),
    p("heineken", "Heineken", 14.9, "b", image_url=FOTO), p("pudim", "Pudim", 12), p("t", "Produto teste", 1),
    p("onion1", "Onion Rings", 22.9), p("onion2", "Onion  rings", 25, site_visible=False),
    p("contra", "Contra file", 18), p("arroz", "arroz", 6), p("ex", "Mojito", 24.9, deleted=True),
]
ESTOQUE = [{"name": "Contra filé"}]


class SoLeitura:
    def __init__(self, docs):
        self._docs = docs

    def find(self, query, projection):
        return [{k: v for k, v in d.items() if projection.get(k)} for d in self._docs]

    def __getattr__(self, nome):
        raise AssertionError(f"escrita ou leitura não prevista: {nome}")


class Banco:
    products, categories, stock = SoLeitura(PRODUTOS), SoLeitura(CATEGORIAS), SoLeitura(ESTOQUE)

    def __getattr__(self, nome):
        raise AssertionError(f"coleção não prevista: {nome}")


@pytest.fixture
def r():
    return dc.analisar(*dc.ler(Banco()))


def ids(lista):
    return {x["id"] for x in lista}


def test_adicionais(r):
    assert ids(r["adicionais_escondidos"]) == {"bacon", "alface"}
    assert ids(r["adicionais_visiveis"]) == {"carne", "creme"}  # X-Bacon é lanche


def test_produtos_de_teste_com_o_motivo(r):
    porque = {x["id"]: x["porque"] for x in r["teste"]}
    assert set(porque) == {"heineken", "pudim", "t", "onion1", "onion2"}
    assert "mesma foto e mesmo preço" in porque["heineken"] and "só o nome" in porque["pudim"]


def test_itens_internos(r):
    assert ids(r["internos"]) == {"contra", "arroz"}


def test_duplicados_ignoram_maiuscula_e_espaco(r):
    assert [ids(g) for g in r["duplicados"]] == [{"onion1", "onion2"}]


def test_sem_acento_com_sugestao(r):
    assert [(x["id"], x["porque"]) for x in r["sem_acento"]] == [("contra", "sugestão: Contra filé")]


@pytest.mark.parametrize("nome,certo", [("SUCO DE LIMAO", "SUCO DE LIMÃO"), ("Sansao", "Sansão"),
                                        ("Filé à Parmegiana", None), ("Batata frita", None), (None, None)])
def test_acento_sugerido(nome, certo):
    assert dc.acento_sugerido(nome) == certo


def test_excluido_fica_de_fora_e_o_texto_diz_que_nada_mudou(r):
    linhas = []
    dc.imprimir(r, linhas.append)
    texto = "\n".join(linhas)
    assert "Mojito" not in texto and "Nada foi alterado no banco" in texto
    assert r["total"] == 13


def test_so_comandos_de_leitura_no_codigo():
    codigo = open(dc.__file__, encoding="utf-8").read()
    for escrita in ("insert_", "update_", "delete_", "replace_", "bulk_write", "drop", "create_index", "$out", "$merge"):
        assert escrita not in codigo


def test_sem_variaveis_nao_conecta(monkeypatch):
    monkeypatch.delenv("MONGO_URL", raising=False)
    assert dc.main() == 2
