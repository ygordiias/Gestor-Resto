"""Login por usuário curto (ana.emaus) ou e-mail, sem diferenciar maiúsculas; e-mail opcional.

Teste OFFLINE (banco falso, sem servidor). Senhas geradas na hora.
Rodar: cd backend && python -m pytest tests/test_login_usuario.py
"""
import secrets

import pytest

import contas
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

SENHA = secrets.token_urlsafe(12)


def _user(uid, role="waiter", **extra):
    return {"id": uid, "name": uid.title(), "role": role, "is_active": True,
            "password": server.get_password_hash(SENHA), **extra}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs.extend([
        _user("admin", "admin", email="admin@example.invalid", email_key="admin@example.invalid", username="admin.emaus"),
        _user("ana", username="ana.emaus"),
        # Conta antiga: e-mail com maiúscula e sem email_key (antes do migrar_usuarios.py).
        _user("bia", email="Bia.Souza@Example.Invalid"),
    ])
    monkeypatch.setattr(server, "db", fake)
    return fake


def _login(**body):
    return call("POST", "/api/auth/login", body={"password": SENHA, **body})


# ---------- login ----------
@pytest.mark.parametrize("login", ["ana.emaus", "ANA.EMAUS", "  Ana.Emaus "])
def test_login_by_username_ignores_case(db, login):
    status, body = _login(login=login)
    assert status == 200 and body["user"]["id"] == "ana" and body["user"]["username"] == "ana.emaus"


@pytest.mark.parametrize("login", ["bia.souza@example.invalid", "Bia.Souza@Example.Invalid", "BIA.SOUZA@EXAMPLE.INVALID"])
def test_login_by_old_email_ignores_case(db, login):
    status, body = _login(login=login)
    assert status == 200 and body["user"]["id"] == "bia"


def test_old_clients_send_email_field(db):
    """App aberto antes do deploy manda {email, password}: continua entrando."""
    assert _login(email="ana.emaus")[0] == 200
    assert _login(email="admin@example.invalid")[0] == 200


def test_accent_typed_in_username(db):
    assert _login(login="ána.emaus")[0] == 200


@pytest.mark.parametrize("login", ["ana.emaus", "ninguem.emaus", "", "@"])
def test_wrong_login_message_in_portuguese(db, login):
    status, body = call("POST", "/api/auth/login", body={"login": login, "password": "senha-errada-123"})
    assert status == 401 and body["detail"] == "Usuário ou senha incorretos"


def test_login_without_any_identifier(db):
    status, body = call("POST", "/api/auth/login", body={"password": SENHA})
    assert status == 401 and body["detail"] == "Usuário ou senha incorretos"


# ---------- cadastro ----------
def _create(**body):
    data = {"name": "Carla", "role": "waiter", "password": secrets.token_urlsafe(10), **body}
    return call("POST", "/api/users", token=token_for("admin"), body=data)


def test_create_without_email(db):
    status, body = _create(username="Carla.Emaus")
    assert status == 200 and body["username"] == "carla.emaus" and body.get("email") is None
    doc = next(d for d in db.users.docs if d["id"] == body["id"])
    assert "email" not in doc and "email_key" not in doc


def test_two_accounts_without_email(db):
    assert _create(username="carla.emaus")[0] == 200
    assert _create(username="carla2.emaus")[0] == 200


def test_create_needs_username_or_email(db):
    status, body = _create()
    assert status == 400 and "usuário" in body["detail"].lower()


def test_create_repeated_username(db):
    status, body = _create(username="ANA.emaus")
    assert status == 400 and body["detail"] == "Usuário já usado por outra conta"


def test_create_repeated_email_other_case(db):
    status, body = _create(username="carla.emaus", email="BIA.souza@example.invalid")
    assert status == 400 and body["detail"] == "E-mail já usado por outra conta"


@pytest.mark.parametrize("username", ["ab", "ana emaus", "ana..emaus", ".ana", "ana@emaus", "a" * 41])
def test_create_invalid_username(db, username):
    status, body = _create(username=username)
    assert status == 400 and ("nválido" in body["detail"] or "@" in body["detail"])


def test_created_user_logs_in(db):
    senha = secrets.token_urlsafe(10)
    assert _create(username="carla.emaus", email="Carla@Example.Invalid", password=senha)[0] == 200
    for login in ("carla.emaus", "carla@example.invalid"):
        assert call("POST", "/api/auth/login", body={"login": login, "password": senha})[0] == 200


# ---------- edição ----------
def _put(uid, **body):
    return call("PUT", f"/api/users/{uid}", token=token_for("admin"), body=body)


def test_set_username_on_old_account(db):
    status, body = _put("bia", username="bia.emaus")
    assert status == 200 and body["username"] == "bia.emaus"
    assert _login(login="bia.emaus")[0] == 200


def test_remove_email_keeps_username(db):
    _put("bia", username="bia.emaus")
    status, body = _put("bia", email="")
    assert status == 200 and body.get("email") is None
    doc = next(d for d in db.users.docs if d["id"] == "bia")
    assert "email" not in doc and "email_key" not in doc


def test_cannot_remove_last_identifier(db):
    status, body = _put("ana", username="")
    assert status == 400 and body["detail"] == "A conta precisa de usuário ou de e-mail"


def test_username_of_other_account_is_409(db):
    status, body = _put("bia", username="ana.emaus")
    assert status == 409


def test_new_email_saves_key(db):
    assert _put("ana", email="Ana@Example.Invalid")[0] == 200
    doc = next(d for d in db.users.docs if d["id"] == "ana")
    assert doc["email"] == "Ana@Example.Invalid" and doc["email_key"] == "ana@example.invalid"


# ---------- sugestão de usuário ----------
@pytest.mark.parametrize("nome,ocupados,esperado", [
    ("Ana Souza", [], "ana.emaus"),
    ("Ana Lima", ["ana.emaus"], "ana2.emaus"),
    ("Ana", ["ana.emaus", "ana2.emaus"], "ana3.emaus"),
    ("João Pedro", [], "joao.emaus"),
    ("Ícaro", [], "icaro.emaus"),
    ("  ", [], "usuario.emaus"),
])
def test_suggestion(nome, ocupados, esperado):
    assert contas.sugerir(nome, ocupados) == esperado
    assert contas.normalizar_username(esperado) == esperado
