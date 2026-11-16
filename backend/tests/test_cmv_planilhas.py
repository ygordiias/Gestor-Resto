"""backend/scripts/exportar_cardapio_cmv.py e importar_cmv.py.

Teste OFFLINE com banco falso: dá ERRO em qualquer delete/replace/drop e
simula transação (tudo ou nada).
Rodar: cd backend && python -m pytest tests/test_cmv_planilhas.py
"""
import copy
import csv
import json
import os
import sys

import pytest
from pymongo.errors import OperationFailure

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import exportar_cardapio_cmv as exp  # noqa: E402
import importar_cmv as imp  # noqa: E402


# ------------------------------------------------------------------ banco falso
class _Res:
    def __init__(self, n):
        self.matched_count = self.modified_count = n


class Store:
    def __init__(self, data):
        self.data = data
        self.unsupported = False
        self.writes = []


class Txn:
    def __init__(self, s):
        self.s = s

    def __enter__(self):
        self.s.working = copy.deepcopy(self.s.store.data)
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.s.store.data = self.s.working
        self.s.working = None
        return False


class Session:
    def __init__(self, store):
        self.store, self.working = store, None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def start_transaction(self):
        return Txn(self)


class Collection:
    def __init__(self, store, name):
        self.store, self.name = store, name

    def _docs(self, session):
        if session is not None:
            if self.store.unsupported:
                raise OperationFailure("Transaction numbers are only allowed on a replica set member or mongos", code=20)
            return session.working.setdefault(self.name, [])
        return self.store.data.setdefault(self.name, [])

    def find(self, query=None, projection=None, session=None):
        q = query or {}
        return [copy.deepcopy(d) for d in self._docs(session) if all(d.get(k) == v for k, v in q.items())]

    def find_one(self, query=None, projection=None, session=None):
        found = self.find(query, projection, session=session)
        return found[0] if found else None

    def insert_many(self, docs, session=None):
        self.store.writes.append((self.name, "insert_many"))
        self._docs(session).extend(copy.deepcopy(docs))

    def update_one(self, query, update, session=None):
        self.store.writes.append((self.name, "update_one"))
        for d in self._docs(session):
            if all(d.get(k) == v for k, v in query.items()):
                d.update(copy.deepcopy(update.get("$set", {})))
                return _Res(1)
        return _Res(0)

    def __getattr__(self, name):
        raise AssertionError(f"operação proibida no banco: {self.name}.{name}")


class DB:
    def __init__(self, store):
        self.store = store

    def __getattr__(self, name):
        if name in ("orders", "payments", "users", "customers"):
            raise AssertionError(f"script não pode ler {name}")
        return Collection(self.store, name)


class Client:
    def __init__(self, store):
        self.store = store

    def __getitem__(self, name):
        return DB(self.store)

    def start_session(self):
        return Session(self.store)

    def close(self):
        pass


# ------------------------------------------------------------------ dados
@pytest.fixture
def store():
    return Store({
        "categories": [{"id": "c1", "name": "Lanches"}, {"id": "c2", "name": "Bebidas"}],
        "products": [
            {"id": "p1", "name": "X-Burger", "category_id": "c1", "price": 30.0, "cost": 0},
            {"id": "p2", "name": "Refrigerante Lata", "category_id": "c2", "price": 6.0, "cost": 0},
            {"id": "p3", "name": "Batata", "category_id": "c1", "price": 15.0, "cost": 0},
            {"id": "p4", "name": "Suco", "category_id": "c2", "price": 8.0, "cost": 2.5},
        ],
        "stock": [
            {"id": "s1", "name": "Pão", "unit": "unit", "unit_cost": 1.0, "quantity": 10},
            {"id": "s2", "name": "Carne moída", "unit": "kg", "unit_cost": 40.0, "quantity": 5},
            {"id": "s3", "name": "Óleo", "unit": "liter", "unit_cost": 10.0, "quantity": 2},
        ],
        "recipes": [{"id": "r4", "product_id": "p4", "ingredients": []}],
        "technical_sheets": [{"id": "t1", "product_id": "p1", "ingredients": [
            {"name": "Pão", "quantity": "1 un"},
            {"name": "carne moida", "quantity": "150g"},
            {"name": "Queijo", "quantity": "2 fatias"},
        ]}],
    })


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("MONGO_URL", "mongodb://teste-offline:1")
    monkeypatch.setenv("DB_NAME", "teste")


def _ler(caminho):
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def _escrever(caminho, colunas, linhas):
    with open(caminho, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=colunas, delimiter=";")
        w.writeheader()
        for li in linhas:
            w.writerow({c: li.get(c, "") for c in colunas})


def _exportar(store, pasta, *extra):
    return exp.main(["--pasta", str(pasta), "--linhas-novas", "3", *extra], client_factory=lambda *a, **k: Client(store))


def _importar(store, pasta, tmp_path, *extra, confirm=imp.CONFIRMACAO):
    return imp.main(["--pasta", str(pasta), "--backup-dir", str(tmp_path / "bk"), *extra],
                    client_factory=lambda *a, **k: Client(store), entrada=lambda _: confirm)


# ------------------------------------------------------------------ exportação
def test_exporta_somente_leitura(store, env, tmp_path):
    antes = copy.deepcopy(store.data)
    assert _exportar(store, tmp_path / "out") == 0
    assert store.writes == [] and store.data == antes
    prods = {r["product_id"]: r for r in _ler(tmp_path / "out" / "produtos.csv")}
    assert prods["p1"]["categoria"] == "Lanches"
    assert prods["p1"]["preco_venda"] == "30,00"
    assert prods["p1"]["tem_ficha_tecnica"] == "sim" and prods["p1"]["tem_receita"] == "não"
    assert prods["p4"]["tem_receita"] == "sim" and prods["p4"]["custo_manual_atual"] == "2,50"
    assert all(r["custo_manual_novo"] == "" for r in prods.values())
    ins = _ler(tmp_path / "out" / "insumos.csv")
    assert [r["insumo_id"] for r in ins] == ["s2", "s3", "s1", "", "", ""]
    assert {r["insumo_id"]: r["unidade"] for r in ins if r["insumo_id"]} == {"s1": "un", "s2": "kg", "s3": "l"}


def test_sugestao_da_ficha_marcada_a_conferir(store, env, tmp_path):
    _exportar(store, tmp_path)
    rec = _ler(tmp_path / "receitas_modelo.csv")
    assert {r["product_id"] for r in rec} == {"p1"}
    assert all(r["conferir"] == "A CONFERIR" for r in rec)
    por_nome = {r["insumo"]: r for r in rec}
    assert (por_nome["Pão"]["insumo_id"], por_nome["Pão"]["quantidade"], por_nome["Pão"]["unidade"]) == ("s1", "1", "un")
    assert (por_nome["carne moida"]["insumo_id"], por_nome["carne moida"]["quantidade"],
            por_nome["carne moida"]["unidade"]) == ("s2", "150", "g")
    # não inventa: "2 fatias" fica sem quantidade, insumo inexistente fica sem id
    assert por_nome["Queijo"]["quantidade"] == "" and por_nome["Queijo"]["insumo_id"] == ""
    assert "2 fatias" in por_nome["Queijo"]["observacao"]


def test_exportacao_nao_sobrescreve(store, env, tmp_path):
    assert _exportar(store, tmp_path) == 0
    assert _exportar(store, tmp_path) == 2
    assert _exportar(store, tmp_path, "--sobrescrever") == 0


def test_exportacao_recusa_pasta_no_repositorio(store, env):
    assert _exportar(store, exp.REPO_ROOT / "cmv_planilhas") == 2
    assert not (exp.REPO_ROOT / "cmv_planilhas").exists()


# ------------------------------------------------------------------ importação
@pytest.fixture
def planilhas(store, env, tmp_path):
    pasta = tmp_path / "pl"
    _exportar(store, pasta)
    prods = _ler(pasta / "produtos.csv")
    for r in prods:
        if r["product_id"] == "p2":
            r["custo_manual_novo"] = "3,20"
    _escrever(pasta / "produtos.csv", exp.COLS_PRODUTOS, prods)
    ins = [r for r in _ler(pasta / "insumos.csv") if r["insumo_id"]]
    for r in ins:
        if r["insumo_id"] == "s2":
            r["custo_por_unidade"] = "42,5"
    ins.append({"nome": "Queijo prato", "unidade": "kg", "custo_por_unidade": "50"})
    _escrever(pasta / "insumos.csv", exp.COLS_INSUMOS, ins)
    _escrever(pasta / "receitas_modelo.csv", exp.COLS_RECEITAS, [
        {"product_id": "p1", "produto": "X-Burger", "insumo": "Pão", "quantidade": "1", "unidade": "un"},
        {"produto": "x-burger", "insumo": "Carne Moída", "quantidade": "150", "unidade": "g"},
        {"produto": "X-Burger", "insumo": "queijo prato", "quantidade": "40", "unidade": "g"},
        {"produto": "Batata", "insumo_id": "s3", "quantidade": "50", "unidade": "ml"},
    ])
    return pasta


def test_simulacao_e_padrao_e_mostra_tudo(store, planilhas, tmp_path, capsys):
    antes = copy.deepcopy(store.data)
    assert _importar(store, planilhas, tmp_path) == 0
    assert store.writes == [] and store.data == antes
    out = capsys.readouterr().out
    assert "SIMULAÇÃO" in out and "DRY-RUN" in out
    assert "Refrigerante Lata: 0,00 -> 3,20" in out
    assert "Carne moída (kg): 40 -> 42,5" in out
    assert "Queijo prato (kg)" in out
    # 1 pão (1,00) + 0,150 kg x 42,5 (6,375) + 0,040 kg x 50 (2,00) = 9,375 -> 9,38
    assert "X-Burger: custo 9,38" in out
    assert "Batata: custo 0,50" in out
    assert not (tmp_path / "bk").exists()


def test_apply_grava_em_transacao_com_backup(store, planilhas, tmp_path):
    assert _importar(store, planilhas, tmp_path, "--apply") == 0
    d = store.data
    assert next(p for p in d["products"] if p["id"] == "p2")["cost"] == 3.2
    assert next(s for s in d["stock"] if s["id"] == "s2")["unit_cost"] == 42.5
    queijo = next(s for s in d["stock"] if s.get("name") == "Queijo prato")
    assert (queijo["unit"], queijo["unit_cost"], queijo["quantity"]) == ("kg", 50.0, 0.0)
    r1 = next(r for r in d["recipes"] if r["product_id"] == "p1")
    assert r1["ingredients"] == [
        {"stock_item_id": "s1", "quantity": 1.0, "unit": "unit"},
        {"stock_item_id": "s2", "quantity": 150.0, "unit": "gram"},
        {"stock_item_id": queijo["id"], "quantity": 40.0, "unit": "gram"},
    ]
    assert next(r for r in d["recipes"] if r["product_id"] == "p4")["ingredients"] == []  # intocada
    assert len(d["stock"]) == 4 and len(d["products"]) == 4  # nada apagado
    backups = list((tmp_path / "bk").glob("backup_cmv_*.json"))
    assert len(backups) == 1
    bk = json.loads(backups[0].read_text(encoding="utf-8"))
    assert bk["products_antes"][0]["cost"] == 0 and bk["stock_antes"][0]["unit_cost"] == 40.0
    assert bk["stock_criados_ids"] == [queijo["id"]]


def test_confirmacao_errada_nao_grava(store, planilhas, tmp_path):
    antes = copy.deepcopy(store.data)
    assert _importar(store, planilhas, tmp_path, "--apply", confirm="sim") == 1
    assert store.data == antes and store.writes == []


def test_sem_transacao_nao_grava(store, planilhas, tmp_path, capsys):
    store.unsupported = True
    antes = copy.deepcopy(store.data)
    assert _importar(store, planilhas, tmp_path, "--apply") == 1
    assert store.data == antes
    assert "não aceita transações" in capsys.readouterr().err


def _so_receitas(pasta, linhas):
    for n in ("produtos.csv", "insumos.csv"):
        (pasta / n).unlink(missing_ok=True)
    _escrever(pasta / "receitas_modelo.csv", exp.COLS_RECEITAS, linhas)


@pytest.mark.parametrize("linha, trecho", [
    ({"produto": "Batata", "insumo": "Óleo", "quantidade": "50", "unidade": "g"}, "unidade incompatível"),
    ({"produto": "Batata", "insumo": "Óleo", "quantidade": "50", "unidade": "xícara"}, "inválida"),
    ({"produto": "Batata", "insumo": "Óleo", "quantidade": "", "unidade": "ml"}, "maior que zero"),
    ({"produto": "Batata", "insumo": "Óleo", "quantidade": "1.500", "unidade": "ml"}, "ambíguo"),
    ({"produto": "Batata", "insumo": "Sal", "quantidade": "1", "unidade": "g"}, "não cadastrado"),
    ({"produto": "Pizza", "insumo": "Óleo", "quantidade": "1", "unidade": "ml"}, "não encontrado"),
    ({"product_id": "p3", "produto": "X-Burger", "insumo": "Óleo", "quantidade": "1", "unidade": "ml"}, "não bate"),
    ({"produto": "Suco", "insumo": "Óleo", "quantidade": "1", "unidade": "ml"}, "já tem receita"),
    ({"produto": "Batata", "insumo": "Óleo", "quantidade": "1", "unidade": "ml", "conferir": "A CONFERIR"}, "A CONFERIR"),
])
def test_receita_recusada_nao_grava_nada(store, env, tmp_path, capsys, linha, trecho):
    pasta = tmp_path / "pl"
    pasta.mkdir()
    _escrever(pasta / "produtos.csv", exp.COLS_PRODUTOS,
              [{"product_id": "p2", "nome": "Refrigerante Lata", "custo_manual_novo": "3"}])
    _escrever(pasta / "receitas_modelo.csv", exp.COLS_RECEITAS, [linha])
    antes = copy.deepcopy(store.data)
    assert _importar(store, pasta, tmp_path, "--apply") == 1
    assert store.data == antes and store.writes == []
    assert trecho in capsys.readouterr().err


def test_insumo_duplicado_recusado(store, env, tmp_path, capsys):
    pasta = tmp_path / "pl"
    pasta.mkdir()
    _escrever(pasta / "insumos.csv", exp.COLS_INSUMOS, [
        {"nome": "carne  moida", "unidade": "kg", "custo_por_unidade": "40"},
        {"nome": "Alface", "unidade": "un", "custo_por_unidade": "2"},
        {"nome": "ALFACE", "unidade": "un", "custo_por_unidade": "2"},
    ])
    assert _importar(store, pasta, tmp_path) == 1
    err = capsys.readouterr().err
    assert "'carne moida' já existe" in err and "mais de uma vez" in err


def test_insumo_existente_nao_muda_unidade_nem_nome(store, env, tmp_path, capsys):
    pasta = tmp_path / "pl"
    pasta.mkdir()
    _escrever(pasta / "insumos.csv", exp.COLS_INSUMOS, [
        {"insumo_id": "s2", "nome": "Carne moída", "unidade": "g", "custo_por_unidade": "0,04"},
        {"insumo_id": "s3", "nome": "Azeite", "unidade": "l", "custo_por_unidade": "10"},
    ])
    assert _importar(store, pasta, tmp_path) == 1
    err = capsys.readouterr().err
    assert "unidade de insumo existente" in err and "nome de insumo existente" in err


def test_insumo_repetido_na_mesma_receita_e_nome_ambiguo(store, env, tmp_path, capsys):
    store.data["stock"].append({"id": "s9", "name": "Pão", "unit": "unit", "unit_cost": 1.2})
    pasta = tmp_path / "pl"
    pasta.mkdir()
    _so_receitas(pasta, [
        {"produto": "Batata", "insumo": "Óleo", "quantidade": "50", "unidade": "ml"},
        {"produto": "Batata", "insumo": "oleo", "quantidade": "10", "unidade": "ml"},
        {"produto": "X-Burger", "insumo": "Pão", "quantidade": "1", "unidade": "un"},
    ])
    assert _importar(store, pasta, tmp_path) == 1
    err = capsys.readouterr().err
    assert "aparece duas vezes" in err and "é ambíguo" in err


def test_produto_com_nome_deslocado_recusado(store, env, tmp_path, capsys):
    pasta = tmp_path / "pl"
    pasta.mkdir()
    _escrever(pasta / "produtos.csv", exp.COLS_PRODUTOS,
              [{"product_id": "p2", "nome": "Batata", "custo_manual_novo": "3"},
               {"product_id": "p3", "nome": "Batata", "custo_manual_novo": "-1"}])
    assert _importar(store, pasta, tmp_path) == 1
    err = capsys.readouterr().err
    assert "linha deslocada" in err and "negativo" in err


def test_backup_dentro_do_repositorio_recusado(store, planilhas, tmp_path):
    antes = copy.deepcopy(store.data)
    rc = imp.main(["--pasta", str(planilhas), "--apply", "--backup-dir", str(exp.REPO_ROOT)],
                  client_factory=lambda *a, **k: Client(store), entrada=lambda _: imp.CONFIRMACAO)
    assert rc == 2 and store.data == antes


def test_ler_numero():
    assert imp.ler_numero("12,5") == 12.5 and imp.ler_numero("R$ 3.20") == 3.2 and imp.ler_numero("1500") == 1500
    for ruim in ("1.234,56", "1.500", "abc"):
        with pytest.raises(ValueError):
            imp.ler_numero(ruim)
