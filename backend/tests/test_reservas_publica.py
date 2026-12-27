"""Página pública de reservas (/api/public/reservas) e aprovação pela equipe.

Teste OFFLINE (banco falso em memória, sem servidor e sem rede). O relógio do
restaurante é fixado com monkeypatch em reservations.now_local.
Rodar: cd backend && python -m pytest tests/test_reservas_publica.py
"""
from datetime import datetime, timedelta

import pytest

import reservations
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

# PR 3: Configurações, entrega, bot e cadastro de mesas são do superadmin.
ADMIN = {"id": "u-admin", "name": "Admin Bia", "email": "admin@x", "role": "superadmin", "is_active": True}
CAIXA = {"id": "u-caixa", "name": "Caixa Ana", "email": "caixa@x", "role": "cashier", "is_active": True}
GARCOM = {"id": "u-garcom", "name": "Garçom Leo", "email": "g@x", "role": "waiter", "is_active": True}
COZINHA = {"id": "u-coz", "name": "Cozinha Zé", "email": "c@x", "role": "kitchen", "is_active": True}

# Quarta, 09/12/2026, 15h (horário do restaurante)
QUARTA_15H = datetime(2026, 12, 9, 15, 0, tzinfo=reservations.LOCAL_TZ)

HORARIO = {
    "1": None,                                   # segunda fechado
    "2": {"open": "19:00", "close": "00:00"}, "3": {"open": "19:00", "close": "00:00"},
    "4": {"open": "19:00", "close": "00:00"},
    "5": {"open": "19:00", "close": "01:00"}, "6": {"open": "19:00", "close": "01:00"},
    "7": {"open": "19:00", "close": "01:00"},
}


@pytest.fixture
def clock(monkeypatch):
    state = {"now": QUARTA_15H}
    monkeypatch.setattr(reservations, "now_local", lambda: state["now"])
    return state


@pytest.fixture
def db(monkeypatch, clock):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA), dict(GARCOM), dict(COZINHA)]
    fake.tables.docs += [
        {"id": "t-ext8", "number": 30, "capacity": 8, "area": "externa", "status": "available"},
        {"id": "t-5", "number": 5, "capacity": 4, "area": "salao", "status": "available"},
    ]
    fake.settings.docs.append({"_id": "public_config", "whatsapp": "(16) 98888-7777"})

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    status, _ = call("PUT", "/api/reservations/settings", token=token_for(ADMIN["id"]), body={"schedule": HORARIO})
    assert status == 200
    return fake


def as_(user, method, path, body=None):
    return call(method, path, token=token_for(user["id"]), body=body)


_ip = {"n": 0}


def novo_ip():
    _ip["n"] += 1
    return f"203.0.113.{_ip['n'] % 250}"


def config(clock):
    status, cfg = call("GET", "/api/public/reservas/config")
    assert status == 200, cfg
    clock["now"] = clock["now"] + timedelta(seconds=10)  # "preencheu" o formulário
    return cfg


def pedido(**over):
    body = {"customer_name": "Maria Souza", "customer_phone": "(16) 99999-1234", "people": 4,
            "area": "salao", "date": "2026-12-09", "time": "20:00", "note": "aniversário",
            "consent": True, "website": ""}
    body.update(over)
    return body


def enviar(clock, ip=None, token=None, **over):
    cfg = config(clock)
    body = pedido(**over)
    body["form_token"] = token if token is not None else cfg["form_token"]
    return call("POST", "/api/public/reservas", body=body, headers={"X-Forwarded-For": ip or novo_ip()})


# =====================================================================
# Configuração pública: nada de reserva, mesa, capacidade ou ocupação
# =====================================================================
def test_config_publica_so_tem_horario_tolerancia_e_whatsapp(db, clock):
    as_(ADMIN, "POST", "/api/reservations", {"customer_name": "Já reservado", "customer_phone": "16999990000",
                                             "date": "2026-12-09", "time": "20:00", "people": 6,
                                             "area": "externa", "table_id": "t-ext8"})
    status, cfg = call("GET", "/api/public/reservas/config")
    assert status == 200
    assert set(cfg) == {"enabled", "message", "tolerance_minutes", "max_people", "areas", "days", "whatsapp",
                        "privacy_policy_version", "form_token"}
    assert cfg["enabled"] is True and cfg["tolerance_minutes"] == 40 and cfg["whatsapp"] == "5516988887777"  # wa.me precisa do 55
    assert [a["label"] for a in cfg["areas"]] == ["Salão", "Área externa", "Calçada"]
    assert all(set(a) == {"key", "label"} for a in cfg["areas"])  # sem capacidade
    texto = str(cfg)
    for proibido in ("Já reservado", "16999990000", "t-ext8", "capacity", "occupancy", "people\":"):
        assert proibido not in texto
    # Hoje (quarta) a partir das 17h (2 h de antecedência), segunda fora, sexta até 00:00.
    dias = {d["date"]: d["times"] for d in cfg["days"]}
    assert dias["2026-12-09"][0] == "19:00" and dias["2026-12-09"][-1] == "23:00"
    assert "2026-12-14" not in dias  # segunda
    assert dias["2026-12-11"][-1] == "00:00"  # sexta: último horário 1 h antes de fechar à 01h


def test_sem_horario_configurado_pagina_fica_fechada(monkeypatch, clock):
    fake = FakeDB()

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    status, cfg = call("GET", "/api/public/reservas/config")
    assert status == 200 and cfg["enabled"] is False and cfg["days"] == [] and cfg["whatsapp"] is None


def test_whatsapp_so_das_configuracoes(db, clock):
    db.settings.docs = [d for d in db.settings.docs if d["_id"] != "public_config"]
    _, cfg = call("GET", "/api/public/reservas/config")
    assert cfg["whatsapp"] is None  # nunca o número de reserva do código


# =====================================================================
# Criação pública
# =====================================================================
def test_cria_pedido_pendente_e_nao_devolve_dados(db, clock):
    status, body = enviar(clock)
    assert status == 201 and body == {"ok": True}
    res = db.reservations.docs[0]
    assert res["status"] == "pending" and res["origin"] == "online" and res["table_id"] is None
    assert res["customer_phone"] == "16999991234" and res["area"] == "salao"
    assert res["consent"]["policy_version"] and [h["action"] for h in res["history"]] == ["requested"]


def test_madrugada_de_sexta_vai_para_sabado_no_calendario(db, clock):
    status, _ = enviar(clock, date="2026-12-11", time="00:00")
    assert status == 201
    res = db.reservations.docs[0]
    assert res["date"] == "2026-12-12" and res["time"] == "00:00"
    # Na lista da equipe aparece na noite de sexta, marcada como madrugada.
    _, lista = as_(CAIXA, "GET", "/api/reservations?date=2026-12-11")
    assert [r["after_midnight"] for r in lista] == [True]


@pytest.mark.parametrize("telefone", ["", "99999-1234", "123456789", "55 16 99999-12345", None])
def test_telefone_invalido(db, clock, telefone):
    status, body = enviar(clock, customer_phone=telefone)
    assert status == 400 and "telefone" in body["detail"].lower()
    assert db.reservations.docs == []


@pytest.mark.parametrize("telefone", ["(16) 3333-4444", "16999991234", "+55 (16) 99999-1234"])
def test_telefone_valido_de_10_a_13_digitos(db, clock, telefone):
    assert enviar(clock, customer_phone=telefone)[0] == 201


def test_dia_fechado(db, clock):
    status, body = enviar(clock, date="2026-12-14")  # segunda
    assert status == 400 and "Não abrimos nesse dia" in body["detail"]


def test_data_fechada_pelo_admin(db, clock):
    as_(ADMIN, "PUT", "/api/reservations/settings", {"closed_dates": ["2026-12-24"]})
    status, body = enviar(clock, date="2026-12-24")
    assert status == 400 and "Não abrimos" in body["detail"]


@pytest.mark.parametrize("hora", ["18:30", "23:30", "00:00", "20:15"])
def test_horario_fora_do_funcionamento_na_quarta(db, clock, hora):
    status, body = enviar(clock, time=hora)
    assert status == 400 and "horário" in body["detail"].lower()


def test_horario_vem_das_configuracoes(db, clock):
    as_(ADMIN, "PUT", "/api/reservations/settings", {"schedule": {**HORARIO, "3": {"open": "18:00", "close": "23:00"}}})
    assert enviar(clock, time="18:00")[0] == 201
    assert enviar(clock, time="22:30")[0] == 400  # agora o último horário é 22:00


def test_antecedencia_minima_e_data_passada(db, clock):
    clock["now"] = datetime(2026, 12, 9, 18, 30, tzinfo=reservations.LOCAL_TZ)
    assert enviar(clock, time="19:30")[0] == 400   # menos de 2 h
    assert enviar(clock, time="21:00")[0] == 201
    assert enviar(clock, date="2026-12-08")[0] == 400


def test_consentimento_obrigatorio(db, clock):
    status, body = enviar(clock, consent=False)
    assert status == 400 and "privacidade" in body["detail"]


def test_grupo_grande_demais_para_o_site(db, clock):
    status, body = enviar(clock, people=31)
    assert status == 400 and "WhatsApp" in body["detail"]


def test_ambiente_obrigatorio(db, clock):
    assert enviar(clock, area="")[0] == 400
    assert enviar(clock, area="terraço")[0] == 400


# =====================================================================
# Capacidade da área externa (20 pessoas)
# =====================================================================
def test_area_externa_aceita_ate_20_e_recusa_o_21(db, clock):
    for i, people in enumerate((8, 5, 5, 2)):
        status, _ = enviar(clock, area="externa", people=people, customer_phone=f"1699999{i:04d}")
        assert status == 201
    status, body = enviar(clock, area="externa", people=1, customer_phone="16988880000")
    assert status == 409
    assert body["detail"] == "Não temos lugar na Área externa nesse horário. Escolha outro ambiente ou horário."
    # Fora da janela de 90 min já cabe; o salão continua sem limite.
    assert enviar(clock, area="externa", people=4, time="21:30", customer_phone="16988880001")[0] == 201
    assert enviar(clock, area="salao", people=25, customer_phone="16988880002")[0] == 201


def test_grupo_maior_que_a_area_externa(db, clock):
    status, body = enviar(clock, area="externa", people=21)
    assert status == 409 and body["detail"] == "Para um grupo maior, escolha o salão."


def test_mensagem_de_lotacao_nunca_tem_numeros(db, clock):
    enviar(clock, area="externa", people=19)
    status, body = enviar(clock, area="externa", people=2)
    assert status == 409 and not any(ch.isdigit() for ch in body["detail"])
    assert set(body) == {"detail"}


def test_cancelada_e_recusada_liberam_lugar(db, clock):
    enviar(clock, area="externa", people=20)
    pend = db.reservations.docs[0]
    assert as_(CAIXA, "PATCH", f"/api/reservations/{pend['id']}/status",
               {"status": "rejected", "note": "sem mesa"})[0] == 200
    assert enviar(clock, area="externa", people=20, customer_phone="16988881111")[0] == 201


def test_capacidade_configuravel(db, clock):
    as_(ADMIN, "PUT", "/api/reservations/settings", {"capacities": {"salao": None, "externa": 10, "calcada": 6}})
    assert enviar(clock, area="externa", people=11)[0] == 409
    assert enviar(clock, area="calcada", people=6)[0] == 201
    assert enviar(clock, area="calcada", people=1, customer_phone="16988882222")[0] == 409


# =====================================================================
# Proteção: limite por IP, campo isca, token do formulário, telefone repetido
# =====================================================================
def test_limite_de_requisicoes_por_ip(db, clock):
    ip = "198.51.100.7"
    for i in range(5):
        status, _ = enviar(clock, ip=ip, customer_phone=f"1699998{i:04d}")
        assert status == 201
    status, body = enviar(clock, ip=ip, customer_phone="16999970000")
    assert status == 429
    assert enviar(clock, ip="198.51.100.8", customer_phone="16999970001")[0] == 201  # outro IP
    # Só o hash do IP vai para o banco.
    assert all(ip not in d["_id"] for d in db.public_rate_limits.docs)


def test_ip_forjado_no_comeco_do_forwarded_nao_escapa_do_limite(db, clock):
    for i in range(6):
        status, _ = enviar(clock, ip=f"10.0.0.{i}, 198.51.100.9", customer_phone=f"1699996{i:04d}")
    assert status == 429


def test_campo_isca_finge_sucesso_e_nao_grava(db, clock):
    status, body = enviar(clock, website="http://spam.example")
    assert status == 201 and body == {"ok": True}
    assert db.reservations.docs == []


def test_token_ausente_adulterado_ou_rapido_demais(db, clock):
    assert enviar(clock, token="")[0] == 400
    assert enviar(clock, token="123.abc.xyz")[0] == 400
    _, cfg = call("GET", "/api/public/reservas/config")  # sem esperar
    status, body = call("POST", "/api/public/reservas", body={**pedido(), "form_token": cfg["form_token"]},
                        headers={"X-Forwarded-For": novo_ip()})
    assert status == 400 and db.reservations.docs == []


def test_no_maximo_2_pendentes_por_telefone(db, clock):
    assert enviar(clock)[0] == 201
    assert enviar(clock, time="21:00")[0] == 201
    assert enviar(clock, time="22:00")[0] == 429


# =====================================================================
# Aprovação e recusa pela equipe
# =====================================================================
def pendente(clock, **over):
    assert enviar(clock, **over)[0] == 201


def test_caixa_aprova_escolhendo_a_mesa(db, clock):
    pendente(clock, area="externa", people=6)
    res = db.reservations.docs[0]
    assert as_(CAIXA, "PATCH", f"/api/reservations/{res['id']}/status", {"status": "confirmed"})[0] == 400  # sem mesa
    status, body = as_(CAIXA, "PATCH", f"/api/reservations/{res['id']}/status",
                       {"status": "confirmed", "table_id": "t-ext8"})
    assert status == 200 and body["status"] == "confirmed" and body["status_label"] == "Confirmada"
    assert body["table_number"] == 30 and body["history"][-1]["action"] == "confirmed"
    assert body["history"][-1]["by_name"] == "Caixa Ana"


def test_garcom_nao_aprova_nem_recusa(db, clock):
    pendente(clock)
    res = db.reservations.docs[0]
    assert as_(GARCOM, "PATCH", f"/api/reservations/{res['id']}/status",
               {"status": "confirmed", "table_id": "t-5"})[0] == 403
    assert as_(GARCOM, "PATCH", f"/api/reservations/{res['id']}/status",
               {"status": "rejected", "note": "x"})[0] == 403
    # Pendente não pode "chegar" antes de aprovar.
    assert as_(GARCOM, "PATCH", f"/api/reservations/{res['id']}/status", {"status": "arrived"})[0] == 409


def test_recusa_exige_motivo_e_vai_para_o_history(db, clock):
    pendente(clock)
    res = db.reservations.docs[0]
    assert as_(ADMIN, "PATCH", f"/api/reservations/{res['id']}/status", {"status": "rejected"})[0] == 400
    status, body = as_(ADMIN, "PATCH", f"/api/reservations/{res['id']}/status",
                       {"status": "rejected", "note": "casa fechada para evento"})
    assert status == 200 and body["status_label"] == "Recusada"
    assert body["history"][-1] == {**body["history"][-1], "action": "rejected", "note": "casa fechada para evento"}
    assert as_(ADMIN, "PATCH", f"/api/reservations/{res['id']}/status",
               {"status": "confirmed", "table_id": "t-5"})[0] == 409


def test_aprovar_com_conflito_de_mesa_pede_motivo(db, clock):
    as_(CAIXA, "POST", "/api/reservations", {"customer_name": "Interna", "date": "2026-12-09", "time": "20:30",
                                             "people": 2, "area": "salao", "table_id": "t-5"})
    pendente(clock)
    res = next(r for r in db.reservations.docs if r["status"] == "pending")
    status, body = as_(CAIXA, "PATCH", f"/api/reservations/{res['id']}/status",
                       {"status": "confirmed", "table_id": "t-5"})
    assert status == 409 and body["detail"]["can_force"] is True
    status, body = as_(CAIXA, "PATCH", f"/api/reservations/{res['id']}/status",
                       {"status": "confirmed", "table_id": "t-5", "force_reason": "mesa juntada"})
    assert status == 200 and [h["action"] for h in body["history"]][-2:] == ["confirmed", "forced_conflict"]


def test_pendente_nao_conflita_com_mesa(db, clock):
    pendente(clock)
    status, _ = as_(GARCOM, "POST", "/api/reservations", {"customer_name": "Interna", "date": "2026-12-09",
                                                         "time": "20:00", "people": 2, "area": "salao",
                                                         "table_id": "t-5"})
    assert status == 201


def test_equipe_acima_da_capacidade_so_forca_com_motivo(db, clock):
    pendente(clock, area="externa", people=18)
    body = {"customer_name": "Interna", "date": "2026-12-09", "time": "20:00", "people": 4, "area": "externa"}
    status, resp = as_(GARCOM, "POST", "/api/reservations", body)
    assert status == 409 and resp["detail"]["capacity"] is True and resp["detail"]["can_force"] is False
    assert as_(GARCOM, "POST", "/api/reservations", {**body, "force_reason": "cliente fiel"})[0] == 403
    status, res = as_(CAIXA, "POST", "/api/reservations", {**body, "force_reason": "cadeiras extras"})
    assert status == 201 and res["history"][-1]["action"] == "forced_capacity"


def test_area_externa_nunca_fica_sem_limite(db, clock):
    # Campo em branco na tela de configurações (null) não pode liberar a área externa.
    status, body = as_(ADMIN, "PUT", "/api/reservations/settings",
                       {"capacities": {"salao": None, "externa": None, "calcada": None}})
    assert status == 200 and body["capacities"]["externa"] == 20
    assert body["capacities"]["salao"] is None
    antiga = {"capacities": {"salao": None, "externa": None, "calcada": None}}
    assert reservations.settings_from_doc(antiga)["capacities"]["externa"] == 20
    assert enviar(clock, area="externa", people=20)[0] == 201
    assert enviar(clock, area="externa", people=1, customer_phone="16988884444")[0] == 409


# =====================================================================
# Ocupação e pendentes: só equipe
# =====================================================================
def test_ocupacao_por_ambiente_e_horario(db, clock):
    pendente(clock, area="externa", people=8)
    pendente(clock, area="externa", people=6, time="20:30", customer_phone="16988883333")
    status, occ = as_(CAIXA, "GET", "/api/reservations/occupancy?date=2026-12-09")
    assert status == 200
    externa = next(a for a in occ["areas"] if a["area"] == "externa")
    assert externa["capacity"] == 20 and externa["label"] == "Área externa"
    by_time = {s["time"]: s["people"] for s in externa["slots"]}
    assert by_time["20:00"] == 14 and by_time["19:00"] == 8 and by_time["22:00"] == 0


def test_lista_de_pendentes(db, clock):
    pendente(clock)
    pendente(clock, date="2026-12-10", customer_phone="16988884444")
    status, lista = as_(CAIXA, "GET", "/api/reservations?status=pending")
    assert status == 200 and len(lista) == 2 and all(r["status_label"] == "Pendente" for r in lista)


@pytest.mark.parametrize("path", ["/api/reservations/occupancy", "/api/reservations?status=pending",
                                  "/api/reservations/settings"])
def test_ocupacao_e_pendentes_exigem_login_da_equipe(db, path):
    # Sem token o HTTPBearer do FastAPI 0.110 responde 403 "Not authenticated" (vale para a API toda);
    # token inválido dá 401.
    status, body = call("GET", path)
    assert status == 403 and body["detail"] == "Not authenticated"
    assert call("GET", path, token="token-invalido")[0] == 401
    assert as_(COZINHA, "GET", path)[0] == 403


def test_settings_so_admin_salva(db):
    assert as_(CAIXA, "PUT", "/api/reservations/settings", {"tolerance_minutes": 30})[0] == 403
    status, body = as_(ADMIN, "PUT", "/api/reservations/settings", {"tolerance_minutes": 30})
    assert status == 200 and body["tolerance_minutes"] == 30 and body["schedule"]["5"]["close"] == "01:00"
    assert as_(ADMIN, "PUT", "/api/reservations/settings", {"capacities": {"externa": 0}})[0] == 400


def test_mesa_ganha_ambiente(db):
    assert as_(ADMIN, "PUT", "/api/tables/t-5", {"area": "calcada"})[0] == 200
    assert db.tables.docs[1]["area"] == "calcada"
    assert as_(ADMIN, "PUT", "/api/tables/t-5", {"area": "terraço"})[0] == 400
