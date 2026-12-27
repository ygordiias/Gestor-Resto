"""PR 3 (decisão 5 e P2): ligar/desligar a entrega na tela do Caixa, com registro.

Teste OFFLINE. Rodar: cd backend && python -m pytest tests/test_entrega_no_caixa.py
"""
import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

PESSOAS = {"sol": "superadmin", "ana": "admin", "carla": "cashier", "yuri": "waiter"}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [{"id": i, "name": i.title(), "email": f"{i}@x", "role": r, "is_active": True}
                        for i, r in PESSOAS.items()]
    fake.users.docs.append({"id": "lia", "name": "Lia", "email": "lia@x", "role": "waiter", "is_active": True,
                            "liberados": ["entrega_ligar"]})
    fake.users.docs.append({"id": "bia", "name": "Bia", "email": "bia@x", "role": "cashier", "is_active": True,
                            "retirados": ["entrega_ligar"]})
    monkeypatch.setattr(server, "db", fake)
    return fake


def ativa(quem, body):
    return call("PUT", "/api/delivery-settings/ativa", token_for(quem), body=body)


@pytest.mark.parametrize("quem", ["carla", "ana", "sol", "lia"])
def test_caixa_gerente_superadmin_e_quem_tem_o_codigo_ligam_e_desligam(db, quem):
    status, cfg = ativa(quem, {"enabled": False})
    assert status == 200 and cfg["enabled"] is False
    (r,) = db.delivery_audit.docs
    assert r["acao"] == "desligar" and r["por_id"] == quem and r["onde"] == "caixa" and r["em"]
    assert ativa(quem, {"enabled": True})[1]["enabled"] is True
    assert [x["acao"] for x in db.delivery_audit.docs] == ["desligar", "ligar"]


@pytest.mark.parametrize("quem", ["yuri", "bia"])
def test_sem_o_codigo_nao_mexe(db, quem):
    assert ativa(quem, {"enabled": False})[0] == 403
    assert db.delivery_audit.docs == []


def test_botao_so_liga_e_desliga(db):
    assert ativa("carla", {"enabled": "não"})[0] == 400
    assert ativa("carla", {"enabled": False, "min_order": 0})[0] == 400  # regras só em Configurações
    assert call("PUT", "/api/delivery-settings", token_for("carla"), body={"enabled": False})[0] == 403
    assert call("PUT", "/api/delivery-settings", token_for("ana"), body={"enabled": False})[0] == 403  # P1


def test_mesmo_estado_nao_grava_registro(db):
    ativa("carla", {"enabled": True})  # já começa ligada
    assert db.delivery_audit.docs == []


def test_configuracoes_tambem_registra_e_historico(db):
    assert call("PUT", "/api/delivery-settings", token_for("sol"), body={"enabled": False})[0] == 200
    ativa("carla", {"enabled": True})
    status, hist = call("GET", "/api/delivery-settings/historico", token_for("carla"))
    assert status == 200 and [(h["onde"], h["acao"]) for h in hist] == [("caixa", "ligar"), ("configuracoes", "desligar")]
    assert call("GET", "/api/delivery-settings/historico", token_for("yuri"))[0] == 403
