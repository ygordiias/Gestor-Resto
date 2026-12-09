"""backend/scripts/converter_acrescimos_receita.py: simulação por padrão,
sugestão de porção, backup antes de gravar, transação e nunca apaga.

Teste OFFLINE com banco falso (síncrono) que dá ERRO em delete/replace/drop
e simula transação (desfaz tudo se algo falhar).
Rodar: cd backend && python -m pytest tests/test_converter_acrescimos_receita.py
"""
import copy
import json
import os
import stat
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import converter_acrescimos_receita as conv  # noqa: E402


# ------------------------------------------------------------------ banco falso
def _match(doc, query):
    for k, v in (query or {}).items():
        val = doc.get(k)
        if isinstance(v, dict):
            for op, arg in v.items():
                if op == "$ne" and val == arg:
                    return False
                if op == "$in" and val not in arg:
                    return False
        elif val != v:
            return False
    return True


class Store:
    def __init__(self, data):
        self.data = data
        self.writes = []
        self.unsupported = False
        self.fail_on_insert = None


class Txn:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        if self.store.unsupported:
            from pymongo.errors import OperationFailure
            raise OperationFailure("Transaction numbers are only allowed on a replica set member", code=20)
        self.snapshot = copy.deepcopy(self.store.data)
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type:
            self.store.data = self.snapshot
        return False


class Session:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def start_transaction(self):
        return Txn(self.store)


class Collection:
    def __init__(self, store, name):
        self.store, self.name = store, name

    @property
    def docs(self):
        return self.store.data.setdefault(self.name, [])

    def find(self, query=None, projection=None, session=None):
        return [copy.deepcopy({k: v for k, v in d.items() if k != "_id"}) for d in self.docs if _match(d, query)]

    def find_one(self, query=None, projection=None, session=None):
        r = self.find(query, projection)
        return r[0] if r else None

    def insert_one(self, doc, session=None):
        if self.store.fail_on_insert == doc.get("product_id"):
            raise conv.Recusa("falha simulada no meio da gravação")
        self.store.writes.append(("insert", self.name))
        self.docs.append(copy.deepcopy(doc))

    def _update(self, query, update, many):
        n = 0
        for d in self.docs:
            if _match(d, query):
                d.update(copy.deepcopy(update.get("$set", {})))
                n += 1
                if not many:
                    break
        self.store.writes.append(("update", self.name))
        return n

    def update_one(self, query, update, session=None):
        self._update(query, update, False)

    def update_many(self, query, update, session=None):
        self._update(query, update, True)

    def __getattr__(self, attr):
        raise AssertionError(f"operação proibida: {self.name}.{attr}")


class DB:
    def __init__(self, store):
        self.store = store

    def __getattr__(self, name):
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
        "products": [
            {"id": "p-muss", "name": "Acréscimo mussarela", "price": 5.0, "cost": 2.4},          # sugestão pelo custo: 80 g
            {"id": "p-contra", "name": "Contra filé 100g", "price": 15.0, "cost": 0},             # pelo nome: 100 g
            {"id": "p-cheddar", "name": "Cheddar 30 ml", "price": 4.0},                           # pelo nome, volume
            {"id": "p-bacon", "name": "Acréscimo bacon", "price": 6.0, "cost": 45.0},              # custo/kg -> 1500 g: descarta
            {"id": "p-ovo", "name": "Ovo", "price": 3.0},                                          # estoque em unidade: fora
            {"id": "p-calabresa", "name": "Calabresa", "price": 6.0},                              # já tem receita: fora
            {"id": "p-vazia", "name": "Catupiry", "price": 5.0},                                   # receita vazia: entra
            {"id": "p-apagado", "name": "Antigo", "price": 5.0, "deleted": True},                  # excluído: fora
            {"id": "p-salada", "name": "Salada 0,5 kg", "price": 20.0},                            # nome em kg -> 500 g
        ],
        "stock": [
            {"id": "s-muss", "name": "Mussarela", "product_id": "p-muss", "unit": "gram", "unit_cost": 0.03},
            {"id": "s-contra", "name": "Contra filé", "product_id": "p-contra", "unit": "kg", "unit_cost": 70.0},
            {"id": "s-cheddar", "name": "Cheddar", "product_id": "p-cheddar", "unit": "liter", "unit_cost": 40.0},
            {"id": "s-bacon", "name": "Bacon", "product_id": "p-bacon", "unit": "kg", "unit_cost": 30.0},
            {"id": "s-ovo", "name": "Ovo", "product_id": "p-ovo", "unit": "unit", "unit_cost": 0.8},
            {"id": "s-calab", "name": "Calabresa", "product_id": "p-calabresa", "unit": "kg", "unit_cost": 32.0},
            {"id": "s-catu", "name": "Catupiry", "product_id": "p-vazia", "unit": "kg", "unit_cost": 50.0},
            {"id": "s-velho", "name": "Velho", "product_id": "p-apagado", "unit": "kg", "unit_cost": 1.0},
            {"id": "s-salada", "name": "Mix de folhas", "product_id": "p-salada", "unit": "kg", "unit_cost": 20.0},
        ],
        "recipes": [
            {"id": "r-calab", "product_id": "p-calabresa",
             "ingredients": [{"stock_item_id": "s-calab", "quantity": 80, "unit": "g"}]},
            {"id": "r-vazia", "product_id": "p-vazia", "ingredients": []},
        ],
        "stock_deduction_failures": [
            {"id": "f1", "product_id": "p-muss", "kind": "porcao_nao_informada", "resolved": False},
            {"id": "f2", "product_id": "p-ovo", "kind": "insumo_excluido", "resolved": False},
        ],
        "orders": [{"id": "o1", "customer_name": "NAO-DEVE-APARECER", "customer_phone": "11999990000"}],
    })


@pytest.fixture
def run(store, monkeypatch, tmp_path):
    monkeypatch.setenv("MONGO_URL", "mongodb://teste-offline:1")
    monkeypatch.setenv("DB_NAME", "teste")

    def _run(*args, confirm=conv.CONFIRMACAO):
        argv = list(args) + ["--backup-dir", str(tmp_path)]
        return conv.main(argv, client_factory=lambda *a, **k: Client(store), entrada=lambda _: confirm)
    return _run


def _recipe(store, pid):
    return next((r for r in store.data["recipes"] if r["product_id"] == pid), None)


# ------------------------------------------------------------------ sugestões (puro)
@pytest.mark.parametrize("nome,unidade,esperado", [
    ("Contra filé 100g", "kg", (100, "g")),
    ("Bacon 50 gramas", "kg", (50, "g")),
    ("Salada 0,5 kg", "kg", (500, "g")),
    ("Cheddar 30ml", "liter", (30, "ml")),
    ("Molho 0,1 L", "ml", (100, "ml")),
    ("Cheddar 30ml", "kg", None),        # ml num insumo por peso: ignora
    ("Lanche 2 pães", "kg", None),
    ("X-Gordo", "kg", None),
])
def test_suggestion_from_name(nome, unidade, esperado):
    assert conv.sugestao_pelo_nome(nome, unidade) == esperado


@pytest.mark.parametrize("custo,stock,esperado", [
    (2.4, {"unit": "gram", "unit_cost": 0.03}, (80.0, "g")),
    (2.4, {"unit": "kg", "unit_cost": 30.0}, (80.0, "g")),
    (3.0, {"unit": "liter", "unit_cost": 40.0}, (75.0, "ml")),
    (45.0, {"unit": "kg", "unit_cost": 30.0}, None),   # 1500 g: custo foi digitado por kg
    (0, {"unit": "kg", "unit_cost": 30.0}, None),
    (2.4, {"unit": "kg", "unit_cost": 0}, None),
])
def test_suggestion_from_cost(custo, stock, esperado):
    assert conv.sugestao_pelo_custo(custo, stock) == esperado


@pytest.mark.parametrize("texto,esperado", [
    ("abc=80g", ("abc", 80.0, "g")),
    ("abc = 1,5kg", ("abc", 1.5, "kg")),
    ("x-1=30ml", ("x-1", 30.0, "ml")),
    ("x=0.3L", ("x", 0.3, "L")),
])
def test_parse_porcao(texto, esperado):
    assert conv.parse_porcao(texto) == esperado


@pytest.mark.parametrize("texto", ["abc", "abc=80", "abc=g", "=80g", "abc=80un"])
def test_parse_porcao_invalid(texto):
    with pytest.raises(Exception):
        conv.parse_porcao(texto)


# ------------------------------------------------------------------ simulação
def test_dry_run_lists_case_a_and_writes_nothing(store, run, tmp_path, capsys):
    before = copy.deepcopy(store.data)
    assert run() == 0
    out = capsys.readouterr().out
    assert store.data == before and store.writes == [] and list(tmp_path.iterdir()) == []
    assert "SIMULAÇÃO" in out and "DRY-RUN: nada foi gravado" in out
    for nome in ("Acréscimo mussarela", "Contra filé 100g", "Cheddar 30 ml", "Acréscimo bacon",
                 "Catupiry", "Salada 0,5 kg"):
        assert nome in out
    for fora in ("Ovo", "Calabresa", "Antigo"):
        assert f"• {fora}" not in out
    assert "porção sugerida: 80 g (pelo custo manual R$ 2,40) → custo R$ 2,40" in out
    assert "porção sugerida: 100 g (pelo nome do produto) → custo R$ 7,00" in out
    assert "porção sugerida: 30 ml (pelo nome do produto) → custo R$ 1,20" in out
    assert "porção sugerida: 500 g (pelo nome do produto)" in out
    bacon = out[out.index("Acréscimo bacon"):]
    assert "porção sugerida: — (sem pista; informe com --porcao)" in bacon.split("•")[0]
    assert "6 produto(s) no caso A; 0 com porção definida." in out
    assert "NAO-DEVE-APARECER" not in out


def test_dry_run_with_porcao_only_shows(store, run, capsys):
    before = copy.deepcopy(store.data)
    assert run("--porcao", "p-bacon=40g") == 0
    out = capsys.readouterr().out
    assert "gravaria: receita 40 g (--porcao) → custo R$ 1,20" in out
    assert store.data == before


# ------------------------------------------------------------------ gravação
def test_apply_with_explicit_portions(store, run, tmp_path, capsys):
    assert run("--apply", "--porcao", "p-bacon=40g", "--porcao", "p-muss=80g") == 0
    bacon, muss = _recipe(store, "p-bacon"), _recipe(store, "p-muss")
    assert bacon["ingredients"] == [{"stock_item_id": "s-bacon", "quantity": 40.0, "unit": "g"}]
    assert muss["ingredients"] == [{"stock_item_id": "s-muss", "quantity": 80.0, "unit": "g"}]
    assert bacon["converted_by_script"] is True
    assert _recipe(store, "p-contra") is None  # sem --porcao e sem --usar-sugestoes: fica de fora
    f1 = next(f for f in store.data["stock_deduction_failures"] if f["id"] == "f1")
    assert f1["resolved"] is True
    f2 = next(f for f in store.data["stock_deduction_failures"] if f["id"] == "f2")
    assert f2["resolved"] is False
    assert "OK: 2 receita(s) criada(s)" in capsys.readouterr().out


def test_apply_with_suggestions(store, run):
    assert run("--apply", "--usar-sugestoes") == 0
    assert _recipe(store, "p-contra")["ingredients"][0]["quantity"] == 100.0
    assert _recipe(store, "p-cheddar")["ingredients"][0] == {"stock_item_id": "s-cheddar", "quantity": 30.0, "unit": "ml"}
    assert _recipe(store, "p-muss")["ingredients"][0]["quantity"] == 80.0
    assert _recipe(store, "p-bacon") is None  # sem sugestão
    assert _recipe(store, "p-calabresa")["ingredients"][0]["quantity"] == 80  # intocada


def test_apply_fills_existing_empty_recipe_without_duplicating(store, run):
    assert run("--apply", "--porcao", "p-vazia=30g") == 0
    vazias = [r for r in store.data["recipes"] if r["product_id"] == "p-vazia"]
    assert len(vazias) == 1 and vazias[0]["id"] == "r-vazia"
    assert vazias[0]["ingredients"] == [{"stock_item_id": "s-catu", "quantity": 30.0, "unit": "g"}]


def test_never_deletes_and_keeps_stock_link(store, run):
    n_stock, n_products = len(store.data["stock"]), len(store.data["products"])
    assert run("--apply", "--usar-sugestoes") == 0
    assert len(store.data["stock"]) == n_stock and len(store.data["products"]) == n_products
    assert next(s for s in store.data["stock"] if s["id"] == "s-muss")["product_id"] == "p-muss"


def test_backup_before_writing(store, run, tmp_path):
    assert run("--apply", "--porcao", "p-muss=80g") == 0
    (arq,) = list(tmp_path.iterdir())
    assert arq.name.startswith("backup_receitas_") and arq.suffix == ".json"
    assert stat.S_IMODE(arq.stat().st_mode) == 0o600
    dados = json.loads(arq.read_text(encoding="utf-8"))
    assert [p["id"] for p in dados["products"]] == ["p-muss"]
    assert dados["recipes"] == []  # estado ANTES
    assert [f["id"] for f in dados["stock_deduction_failures"]] == ["f1"]


def test_wrong_confirmation_writes_nothing(store, run, tmp_path):
    before = copy.deepcopy(store.data)
    assert run("--apply", "--porcao", "p-muss=80g", confirm="sim") == 1
    assert store.data == before and list(tmp_path.iterdir()) == []


def test_nothing_to_write_without_portions(store, run, tmp_path):
    before = copy.deepcopy(store.data)
    assert run("--apply") == 1
    assert store.data == before and list(tmp_path.iterdir()) == []


def test_failure_mid_transaction_rolls_back(store, run):
    store.fail_on_insert = "p-muss"
    before = copy.deepcopy(store.data)
    assert run("--apply", "--porcao", "p-bacon=40g", "--porcao", "p-muss=80g") == 1
    assert store.data == before


def test_transaction_unsupported_writes_nothing(store, run, capsys):
    store.unsupported = True
    before = copy.deepcopy(store.data)
    assert run("--apply", "--porcao", "p-muss=80g") == 1
    assert "não aceita transações" in capsys.readouterr().err
    assert store.data == before


def test_recipe_created_between_plan_and_apply_is_refused(store, run, monkeypatch):
    real = conv.aplicar

    def mudou(client, db, itens):
        store.data["recipes"].append({"id": "r-novo", "product_id": "p-muss",
                                      "ingredients": [{"stock_item_id": "s-muss", "quantity": 60, "unit": "g"}]})
        return real(client, db, itens)

    monkeypatch.setattr(conv, "aplicar", mudou)
    assert run("--apply", "--porcao", "p-muss=80g") == 1
    assert [r["id"] for r in store.data["recipes"] if r["product_id"] == "p-muss"] == ["r-novo"]


@pytest.mark.parametrize("porcao,trecho", [
    ("p-ovo=1g", "não é um produto do caso A"),
    ("p-calabresa=80g", "não é um produto do caso A"),
    ("nao-existe=80g", "não é um produto do caso A"),
    ("p-cheddar=30g", "não converte"),          # g num insumo em litro
])
def test_refusals_write_nothing(store, run, capsys, porcao, trecho):
    before = copy.deepcopy(store.data)
    assert run("--apply", "--porcao", porcao) == 1
    assert trecho in capsys.readouterr().err
    assert store.data == before


def test_backup_inside_repo_refused(store, monkeypatch, capsys):
    monkeypatch.setenv("MONGO_URL", "mongodb://teste-offline:1")
    monkeypatch.setenv("DB_NAME", "teste")
    before = copy.deepcopy(store.data)
    rc = conv.main(["--apply", "--porcao", "p-muss=80g", "--backup-dir", str(conv.REPO_ROOT / "backend")],
                   client_factory=lambda *a, **k: Client(store), entrada=lambda _: conv.CONFIRMACAO)
    assert rc == 1 and "dentro do repositório" in capsys.readouterr().err
    assert store.data == before


def test_missing_env_does_not_connect(monkeypatch, capsys):
    monkeypatch.delenv("MONGO_URL", raising=False)
    monkeypatch.delenv("DB_NAME", raising=False)

    def nao_conecte(*a, **k):
        raise AssertionError("conectou")

    assert conv.main([], client_factory=nao_conecte) == 2
    assert "MONGO_URL" in capsys.readouterr().err
