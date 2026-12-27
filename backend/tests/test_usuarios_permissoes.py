"""PR 3: tela de usuário no servidor (modelo, liberados, retirados, quem pode, histórico).

Teste OFFLINE. Rodar: cd backend && python -m pytest tests/test_usuarios_permissoes.py
"""
import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for
import permissoes as P  # noqa: E402 (o _offline_app põe o backend no caminho)

CONTAS = {
    "sol": {"role": "superadmin", "name": "Sol Super"},
    "ana": {"role": "admin", "name": "Ana Gerente"},
    "beto": {"role": "admin", "name": "Beto Gerente"},
    "joao": {"role": "waiter", "name": "João Garçom"},
    "rita": {"role": "waiter", "name": "Rita", "liberados": ["relatorios"]},  # liberado pelo superadmin
}
SENHA = "senha-boa-123"


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [{"id": i, "email": f"{i}@x", "username": f"{i}.emaus", "is_active": True, **d}
                        for i, d in CONTAS.items()]
    monkeypatch.setattr(server, "db", fake)
    derrubados = []

    async def derrubar(user_id):
        derrubados.append(user_id)
        return 1
    monkeypatch.setattr(server, "disconnect_user_sockets", derrubar)
    fake.derrubados = derrubados
    return fake


def como(quem, metodo, rota, body=None):
    return call(metodo, rota, token_for(quem), body=body)


def conta(db, uid):
    return next(u for u in db.users.docs if u["id"] == uid)


# ------------------------------------------------------------------ cadastro
def test_gerente_cadastra_garcom_com_caixa_liberado(db):
    status, u = como("ana", "POST", "/api/users", {"name": "Lia", "username": "lia.emaus", "password": SENHA,
                                                  "role": "waiter", "liberados": ["caixa", "mesas"]})
    assert status == 200, u
    assert u["liberados"] == ["caixa"] and u["retirados"] == []  # "mesas" já vem do modelo
    assert "caixa" in u["codigos"] and "password" not in u
    (h,) = db.user_audit.docs
    assert h["acao"] == "cadastro" and h["por_id"] == "ana" and h["antes"] is None
    assert h["depois"]["liberados"] == ["caixa"] and h["em"]


@pytest.mark.parametrize("body,trecho", [
    ({"role": "waiter", "liberados": ["relatorios"]}, "relatorios"),
    ({"role": "waiter", "liberados": ["financeiro"]}, "financeiro"),
    ({"role": "admin"}, "gerente"),
    ({"role": "superadmin"}, "superadmin"),
])
def test_gerente_nao_cadastra_gestao_nem_libera_codigo_de_gestao(db, body, trecho):
    status, r = como("ana", "POST", "/api/users", {"name": "X", "username": "x.emaus", "password": SENHA, **body})
    assert status == 403 and trecho in r["detail"]
    assert not any(u["id"] not in CONTAS for u in db.users.docs)
    assert db.user_audit.docs == []


def test_codigo_desconhecido_e_superadmin_com_ajuste_sao_recusados(db):
    base = {"name": "X", "username": "x.emaus", "password": SENHA}
    assert como("sol", "POST", "/api/users", {**base, "role": "waiter", "liberados": ["voar"]})[0] == 400
    assert como("sol", "POST", "/api/users", {**base, "role": "superadmin", "liberados": ["caixa"]})[0] == 400


def test_superadmin_cadastra_gerente_com_financeiro(db):
    status, u = como("sol", "POST", "/api/users", {"name": "Gi", "username": "gi.emaus", "password": SENHA,
                                                  "role": "admin", "liberados": ["financeiro"]})
    assert status == 200 and "financeiro" in u["codigos"]


# ------------------------------------------------------------------ mudança
def test_gerente_libera_caixa_para_o_joao_e_fica_gravado(db):
    status, u = como("ana", "PUT", "/api/users/joao", {"liberados": ["caixa"], "retirados": ["reservas"]})
    assert status == 200, u
    assert set(u["codigos"]) == {"mesas", "cartas", "caixa", "tarefas", "fichas"}
    (h,) = db.user_audit.docs
    assert h["acao"] == "permissoes" and h["user_id"] == "joao" and h["por_name"] == "Ana Gerente"
    assert h["antes"]["codigos"] == sorted(P.MODELOS["waiter"]) and h["depois"]["liberados"] == ["caixa"]
    assert db.derrubados == ["joao"]  # tempo real reconecta nas salas novas
    # o servidor já aceita na hora
    assert como("joao", "GET", "/api/cash-register/current")[0] != 403


def test_gerente_nao_libera_financeiro_e_nada_muda(db):
    status, r = como("ana", "PUT", "/api/users/joao", {"liberados": ["financeiro"]})
    assert status == 403 and "financeiro" in r["detail"]
    assert "liberados" not in conta(db, "joao") and db.user_audit.docs == [] and db.derrubados == []


def test_gerente_nao_desfaz_o_que_o_superadmin_liberou(db):
    assert como("ana", "PUT", "/api/users/rita", {"liberados": []})[0] == 403
    status, u = como("ana", "PUT", "/api/users/rita", {"liberados": ["relatorios", "bar"]})
    assert status == 200 and u["liberados"] == ["bar", "relatorios"]


def test_trocar_o_modelo_volta_ao_modelo(db):
    como("ana", "PUT", "/api/users/joao", {"liberados": ["caixa"]})
    status, u = como("ana", "PUT", "/api/users/joao", {"role": "bar"})
    assert status == 200 and u["role"] == "bar" and u["liberados"] == []
    assert set(u["codigos"]) == P.MODELOS["bar"]


@pytest.mark.parametrize("body", [{"name": "Beto 2"}, {"password": "outra-senha-boa"}, {"role": "waiter"},
                                  {"is_active": False}])
def test_gerente_nao_mexe_em_outro_gerente(db, body):
    status, r = como("ana", "PUT", "/api/users/beto", body)
    assert status == 403
    assert conta(db, "beto")["name"] == "Beto Gerente" and conta(db, "beto")["role"] == "admin"


def test_gerente_nao_desativa_nem_desconecta_gerente(db):
    assert como("ana", "DELETE", "/api/users/beto")[0] == 403
    assert como("ana", "POST", "/api/users/beto/revoke-sessions")[0] == 403
    assert como("ana", "POST", "/api/users/joao/revoke-sessions")[0] == 200


def test_superadmin_muda_gerente(db):
    status, u = como("sol", "PUT", "/api/users/beto", {"liberados": ["exportar"], "retirados": ["cmv"]})
    assert status == 200 and "exportar" in u["codigos"] and "cmv" not in u["codigos"]


def test_ninguem_muda_as_proprias_permissoes(db):
    assert como("ana", "PUT", "/api/users/ana", {"liberados": ["financeiro"]})[0] == 403
    assert como("ana", "PUT", "/api/users/ana", {"name": "Ana G.", "role": "admin", "is_active": True})[0] == 200


def test_mudanca_sem_efeito_nao_grava_historico(db):
    assert como("ana", "PUT", "/api/users/joao", {"liberados": ["mesas"]})[0] == 200  # já é do modelo
    assert db.user_audit.docs == [] and db.derrubados == []


# ------------------------------------------------------------------ leitura
def test_me_traz_os_codigos(db):
    conta(db, "joao")["liberados"] = ["caixa"]
    status, me = como("joao", "GET", "/api/auth/me")
    assert status == 200 and "caixa" in me["codigos"] and me["liberados"] == ["caixa"]


def test_historico_e_catalogo(db):
    como("ana", "PUT", "/api/users/joao", {"liberados": ["caixa"]})
    como("sol", "PUT", "/api/users/joao", {"liberados": ["caixa", "estoque"]})
    status, hist = como("ana", "GET", "/api/users/joao/historico")
    assert status == 200 and [h["por_id"] for h in hist] == ["sol", "ana"]  # mais nova primeiro
    assert como("joao", "GET", "/api/users/joao/historico")[0] == 403
    _, cat = como("ana", "GET", "/api/permissoes/catalogo")
    assert set(cat["posso_liberar"]) == P.CODIGOS_DA_EQUIPE and cat["posso_dar_cargo"] is False
    _, cat = como("sol", "GET", "/api/permissoes/catalogo")
    assert set(cat["posso_liberar"]) == P.TODOS and cat["posso_dar_cargo"] is True
