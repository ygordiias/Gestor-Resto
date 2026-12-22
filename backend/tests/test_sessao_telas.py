"""Sessão que se renova (todos os perfis desde o L2) e derrubada de sessões.

Teste OFFLINE (banco falso em memória, sem servidor e sem rede).
Rodar: cd backend && python -m pytest tests/test_sessao_telas.py
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt

import kiosk_sessions
from _fake_mongo import FakeDB
from _offline_app import call, server

SENHA = "senha-forte-123"
HASH = server.get_password_hash(SENHA)  # bcrypt é lento: calcula uma vez


def usuario(uid, role):
    return {"id": uid, "name": uid, "email": f"{uid}@x", "role": role, "is_active": True,
            "password": HASH}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [usuario("cozinha", "kitchen"), usuario("bar", "bar"), usuario("grill", "grill"),
                        usuario("caixa", "cashier"), usuario("garcom", "waiter"), usuario("admin", "admin")]
    monkeypatch.setattr(server, "db", fake)
    return fake


def login(uid):
    status, data = call("POST", "/api/auth/login", body={"email": f"{uid}@x", "password": SENHA})
    assert status == 200, data
    return data


def horas_de_validade(token):
    claims = jwt.get_unverified_claims(token)
    return (claims["exp"] - datetime.now(timezone.utc).timestamp()) / 3600


# ---------- login ----------

@pytest.mark.parametrize("uid", ["cozinha", "bar", "grill", "caixa", "garcom", "admin"])
def test_todos_os_perfis_recebem_renovacao_e_acesso_de_12h(db, uid):
    data = login(uid)
    assert data["refresh_token"] and data["expires_in"] == 12 * 3600
    assert 11.9 < horas_de_validade(data["access_token"]) <= 12
    sessao = db.sessions.docs[0]
    assert sessao["user_id"] == uid
    assert sessao["token_hash"] != data["refresh_token"]  # no banco só o hash
    assert data["refresh_token"] not in str(db.sessions.docs)


@pytest.mark.parametrize("uid", ["caixa", "garcom", "admin"])
def test_caixa_garcom_e_admin_renovam(db, uid):
    data = login(uid)
    status, novo = call("POST", "/api/auth/refresh", body={"refresh_token": data["refresh_token"]})
    assert status == 200 and novo["user"]["id"] == uid
    assert call("GET", "/api/auth/me", novo["access_token"])[0] == 200


# ---------- renovação ----------

def test_renovar_troca_o_token_e_o_antigo_deixa_de_valer(db):
    primeiro = login("cozinha")
    status, novo = call("POST", "/api/auth/refresh", body={"refresh_token": primeiro["refresh_token"]})
    assert status == 200
    assert novo["refresh_token"] != primeiro["refresh_token"]
    assert call("GET", "/api/orders/open", novo["access_token"])[0] == 200
    # Passado 1 min da troca, reusar o token antigo é recusado.
    db.sessions.docs[0]["rotated_at"] -= timedelta(seconds=kiosk_sessions.GRACE_SECONDS + 1)
    assert call("POST", "/api/auth/refresh", body={"refresh_token": primeiro["refresh_token"]})[0] == 401
    # O novo continua valendo.
    assert call("POST", "/api/auth/refresh", body={"refresh_token": novo["refresh_token"]})[0] == 200


def test_resposta_perdida_repete_com_o_token_antigo_dentro_de_1_min(db):
    """A renovação chegou ao servidor, mas a resposta se perdeu: a tela repete com o antigo."""
    primeiro = login("caixa")
    status, perdido = call("POST", "/api/auth/refresh", body={"refresh_token": primeiro["refresh_token"]})
    assert status == 200
    status, repetido = call("POST", "/api/auth/refresh", body={"refresh_token": primeiro["refresh_token"]})
    assert status == 200 and repetido["refresh_token"] not in (perdido["refresh_token"], primeiro["refresh_token"])
    # Fica valendo só o último; a tolerância não se estende com a repetição.
    assert call("POST", "/api/auth/refresh", body={"refresh_token": repetido["refresh_token"]})[0] == 200
    assert len(db.sessions.docs) == 1


def test_tolerancia_nao_se_estende(db):
    primeiro = login("caixa")
    call("POST", "/api/auth/refresh", body={"refresh_token": primeiro["refresh_token"]})
    db.sessions.docs[0]["rotated_at"] -= timedelta(seconds=kiosk_sessions.GRACE_SECONDS - 5)
    assert call("POST", "/api/auth/refresh", body={"refresh_token": primeiro["refresh_token"]})[0] == 200
    db.sessions.docs[0]["rotated_at"] -= timedelta(seconds=10)
    assert call("POST", "/api/auth/refresh", body={"refresh_token": primeiro["refresh_token"]})[0] == 401


def test_duas_renovacoes_simultaneas_so_uma_ganha(db):
    data = login("garcom")

    async def duas():
        return await asyncio.gather(*[kiosk_sessions.rotate(db, data["refresh_token"]) for _ in range(2)])
    resultados = asyncio.run(duas())
    assert sum(1 for sessao, novo in resultados if novo) >= 1
    assert len(db.sessions.docs) == 1


def test_renovar_empurra_o_vencimento_para_30_dias(db):
    data = login("bar")
    db.sessions.docs[0]["expires_at"] = datetime.now(timezone.utc) + timedelta(days=1)
    call("POST", "/api/auth/refresh", body={"refresh_token": data["refresh_token"]})
    restante = db.sessions.docs[0]["expires_at"] - datetime.now(timezone.utc)
    assert timedelta(days=29, hours=23) < restante <= timedelta(days=30)


def test_renovacao_parada_30_dias_vence(db):
    data = login("cozinha")
    db.sessions.docs[0]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert call("POST", "/api/auth/refresh", body={"refresh_token": data["refresh_token"]})[0] == 401


def test_renovacao_com_token_invalido(db):
    assert call("POST", "/api/auth/refresh", body={"refresh_token": "inventado"})[0] == 401
    assert call("POST", "/api/auth/refresh", body={})[0] == 422


def test_usuario_desativado_nao_renova_e_troca_de_perfil_continua(db):
    a = login("cozinha")
    b = login("bar")
    next(u for u in db.users.docs if u["id"] == "cozinha")["is_active"] = False
    next(u for u in db.users.docs if u["id"] == "bar")["role"] = "cashier"
    assert call("POST", "/api/auth/refresh", body={"refresh_token": a["refresh_token"]})[0] == 401
    # Mudança de perfil não derruba a sessão: o perfil novo vale na próxima chamada.
    status, novo = call("POST", "/api/auth/refresh", body={"refresh_token": b["refresh_token"]})
    assert status == 200 and novo["user"]["role"] == "cashier"


def test_logout_encerra_a_sessao(db):
    data = login("grill")
    assert call("POST", "/api/auth/logout", body={"refresh_token": data["refresh_token"]})[0] == 200
    assert call("POST", "/api/auth/refresh", body={"refresh_token": data["refresh_token"]})[0] == 401


def test_logout_com_o_token_anterior_tambem_encerra(db):
    data = login("caixa")
    status, novo = call("POST", "/api/auth/refresh", body={"refresh_token": data["refresh_token"]})
    assert call("POST", "/api/auth/logout", body={"refresh_token": data["refresh_token"]})[0] == 200
    assert call("POST", "/api/auth/refresh", body={"refresh_token": novo["refresh_token"]})[0] == 401


# ---------- derrubar sessões ----------

def test_desconectar_telas_derruba_acesso_e_renovacao(db, monkeypatch):
    derrubados = []

    async def fake_disconnect(uid):
        derrubados.append(uid)
        return 1
    monkeypatch.setattr(server, "disconnect_user_sockets", fake_disconnect)
    tela = login("cozinha")
    admin = login("admin")
    assert call("GET", "/api/orders/open", tela["access_token"])[0] == 200

    status, data = call("POST", "/api/users/cozinha/revoke-sessions", admin["access_token"])
    assert status == 200 and data == {"revoked_sessions": 1, "disconnected": 1}
    assert derrubados == ["cozinha"]
    assert call("GET", "/api/orders/open", tela["access_token"])[0] == 401
    assert call("POST", "/api/auth/refresh", body={"refresh_token": tela["refresh_token"]})[0] == 401
    # Entrar de novo funciona.
    novo = login("cozinha")
    assert call("GET", "/api/orders/open", novo["access_token"])[0] == 200


def test_desconectar_telas_so_admin(db):
    caixa = login("caixa")
    assert call("POST", "/api/users/cozinha/revoke-sessions", caixa["access_token"])[0] == 403


def test_troca_de_senha_derruba_as_sessoes(db, monkeypatch):
    async def fake_disconnect(uid):
        return 0
    monkeypatch.setattr(server, "disconnect_user_sockets", fake_disconnect)
    tela = login("bar")
    admin = login("admin")
    assert call("PUT", "/api/users/bar", admin["access_token"], {"password": "outra-senha-forte"})[0] == 200
    assert call("GET", "/api/orders/open", tela["access_token"])[0] == 401
    assert call("POST", "/api/auth/refresh", body={"refresh_token": tela["refresh_token"]})[0] == 401
    # Trocar só o nome não derruba nada.
    tela2 = call("POST", "/api/auth/login", body={"email": "bar@x", "password": "outra-senha-forte"})[1]
    call("PUT", "/api/users/bar", admin["access_token"], {"name": "Bar 2"})
    assert call("GET", "/api/orders/open", tela2["access_token"])[0] == 200


def test_token_antigo_sem_versao_continua_valendo_ate_alguem_derrubar(db):
    # Tokens emitidos antes deste deploy não têm "tv": valem como versão 0.
    antigo = server.create_access_token({"sub": "caixa"})
    assert call("GET", "/api/orders/open", antigo)[0] == 200


# ---------- perfil grill ----------

def test_grill_acessa_o_kds_e_nao_o_caixa(db):
    tela = login("grill")
    assert call("GET", "/api/orders/open", tela["access_token"])[0] == 200
    assert call("GET", "/api/cash-register/current", tela["access_token"])[0] == 403
    assert call("GET", "/api/settings", tela["access_token"])[0] == 403


def test_socket_recusa_token_de_sessao_derrubada(db):
    tela = login("cozinha")
    assert asyncio.run(server._socket_user_from_auth({"token": tela["access_token"]}))["id"] == "cozinha"
    next(u for u in db.users.docs if u["id"] == "cozinha")["token_version"] = 1
    assert asyncio.run(server._socket_user_from_auth({"token": tela["access_token"]})) is None
