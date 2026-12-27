"""Reservas (reservations.py + rotas /reservations).

Teste OFFLINE (banco falso em memória, sem servidor e sem rede). O relógio do
restaurante é fixado com monkeypatch em reservations.now_local.
Rodar: cd backend && python -m pytest tests/test_reservas.py
"""
from datetime import datetime

import pytest

import reservations
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

# PR 3: Configurações, entrega, bot e cadastro de mesas são do superadmin.
ADMIN = {"id": "u-admin", "name": "Admin Bia", "email": "admin@x", "role": "superadmin", "is_active": True}
CAIXA = {"id": "u-caixa", "name": "Caixa Ana", "email": "caixa@x", "role": "cashier", "is_active": True}
GARCOM = {"id": "u-garcom", "name": "Garçom Leo", "email": "g@x", "role": "waiter", "is_active": True}
COZINHA = {"id": "u-coz", "name": "Cozinha Zé", "email": "c@x", "role": "kitchen", "is_active": True}

# Quarta, 09/12/2026, 18h (horário do restaurante)
QUARTA_18H = datetime(2026, 12, 9, 18, 0, tzinfo=reservations.LOCAL_TZ)


@pytest.fixture
def clock(monkeypatch):
    state = {"now": QUARTA_18H}
    monkeypatch.setattr(reservations, "now_local", lambda: state["now"])
    return state


@pytest.fixture
def db(monkeypatch, clock):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA), dict(GARCOM), dict(COZINHA)]
    fake.tables.docs += [
        {"id": "t-5", "number": 5, "capacity": 4, "status": "available"},
        {"id": "t-6", "number": 6, "capacity": 4, "status": "available"},
    ]

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    return fake


def as_(user, method, path, body=None):
    return call(method, path, token=token_for(user["id"]), body=body)


def reserva(**over):
    body = {"customer_name": "Maria Souza", "customer_phone": "(11) 98888-7777", "date": "2026-12-09",
            "time": "20:00", "people": 4, "area": "salao", "table_id": "t-5",
            "note": "aniversário"}
    body.update(over)
    return body


def criar(user=GARCOM, **over):
    status, res = as_(user, "POST", "/api/reservations", reserva(**over))
    assert status == 201, res
    return res


# =====================================================================
# Criação e validação
# =====================================================================
def test_cria_reserva_confirmada_com_historico(db):
    res = criar()
    assert res["status"] == "confirmed" and res["status_label"] == "Confirmada"
    assert res["customer_phone"] == "11988887777" and res["table_number"] == 5
    assert [h["action"] for h in res["history"]] == ["created"]
    assert res["history"][0]["by_name"] == "Garçom Leo"


@pytest.mark.parametrize("over,trecho", [
    ({"customer_name": "  "}, "nome"),
    ({"date": "09/12/2026"}, "Data"),
    ({"time": "25:00"}, "Hora"),
    ({"people": 0}, "pessoas"),
    ({"people": "4"}, "pessoas"),
    ({"customer_phone": "123"}, "Telefone"),
    ({"customer_phone": "99999-9999"}, "DDD"),
    ({"area": None}, "ambiente"),
    ({"area": "terraço"}, "ambiente"),
    ({"date": "2026-12-08"}, "já passou"),
    ({"table_id": "t-nao-existe"}, "Mesa"),
])
def test_validacao(db, over, trecho):
    status, body = as_(GARCOM, "POST", "/api/reservations", reserva(**over))
    assert status == 400 and trecho.lower() in body["detail"].lower()


def test_lista_do_dia_em_ordem_de_hora(db):
    criar(time="21:00", table_id="t-6")
    criar(time="19:00")
    criar(date="2026-12-10")
    status, lista = as_(GARCOM, "GET", "/api/reservations?date=2026-12-09")
    assert status == 200 and [r["time"] for r in lista] == ["19:00", "21:00"]
    status, hoje = as_(GARCOM, "GET", "/api/reservations")  # sem data: hoje
    assert status == 200 and len(hoje) == 2


# =====================================================================
# Conflito de mesa
# =====================================================================
def test_conflito_mesma_mesa_dentro_da_janela_padrao_da_409(db):
    criar(time="20:00")
    status, body = as_(GARCOM, "POST", "/api/reservations", reserva(time="21:00", customer_name="João"))
    assert status == 409
    assert body["detail"]["window_minutes"] == 90 and body["detail"]["can_force"] is False
    assert "mesa 5" in body["detail"]["message"].lower() and "20:00" in body["detail"]["message"]


def test_sem_conflito_fora_da_janela_outra_mesa_sem_mesa_ou_cancelada(db):
    primeira = criar(time="20:00")
    criar(time="21:30", customer_name="Fora da janela (90 min exatos)")
    criar(time="20:00", table_id="t-6", customer_name="Outra mesa")
    criar(time="20:00", table_id=None, customer_name="Sem mesa")
    criar(time="20:00", table_id=None, customer_name="Sem mesa 2")
    assert as_(CAIXA, "PATCH", f"/api/reservations/{primeira['id']}/status", {"status": "cancelled"})[0] == 200
    criar(time="19:45", customer_name="Depois do cancelamento")


def test_conflito_na_virada_do_dia(db):
    criar(time="23:30")
    status, _ = as_(GARCOM, "POST", "/api/reservations", reserva(date="2026-12-10", time="00:15"))
    assert status == 409


def test_editar_nao_conflita_com_ela_mesma_mas_conflita_com_outra(db):
    a = criar(time="19:00")
    criar(time="21:00", customer_name="João")
    status, body = as_(GARCOM, "PUT", f"/api/reservations/{a['id']}", reserva(time="19:30", people=6))
    assert status == 200 and body["people"] == 6
    assert body["history"][-1]["action"] == "edited" and body["history"][-1]["before"] == {"people": 4, "time": "19:00"}
    status, _ = as_(GARCOM, "PUT", f"/api/reservations/{a['id']}", reserva(time="20:00"))
    assert status == 409


# =====================================================================
# Janela configurável
# =====================================================================
def test_janela_configuravel_pelo_admin(db):
    status, cfg = as_(GARCOM, "GET", "/api/reservations/settings")
    assert status == 200 and cfg["conflict_window_minutes"] == 90
    assert as_(GARCOM, "PUT", "/api/reservations/settings", {"conflict_window_minutes": 30})[0] == 403
    assert as_(CAIXA, "PUT", "/api/reservations/settings", {"conflict_window_minutes": 30})[0] == 403
    assert as_(ADMIN, "PUT", "/api/reservations/settings", {"conflict_window_minutes": 5})[0] == 400
    assert as_(ADMIN, "PUT", "/api/reservations/settings", {"conflict_window_minutes": "60"})[0] == 400
    status, cfg = as_(ADMIN, "PUT", "/api/reservations/settings", {"conflict_window_minutes": 30})
    assert status == 200 and cfg["conflict_window_minutes"] == 30

    criar(time="20:00")
    criar(time="20:30", customer_name="Com 30 min já não conflita")
    status, body = as_(GARCOM, "POST", "/api/reservations", reserva(time="20:15"))
    assert status == 409 and body["detail"]["window_minutes"] == 30


def test_janela_maior_pega_conflito_que_a_padrao_nao_pega(db):
    as_(ADMIN, "PUT", "/api/reservations/settings", {"conflict_window_minutes": 180})
    criar(time="18:00")
    status, _ = as_(GARCOM, "POST", "/api/reservations", reserva(time="20:30"))
    assert status == 409


def test_janela_invalida_no_banco_vira_padrao(db):
    db.settings.docs.append({"_id": "reservations", "conflict_window_minutes": "lixo"})
    status, cfg = as_(GARCOM, "GET", "/api/reservations/settings")
    assert status == 200 and cfg["conflict_window_minutes"] == 90


# =====================================================================
# Forçar com motivo
# =====================================================================
@pytest.mark.parametrize("user", [ADMIN, CAIXA])
def test_admin_e_caixa_forcam_com_motivo_que_vai_para_o_history(db, user):
    primeira = criar(time="20:00")
    status, body = as_(user, "POST", "/api/reservations", reserva(time="20:30", customer_name="João"))
    assert status == 409 and body["detail"]["can_force"] is True
    status, res = as_(user, "POST", "/api/reservations",
                      reserva(time="20:30", customer_name="João", force_reason="  mesa  juntada com a 6 "))
    assert status == 201, res
    forced = res["history"][-1]
    assert forced["action"] == "forced_conflict" and forced["reason"] == "mesa juntada com a 6"
    assert forced["conflict_ids"] == [primeira["id"]] and forced["by_name"] == user["name"]


def test_garcom_nao_forca(db):
    criar(time="20:00")
    status, body = as_(GARCOM, "POST", "/api/reservations", reserva(time="20:30", force_reason="cliente VIP"))
    assert status == 403
    assert len(db.reservations.docs) == 1


def test_forcar_na_edicao_registra_motivo(db):
    criar(time="20:00")
    b = criar(time="22:00", customer_name="João")
    assert as_(CAIXA, "PUT", f"/api/reservations/{b['id']}", reserva(time="20:30"))[0] == 409
    status, res = as_(CAIXA, "PUT", f"/api/reservations/{b['id']}", reserva(time="20:30", force_reason="grupo grande"))
    assert status == 200 and [h["action"] for h in res["history"]] == ["created", "edited", "forced_conflict"]


def test_motivo_sem_conflito_nao_gera_registro_de_forcar(db):
    res = criar(user=GARCOM, force_reason="à toa")
    assert [h["action"] for h in res["history"]] == ["created"]


# =====================================================================
# Status e permissões
# =====================================================================
@pytest.mark.parametrize("status_novo", ["cancelled", "no_show"])
def test_garcom_nao_cancela_nem_marca_nao_compareceu(db, status_novo):
    res = criar()
    status, _ = as_(GARCOM, "PATCH", f"/api/reservations/{res['id']}/status", {"status": status_novo})
    assert status == 403
    assert db.reservations.docs[0]["status"] == "confirmed"


@pytest.mark.parametrize("user", [ADMIN, CAIXA])
@pytest.mark.parametrize("status_novo,rotulo", [("cancelled", "Cancelada"), ("no_show", "Não compareceu")])
def test_admin_e_caixa_cancelam_e_marcam_nao_compareceu(db, user, status_novo, rotulo):
    res = criar()
    status, body = as_(user, "PATCH", f"/api/reservations/{res['id']}/status",
                       {"status": status_novo, "note": "ligou avisando"})
    assert status == 200 and body["status"] == status_novo and body["status_label"] == rotulo
    assert body["history"][-1] == {**body["history"][-1], "action": status_novo, "note": "ligou avisando",
                                   "by_name": user["name"]}
    # Status final: não volta nem edita.
    assert as_(user, "PATCH", f"/api/reservations/{res['id']}/status", {"status": "arrived"})[0] == 409
    assert as_(user, "PUT", f"/api/reservations/{res['id']}", reserva())[0] == 409


def test_chegou_pelo_garcom_abre_a_mesa(db):
    res = criar()
    status, body = as_(GARCOM, "PATCH", f"/api/reservations/{res['id']}/status", {"status": "arrived"})
    assert status == 200 and body["status_label"] == "Chegou"
    assert body["table"]["id"] == "t-5" and body["table"]["status"] == "occupied"
    assert body["table_had_open_order"] is False
    assert db.tables.docs[0]["status"] == "occupied"


def test_chegou_com_comanda_aberta_na_mesa_nao_mexe_na_mesa(db):
    db.tables.docs[0]["status"] = "occupied"
    db.orders.docs.append({"id": "o-1", "table_id": "t-5", "is_closed": False})
    res = criar(time="20:00")
    status, body = as_(GARCOM, "PATCH", f"/api/reservations/{res['id']}/status", {"status": "arrived"})
    assert status == 200 and body["status"] == "arrived" and body["table_had_open_order"] is True


def test_chegou_sem_mesa_so_muda_o_status(db):
    res = criar(table_id=None)
    status, body = as_(GARCOM, "PATCH", f"/api/reservations/{res['id']}/status", {"status": "arrived"})
    assert status == 200 and body["table"] is None
    assert all(t["status"] == "available" for t in db.tables.docs)


def test_chegou_continua_ocupando_a_mesa_na_checagem(db):
    res = criar(time="20:00")
    as_(GARCOM, "PATCH", f"/api/reservations/{res['id']}/status", {"status": "arrived"})
    assert as_(GARCOM, "POST", "/api/reservations", reserva(time="21:00"))[0] == 409


def test_status_invalido_e_reserva_inexistente(db):
    res = criar()
    assert as_(ADMIN, "PATCH", f"/api/reservations/{res['id']}/status", {"status": "bogus"})[0] == 400
    # Já confirmada: aprovar de novo não vale.
    assert as_(ADMIN, "PATCH", f"/api/reservations/{res['id']}/status", {"status": "confirmed", "table_id": "t-5"})[0] == 409
    assert as_(ADMIN, "PATCH", "/api/reservations/nao-existe/status", {"status": "cancelled"})[0] == 404
    assert as_(ADMIN, "PUT", "/api/reservations/nao-existe", reserva())[0] == 404


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/reservations"), ("POST", "/api/reservations"), ("GET", "/api/reservations/upcoming"),
    ("GET", "/api/reservations/settings"),
])
def test_cozinha_e_anonimo_nao_acessam(db, method, path):
    assert as_(COZINHA, method, path, reserva())[0] == 403
    assert call(method, path, body=reserva())[0] in (401, 403)


# =====================================================================
# Aviso na tela de Mesas
# =====================================================================
def test_proximas_2_horas_so_confirmadas_com_mesa(db, clock):
    cancelada = criar(time="19:45", customer_name="Cancelada")
    as_(CAIXA, "PATCH", f"/api/reservations/{cancelada['id']}/status", {"status": "cancelled"})
    criar(time="17:45", customer_name="Atrasada 15 min")
    criar(time="19:30", table_id="t-6", customer_name="Dentro")
    criar(time="20:30", customer_name="Depois das 2h")
    criar(time="19:00", table_id=None, customer_name="Sem mesa")
    status, lista = as_(GARCOM, "GET", "/api/reservations/upcoming")
    assert status == 200
    assert [r["customer_name"] for r in lista] == ["Atrasada 15 min", "Dentro"]
    assert set(lista[0]) == {"id", "table_id", "date", "time", "people", "customer_name"}  # sem telefone


def test_proximas_atravessa_a_meia_noite(db, clock):
    clock["now"] = datetime(2026, 12, 9, 23, 30, tzinfo=reservations.LOCAL_TZ)
    criar(date="2026-12-10", time="00:30")
    status, lista = as_(GARCOM, "GET", "/api/reservations/upcoming")
    assert status == 200 and len(lista) == 1
