"""Aparelho fixo (aparelhos.py): código de uso único, sessão que não vence, só a tela do setor.

Teste OFFLINE (banco falso em memória, sem servidor e sem rede).
Rodar: cd backend && python -m pytest tests/test_aparelhos.py
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt

import aparelhos
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for
from _pin import PIN, pin_hash

SENHA = "senha-forte-123"


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    hash_ = server.get_password_hash(SENHA)
    fake.users.docs += [
        {"id": "sol", "name": "Sol", "role": "superadmin", "is_active": True, "password": hash_},
        {"id": "ana", "name": "Ana", "role": "admin", "is_active": True, "password": hash_},
    ]
    fake.orders.docs.append({"id": "o1", "is_closed": False, "status": "pending", "source": "salon", "table_number": 3,
                             "items": [{"id": "i1", "product_id": "p1", "product_name": "Sansão", "quantity": 1,
                                        "unit_price": 30.0, "status": "pending", "type": "food"}]})
    monkeypatch.setattr(server, "db", fake)
    return fake


def criar(nome="Tablet cozinha", setor="kitchen", uid="sol"):
    return call("POST", "/api/devices", token=token_for(uid), body={"name": nome, "sector": setor})


def ativar(code, ip="10.0.0.7"):
    return call("POST", "/api/devices/activate", body={"code": code}, headers={"x-forwarded-for": ip})


def aparelho_ativo(db, setor="kitchen"):
    status, body = criar(setor=setor)
    assert status == 200
    status, sessao = ativar(body["code"])
    assert status == 200, sessao
    return body["device"]["id"], sessao


# ---------- cadastro ----------
def test_so_superadmin_cria_e_lista(db):
    assert criar(uid="ana")[0] == 403
    status, body = criar()
    assert status == 200 and len(aparelhos.limpar_codigo(body["code"])) == 8 and body["expires_in"] == 600
    assert body["device"]["sector_label"] == "Cozinha" and body["device"]["code_pending"] is True
    assert body["code"] not in str(db.devices.docs)  # no banco só o hash
    assert call("GET", "/api/devices", token=token_for("ana"))[0] == 403
    status, lista = call("GET", "/api/devices", token=token_for("sol"))
    assert status == 200 and [d["name"] for d in lista] == ["Tablet cozinha"]


@pytest.mark.parametrize("body,erro", [
    ({"name": "", "sector": "kitchen"}, "Nome"),
    ({"name": "x" * 41, "sector": "kitchen"}, "Nome"),
    ({"name": "Tablet", "sector": "cashier"}, "Setor"),
])
def test_cadastro_invalido(db, body, erro):
    status, resp = call("POST", "/api/devices", token=token_for("sol"), body=body)
    assert status == 400 and erro in resp["detail"]


# ---------- ativação ----------
def test_ativa_com_o_codigo_sem_importar_traco_e_maiuscula(db):
    _, body = criar()
    code = body["code"].lower().replace("-", " ")
    status, sessao = ativar(code)
    assert status == 200 and sessao["refresh_token"] and sessao["user"]["role"] == "kitchen"
    assert sessao["user"]["is_device"] is True and sessao["user"]["name"] == "Tablet cozinha"
    assert jwt.get_unverified_claims(sessao["access_token"])["sub"].startswith("device:")


def test_codigo_e_de_uso_unico(db):
    _, body = criar()
    assert ativar(body["code"])[0] == 200
    assert ativar(body["code"])[0] == 401


def test_codigo_vence_em_10_min(db):
    _, body = criar()
    db.devices.docs[0]["code_expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    status, resp = ativar(body["code"])
    assert status == 401 and "vencido" in resp["detail"]


def test_ativacao_tem_limite_de_tentativas(db):
    _, body = criar()
    for _ in range(5):
        assert ativar("AAAA-AAAA")[0] == 401
    assert ativar(body["code"])[0] == 429  # até o certo espera
    assert ativar(body["code"], ip="10.0.0.8")[0] == 200


def test_duas_ativacoes_ao_mesmo_tempo_so_uma_vale(db):
    _, body = criar()

    async def duas():
        return await asyncio.gather(*[asyncio.to_thread(ativar, body["code"]) for _ in range(2)])
    resultados = [s for s, _ in asyncio.run(duas())]
    assert sorted(resultados) == [200, 401]
    assert len([s for s in db.sessions.docs if s["revoked_at"] is None]) == resultados.count(200)


# ---------- o que o aparelho acessa ----------
def test_aparelho_abre_a_tela_do_setor(db):
    _, sessao = aparelho_ativo(db)
    token = sessao["access_token"]
    status, me = call("GET", "/api/auth/me", token=token)
    assert status == 200 and me["role"] == "kitchen"
    assert call("GET", "/api/orders/open", token=token)[0] == 200
    assert call("GET", "/api/integrations/nostfood/kds/cancelados", token=token)[0] == 200
    status, _ = call("PUT", "/api/orders/o1/item/i1/status", token=token, body={"status": "preparing"})
    assert status != 403


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/technical-sheets"),
    ("GET", "/api/operations/v2/tasks"),
    ("GET", "/api/products"),
    ("GET", "/api/users"),
    ("POST", "/api/orders"),
    ("GET", "/api/cash-register/current"),
    ("GET", "/api/authorization/mode"),
])
def test_aparelho_nao_abre_o_resto(db, method, path):
    _, sessao = aparelho_ativo(db)
    status, body = call(method, path, token=sessao["access_token"], body={})
    assert status == 403 and body["detail"] == "Este aparelho só abre a tela do setor"


def test_rotas_permitidas_existem_no_app():
    fastapi = server.app.other_asgi_app
    rotas = {(m, r.path) for r in fastapi.routes for m in getattr(r, "methods", ())}
    assert aparelhos.ROTAS <= rotas


# ---------- sessão ----------
def test_renova_e_nao_vence_parado(db):
    _, sessao = aparelho_ativo(db)
    assert db.sessions.docs[0]["expires_at"] - datetime.now(timezone.utc) > timedelta(days=3000)
    status, novo = call("POST", "/api/auth/refresh", body={"refresh_token": sessao["refresh_token"]})
    assert status == 200 and novo["user"]["is_device"] is True
    assert db.sessions.docs[0]["expires_at"] - datetime.now(timezone.utc) > timedelta(days=3000)
    assert call("GET", "/api/orders/open", token=novo["access_token"])[0] == 200


def test_desconectar_derruba_na_hora(db, monkeypatch):
    derrubados = []

    async def fake_disconnect(uid):
        derrubados.append(uid)
        return 1
    monkeypatch.setattr(server, "disconnect_user_sockets", fake_disconnect)
    device_id, sessao = aparelho_ativo(db)
    status, view = call("DELETE", f"/api/devices/{device_id}", token=token_for("sol"))
    assert status == 200 and view["revoked_at"]
    assert derrubados == [f"device:{device_id}"]
    status, body = call("GET", "/api/orders/open", token=sessao["access_token"])
    assert status == 401 and body["detail"] == "Aparelho desconectado"
    assert call("POST", "/api/auth/refresh", body={"refresh_token": sessao["refresh_token"]})[0] == 401
    payload = jwt.get_unverified_claims(sessao["access_token"])
    assert asyncio.run(aparelhos.para_socket(payload)) is None
    assert call("POST", f"/api/devices/{device_id}/code", token=token_for("sol"))[0] == 409


def test_so_superadmin_desconecta(db):
    device_id, _ = aparelho_ativo(db)
    assert call("DELETE", f"/api/devices/{device_id}", token=token_for("ana"))[0] == 403


def test_codigo_novo_derruba_a_sessao_atual(db):
    device_id, sessao = aparelho_ativo(db)
    status, body = call("POST", f"/api/devices/{device_id}/code", token=token_for("sol"))
    assert status == 200
    assert call("GET", "/api/orders/open", token=sessao["access_token"])[0] == 401
    assert call("POST", "/api/auth/refresh", body={"refresh_token": sessao["refresh_token"]})[0] == 401
    status, nova = ativar(body["code"])
    assert status == 200 and call("GET", "/api/orders/open", token=nova["access_token"])[0] == 200


def test_ultimo_uso_aparece_para_o_superadmin(db):
    device_id, sessao = aparelho_ativo(db)
    db.devices.docs[0]["last_used_at"] = datetime.now(timezone.utc) - timedelta(hours=2)
    call("GET", "/api/orders/open", token=sessao["access_token"])
    lista = call("GET", "/api/devices", token=token_for("sol"))[1]
    usado = datetime.fromisoformat(lista[0]["last_used_at"])
    assert datetime.now(timezone.utc) - usado < timedelta(minutes=1)
    assert lista[0]["code_pending"] is False


def test_socket_aceita_aparelho_ativo(db):
    _, sessao = aparelho_ativo(db, setor="bar")
    user = asyncio.run(server._socket_user_from_auth({"token": sessao["access_token"]}))
    assert user and user["role"] == "bar" and user["id"].startswith("device:")


# ---------- queda do backend no meio da renovação ----------
def renovar(token):
    return call("POST", "/api/auth/refresh", body={"refresh_token": token})


def test_resposta_da_renovacao_perdida_numa_queda_longa(db):
    """O backend trocou o token e caiu antes de responder. O aparelho volta muito depois com o antigo."""
    aparelho, sessao = aparelho_ativo(db)
    status, perdido = renovar(sessao["refresh_token"])
    assert status == 200
    db.sessions.docs[0]["rotated_at"] -= timedelta(hours=9)
    status, novo = renovar(sessao["refresh_token"])
    assert status == 200 and call("GET", "/api/orders/open", token=novo["access_token"])[0] == 200
    # O que se perdeu não vale mais. O novo foi usado (orders/open): o anterior também não.
    assert renovar(perdido["refresh_token"])[0] == 401
    assert renovar(sessao["refresh_token"])[0] == 401
    status, seguinte = renovar(novo["refresh_token"])
    assert status == 200
    assert renovar(sessao["refresh_token"])[0] == 401


def test_token_anterior_vale_no_maximo_24_h(db):
    _, sessao = aparelho_ativo(db)
    _, perdido = renovar(sessao["refresh_token"])
    trocado = db.sessions.docs[0]["rotated_at"]
    db.sessions.docs[0]["rotated_at"] = trocado - timedelta(hours=23, minutes=59)
    assert renovar(sessao["refresh_token"])[0] == 200  # e o prazo não recomeça
    db.sessions.docs[0]["rotated_at"] = trocado - timedelta(hours=24, minutes=1)
    assert renovar(sessao["refresh_token"])[0] == 401


def test_primeiro_uso_do_token_novo_encerra_o_anterior(db):
    _, sessao = aparelho_ativo(db)
    _, novo = renovar(sessao["refresh_token"])
    # O token de acesso velho, ainda no prazo, não conta como uso do novo.
    assert call("GET", "/api/orders/open", token=sessao["access_token"])[0] == 200
    assert "prev_hash" in db.sessions.docs[0]
    assert call("GET", "/api/orders/open", token=novo["access_token"])[0] == 200
    assert "prev_hash" not in db.sessions.docs[0]
    assert renovar(sessao["refresh_token"])[0] == 401
    assert renovar(novo["refresh_token"])[0] == 200


def test_socket_com_o_token_novo_tambem_encerra_o_anterior(db):
    _, sessao = aparelho_ativo(db)
    _, novo = renovar(sessao["refresh_token"])
    assert asyncio.run(aparelhos.para_socket(jwt.get_unverified_claims(novo["access_token"])))
    assert renovar(sessao["refresh_token"])[0] == 401


def test_desconectar_recusa_o_token_atual_e_o_anterior(db):
    aparelho, sessao = aparelho_ativo(db)
    _, novo = renovar(sessao["refresh_token"])
    assert call("DELETE", f"/api/devices/{aparelho}", token=token_for("sol"))[0] == 200
    assert renovar(sessao["refresh_token"])[0] == 401 and renovar(novo["refresh_token"])[0] == 401


def test_prefixo_igual_ao_da_sessao():
    assert server.kiosk_sessions.PREFIXO_APARELHO == aparelhos.PREFIXO


def test_duas_janelas_renovam_no_mesmo_instante(db):
    """As duas leram o mesmo token antes da troca: nenhuma é recusada."""
    _, sessao = aparelho_ativo(db)

    async def duas():
        return await asyncio.gather(*[server.kiosk_sessions.rotate(db, sessao["refresh_token"]) for _ in range(2)])
    assert all(novo for _, novo in asyncio.run(duas()))


def test_aparelho_da_cozinha_da_ciente_na_visao_do_grill(db):
    _, sessao = aparelho_ativo(db)
    db.orders.docs[0]["observations"] = [{"id": "obs1", "text": "sem cebola", "acks": {}}]
    status, corpo = call("POST", "/api/orders/o1/observacao/obs1/ciente", token=sessao["access_token"], body={"station": "grill"})
    assert status == 200, corpo
    assert set(db.orders.docs[0]["observations"][0]["acks"]) == {"grill"}


# ---------- histórico e sair pela própria tela ----------
def sair(token, pin=PIN):
    return call("POST", "/api/devices/sair", token=token, body={"pin": pin, "device_id": "navegador-1"})


def test_desconectado_fica_no_historico(db):
    aparelho, _ = aparelho_ativo(db)
    assert call("DELETE", f"/api/devices/{aparelho}", token=token_for("sol"))[0] == 200
    d = call("GET", "/api/devices", token=token_for("sol"))[1][0]
    assert d["activated_by_name"] == "Sol" and d["activated_at"] and d["last_used_at"]
    assert d["revoked_by_name"] == "Sol" and d["revoked_at"]
    # Desconectar de novo não troca quem desconectou nem quando.
    assert call("DELETE", f"/api/devices/{aparelho}", token=token_for("sol"))[1]["revoked_at"] == d["revoked_at"]


def test_sair_pela_tela_com_o_pin_de_um_admin(db):
    aparelho, sessao = aparelho_ativo(db)
    next(u for u in db.users.docs if u["id"] == "ana")["pin_hash"] = pin_hash(PIN)
    errado = "0000" if PIN != "0000" else "1111"
    status, corpo = sair(sessao["access_token"], errado)
    assert status == 403 and "PIN incorreto" in corpo["detail"]
    assert call("GET", "/api/orders/open", token=sessao["access_token"])[0] == 200  # continua ligado
    assert sair(sessao["access_token"])[0] == 200
    assert call("GET", "/api/orders/open", token=sessao["access_token"])[0] == 401
    assert call("POST", "/api/auth/refresh", body={"refresh_token": sessao["refresh_token"]})[0] == 401
    d = call("GET", "/api/devices", token=token_for("sol"))[1][0]
    assert d["id"] == aparelho and d["revoked_by_name"] == "Ana"


def test_sair_bloqueia_depois_de_5_erros(db):
    _, sessao = aparelho_ativo(db)
    next(u for u in db.users.docs if u["id"] == "ana")["pin_hash"] = pin_hash(PIN)
    errado = "0000" if PIN != "0000" else "1111"
    assert [sair(sessao["access_token"], errado)[0] for _ in range(5)] == [403] * 4 + [429]
    assert sair(sessao["access_token"])[0] == 429


def test_sair_sem_nenhum_pin_criado_e_so_para_aparelho(db):
    _, sessao = aparelho_ativo(db)
    status, corpo = sair(sessao["access_token"])
    assert status == 403 and "Nenhum administrador criou o PIN" in corpo["detail"]
    assert sair(token_for("sol"))[0] == 403
