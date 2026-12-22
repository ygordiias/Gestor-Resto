"""scripts/migrar_usuarios.py: dry-run não grava; --aplicar só preenche username e email_key.

Teste OFFLINE (sem MongoDB). Rodar: cd backend && python -m pytest tests/test_migrar_usuarios.py
"""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import migrar_usuarios as m  # noqa: E402

from _fake_mongo import match  # noqa: E402


class SyncUsers:
    def __init__(self, docs):
        self.docs = docs

    def find_one(self, query, projection=None):
        return next((copy.deepcopy(d) for d in self.docs if match(d, query)), None)

    def update_one(self, query, update):
        class R:
            modified_count = 0
        for d in self.docs:
            if match(d, query):
                d.update(update["$set"])
                R.modified_count = 1
                break
        return R


def contas():
    return [
        {"id": "1", "name": "Ana Souza", "email": "ana@x.com", "role": "admin", "password": "hash-1", "created_at": "2026-01-01"},
        {"id": "2", "name": "Ana Lima", "email": "Lima@X.com", "role": "cashier", "password": "hash-2", "created_at": "2026-02-01"},
        {"id": "3", "name": "João", "email": "joao@x.com", "role": "waiter", "username": "joao.emaus", "email_key": "joao@x.com"},
        {"id": "4", "name": "Ana Velha", "email": "velha@x.com", "role": "waiter", "is_active": False, "created_at": "2025-01-01"},
        {"id": "5", "name": "Bia", "email": "Bia@X.com", "role": "waiter"},
        {"id": "6", "name": "Bia Cópia", "email": "bia@x.com", "role": "waiter"},
    ]


def test_plan_suggests_without_repeating_and_active_first():
    plano = m.planejar(contas())
    por_id = {linha["user"]["id"]: linha["set"] for linha in plano["linhas"]}
    assert por_id["1"]["username"] == "ana.emaus"
    assert por_id["2"]["username"] == "ana2.emaus"
    assert por_id["4"]["username"] == "ana3.emaus"  # inativo fica por último
    assert por_id["3"] == {}  # já migrado
    assert por_id["2"]["email_key"] == "lima@x.com"


def test_repeated_email_is_warned_and_left_without_key():
    plano = m.planejar(contas())
    por_id = {linha["user"]["id"]: linha["set"] for linha in plano["linhas"]}
    assert "email_key" not in por_id["5"] and "email_key" not in por_id["6"]
    assert any("repetido" in a for a in plano["avisos"])


def test_dry_run_writes_nothing(monkeypatch, capsys):
    docs = contas()
    antes = copy.deepcopy(docs)

    class Cliente:
        def __init__(self, *a, **k):
            pass

        def __getitem__(self, nome):
            class Banco:
                users = SyncUsers(docs)
            Banco.users.find = lambda q, p: [copy.deepcopy(d) for d in docs]
            return Banco

        def close(self):
            pass

    import pymongo
    monkeypatch.setattr(pymongo, "MongoClient", Cliente)
    monkeypatch.setenv("MONGO_URL", "mongodb://127.0.0.1:1")
    monkeypatch.setenv("DB_NAME", "teste")
    assert m.main([]) == 1  # há e-mail repetido para resolver
    assert docs == antes
    saida = capsys.readouterr().out
    assert "Nada foi gravado" in saida and "ana2.emaus" in saida


def test_apply_only_fills_missing_fields_and_never_password():
    docs = contas()
    users = SyncUsers(docs)
    plano = m.planejar(docs)
    m.aplicar_plano(users, plano)
    assert [d["password"] for d in docs[:2]] == ["hash-1", "hash-2"]
    assert docs[0]["username"] == "ana.emaus" and docs[0]["email_key"] == "ana@x.com"
    assert docs[2]["username"] == "joao.emaus"
    # Rodar de novo não muda nada.
    antes = copy.deepcopy(docs)
    assert m.aplicar_plano(users, m.planejar(docs)) == 0
    assert docs == antes


def test_apply_skips_username_taken_meanwhile(capsys):
    docs = contas()
    users = SyncUsers(docs)
    plano = m.planejar(docs)
    docs.append({"id": "9", "name": "Nova", "username": "ana.emaus"})
    m.aplicar_plano(users, plano)
    assert "username" not in docs[0]
    assert "pulado: ana.emaus" in capsys.readouterr().out


def test_missing_env_is_exit_2(monkeypatch):
    monkeypatch.delenv("MONGO_URL", raising=False)
    assert m.main([]) == 2
