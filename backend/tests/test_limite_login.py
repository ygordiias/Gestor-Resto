"""Limite de tentativas do login (limite_login.py).

Teste OFFLINE (banco falso, sem servidor). Senhas geradas na hora.
Rodar: cd backend && python -m pytest tests/test_limite_login.py
"""
import asyncio
import secrets
from datetime import datetime, timedelta, timezone

import pytest

import limite_login
from _fake_mongo import FakeDB
from _offline_app import call, server

SENHA = secrets.token_urlsafe(12)


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    for uid in ("ana", "bia"):
        fake.users.docs.append({"id": uid, "name": uid, "username": f"{uid}.emaus", "role": "waiter",
                                "is_active": True, "password": server.get_password_hash(SENHA)})
    monkeypatch.setattr(server, "db", fake)
    return fake


def entrar(login="ana.emaus", senha=SENHA, ip="200.0.0.1", rota="/api/auth/login"):
    return call("POST", rota, body={"login": login, "password": senha}, headers={"x-forwarded-for": ip})


def test_five_wrong_blocks_the_account_on_that_ip(db):
    for _ in range(4):
        assert entrar(senha="errada-123")[0] == 401
    assert entrar(senha="errada-123")[0] == 401  # a 5ª ainda responde a senha errada
    status, body = entrar()  # senha certa, mas bloqueada
    assert status == 429 and body["detail"].startswith("Muitas tentativas de entrar")
    assert entrar(ip="200.0.0.2")[0] == 200  # o restaurante (outro IP) continua entrando
    assert entrar(login="bia.emaus")[0] == 200  # outra conta no mesmo IP também


def test_alias_route_shares_the_limit(db):
    for _ in range(5):
        entrar(senha="errada-123", rota="/api/login")
    assert entrar()[0] == 429


def test_right_password_resets_the_account(db):
    for _ in range(4):
        entrar(senha="errada-123")
    assert entrar()[0] == 200
    for _ in range(4):
        assert entrar(senha="errada-123")[0] == 401
    assert entrar()[0] == 200


def test_block_ends_after_15_minutes(db):
    for _ in range(6):
        entrar(senha="errada-123")
    assert entrar()[0] == 429
    for doc in db.login_attempts.docs:
        doc["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert entrar()[0] == 200


def test_unknown_accounts_also_count(db):
    for _ in range(5):
        assert entrar(login="nao.existe", senha="x")[0] == 401
    assert entrar(login="nao.existe", senha="x")[0] == 429  # não diz se a conta existe


def test_case_and_accent_are_the_same_account(db):
    for login in ("ANA.emaus", "ána.emaus", "Ana.Emaus", "ana.EMAUS", "ana.emaus"):
        entrar(login=login, senha="errada-123")
    assert entrar()[0] == 429


def test_ip_limit_across_accounts(db, monkeypatch):
    monkeypatch.setattr(limite_login, "LIMITE_IP", 3)
    for n in range(3):
        entrar(login=f"conta{n}.emaus", senha="x")
    assert entrar(login="bia.emaus")[0] == 429
    assert entrar(login="bia.emaus", ip="200.0.0.9")[0] == 200


def test_successful_logins_do_not_fill_the_ip(db, monkeypatch):
    monkeypatch.setattr(limite_login, "LIMITE_IP", 3)
    for _ in range(6):
        assert entrar()[0] == 200


def test_bank_keeps_only_hashes(db):
    entrar(senha="errada-123")
    ids = " ".join(d["_id"] for d in db.login_attempts.docs)
    assert "ana" not in ids and "200.0.0.1" not in ids
    assert all(isinstance(d["expires_at"], datetime) for d in db.login_attempts.docs)


def test_simultaneous_attempts_do_not_pass_the_limit(db):
    async def varias():
        return await asyncio.gather(*[
            limite_login.reservar(db, "s", "ana.emaus", "1.1.1.1") for _ in range(limite_login.LIMITE_CONTA_IP)])
    asyncio.run(varias())
    with pytest.raises(Exception) as erro:
        asyncio.run(limite_login.reservar(db, "s", "ana.emaus", "1.1.1.1"))
    assert getattr(erro.value, "status_code", None) == 429


def test_ttl_index_exists():
    import db_indexes
    assert ("login_attempts", "login_attempts_ttl") in {(c, n) for c, _, n, *_ in db_indexes.INDEXES}
