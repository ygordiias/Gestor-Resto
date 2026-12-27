"""Horário único da loja (store_hours.py): delivery, retirada e reservas.

Teste OFFLINE (banco falso em memória). Relógio fixado em reservations.now_local.
Rodar: cd backend && python -m pytest tests/test_horario_loja.py
"""
from datetime import datetime, timezone

import pytest

import reservations
import store_hours
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

# PR 3: Configurações, entrega, bot e cadastro de mesas são do superadmin.
ADMIN = {"id": "u-admin", "name": "Admin Bia", "email": "admin@x", "role": "superadmin", "is_active": True}
CAIXA = {"id": "u-caixa", "name": "Caixa Ana", "email": "caixa@x", "role": "cashier", "is_active": True}
TZ = reservations.LOCAL_TZ

HORARIO = {
    "1": None,
    "2": {"open": "19:00", "close": "00:00"}, "3": {"open": "19:00", "close": "00:00"},
    "4": {"open": "19:00", "close": "00:00"},
    "5": {"open": "19:00", "close": "01:00"}, "6": {"open": "19:00", "close": "01:00"},
    "7": {"open": "19:00", "close": "01:00"},
}
HORAS = {"schedule": HORARIO, "closed_dates": []}

QUARTA_15H = datetime(2026, 12, 9, 15, 0, tzinfo=TZ)
QUARTA_20H = datetime(2026, 12, 9, 20, 0, tzinfo=TZ)
SABADO_0030 = datetime(2026, 12, 12, 0, 30, tzinfo=TZ)   # madrugada da sexta
SEGUNDA_0130 = datetime(2026, 12, 14, 1, 30, tzinfo=TZ)  # depois do fechamento de domingo; segunda fechada


@pytest.fixture
def clock(monkeypatch):
    state = {"now": QUARTA_20H}
    monkeypatch.setattr(reservations, "now_local", lambda: state["now"])
    return state


@pytest.fixture
def db(monkeypatch, clock):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA)]
    fake.categories.docs.append({"id": "c1", "name": "Lanches", "type": "food"})
    fake.products.docs.append({"id": "p1", "name": "X-Emaús", "price": 30.0, "type": "food",
                               "category_id": "c1", "is_available": True})

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    return fake


def admin(method, path, body=None):
    return call(method, path, token=token_for(ADMIN["id"]), body=body)


def pedido():
    return call("POST", "/api/public/pedido", headers={"x-forwarded-for": "203.0.113.9"}, body={
        "customer_name": "Cliente", "customer_phone": "16900000000", "delivery_type": "retirada",
        "payment_method": "pix", "items": [{"product_id": "p1", "name": "x", "price": 1, "quantity": 1}]})


# ---------------------------------------------------------------- status (puro)
@pytest.mark.parametrize("agora, aberto, texto", [
    (QUARTA_20H, True, "Aberto agora · fecha amanhã às 00:00"),
    (QUARTA_15H, False, "Fechado agora · abre hoje às 19:00"),
    (SABADO_0030, True, "Aberto agora · fecha hoje às 01:00"),
    (SEGUNDA_0130, False, "Fechado agora · abre amanhã às 19:00"),
])
def test_status_com_texto(agora, aberto, texto):
    st = store_hours.status(HORAS, agora)
    assert st["configured"] is True
    assert st["is_open"] is aberto
    assert st["label"] == texto


def test_data_fechada_pula_para_a_proxima_abertura():
    horas = {"schedule": HORARIO, "closed_dates": ["2026-12-09"]}
    st = store_hours.status(horas, QUARTA_15H)
    assert st["is_open"] is False
    assert st["label"] == "Fechado agora · abre amanhã às 19:00"


def test_proxima_abertura_com_dia_da_semana():
    horas = {"schedule": HORARIO, "closed_dates": ["2026-12-15"]}   # terça fechada
    st = store_hours.status(horas, SEGUNDA_0130)
    assert st["label"] == "Fechado agora · abre quarta às 19:00"
    assert st["next_open"] == "2026-12-16T19:00:00-03:00"


def test_sem_horario_configurado_conta_como_aberto():
    vazio = {"schedule": {str(d): None for d in range(1, 8)}, "closed_dates": []}
    st = store_hours.status(vazio, QUARTA_15H)
    assert st == {"configured": False, "is_open": True, "label": "", "closes_at": None, "next_open": None}


# ---------------------------------------------------------------- migração e espelho
def test_horario_das_reservas_vira_o_da_loja_sem_perder_nada(db):
    db.settings.docs.append({"_id": "reservations", "schedule": HORARIO, "closed_dates": ["2026-12-24"],
                             "tolerance_minutes": 25})
    status, body = admin("GET", "/api/settings/store-hours")
    assert status == 200
    assert body["schedule"] == HORARIO
    assert body["closed_dates"] == ["2026-12-24"]
    assert body["status"]["is_open"] is True


def test_salvar_na_loja_espelha_nas_reservas_para_o_rollback(db):
    status, _ = admin("PUT", "/api/settings/store-hours", {"schedule": HORARIO, "closed_dates": ["2026-12-31"]})
    assert status == 200
    res_doc = next(d for d in db.settings.docs if d["_id"] == "reservations")
    assert res_doc["schedule"] == HORARIO
    assert res_doc["closed_dates"] == ["2026-12-31"]
    status, res = admin("GET", "/api/reservations/settings")
    assert res["schedule"] == HORARIO and res["closed_dates"] == ["2026-12-31"]


def test_salvar_pelas_reservas_tambem_muda_a_loja(db):
    admin("PUT", "/api/settings/store-hours", {"schedule": HORARIO, "closed_dates": []})
    outro = dict(HORARIO, **{"1": {"open": "18:00", "close": "22:00"}})
    status, _ = admin("PUT", "/api/reservations/settings", {"schedule": outro})
    assert status == 200
    _, body = admin("GET", "/api/settings/store-hours")
    assert body["schedule"]["1"] == {"open": "18:00", "close": "22:00"}


def test_salvar_outra_configuracao_das_reservas_nao_apaga_o_horario(db):
    admin("PUT", "/api/settings/store-hours", {"schedule": HORARIO, "closed_dates": ["2026-12-24"]})
    status, _ = admin("PUT", "/api/reservations/settings", {"tolerance_minutes": 30})
    assert status == 200
    _, body = admin("GET", "/api/settings/store-hours")
    assert body["schedule"] == HORARIO and body["closed_dates"] == ["2026-12-24"]


def test_horario_invalido(db):
    status, body = admin("PUT", "/api/settings/store-hours",
                         {"schedule": dict(HORARIO, **{"2": {"open": "19:00", "close": "19:00"}})})
    assert status == 400
    assert "iguais" in body["detail"]


def test_so_admin_altera(db):
    status, _ = call("PUT", "/api/settings/store-hours", token=token_for(CAIXA["id"]), body=HORAS)
    assert status == 403
    status, _ = call("GET", "/api/settings/store-hours")
    assert status in (401, 403)


# ---------------------------------------------------------------- site
def test_config_publica_mostra_aberto_ou_fechado(db, clock):
    admin("PUT", "/api/settings/store-hours", HORAS)
    clock["now"] = QUARTA_15H
    status, cfg = call("GET", "/api/public/config")
    assert status == 200
    assert cfg["store_status"]["is_open"] is False
    assert cfg["store_status"]["label"] == "Fechado agora · abre hoje às 19:00"


def test_loja_fechada_nao_recebe_pedido(db, clock):
    admin("PUT", "/api/settings/store-hours", HORAS)
    clock["now"] = QUARTA_15H
    status, body = pedido()
    assert status == 409
    assert body["detail"].startswith("Fechado agora · abre hoje às 19:00")
    assert db.orders.docs == []


def test_loja_aberta_recebe_pedido(db, clock):
    admin("PUT", "/api/settings/store-hours", HORAS)
    clock["now"] = QUARTA_20H
    status, _ = pedido()
    assert status == 200
    assert len(db.orders.docs) == 1


# ------------------------------------------------- fuso: sempre America/Sao_Paulo, nunca UTC
from datetime import timedelta, timezone  # noqa: E402

UTC = timezone.utc


@pytest.mark.parametrize("agora_utc, aberto, texto", [
    # sexta 18/12 03:18 em São Paulo = 06:18 UTC: quinta fechou à 00:00, abre às 19:00
    (datetime(2026, 12, 18, 6, 18, tzinfo=UTC), False, "Fechado agora · abre hoje às 19:00"),
    # antes de abrir: sexta 18:59 (21:59 UTC)
    (datetime(2026, 12, 18, 21, 59, tzinfo=UTC), False, "Fechado agora · abre hoje às 19:00"),
    # abriu: sexta 19:00 (22:00 UTC) — em UTC já seria "sábado 01:00 depois de fechar"
    (datetime(2026, 12, 18, 22, 0, tzinfo=UTC), True, "Aberto agora · fecha amanhã às 01:00"),
    # virada da meia-noite: sábado 00:30 (03:30 UTC) ainda é a noite de sexta
    (datetime(2026, 12, 19, 3, 30, tzinfo=UTC), True, "Aberto agora · fecha hoje às 01:00"),
    # depois de fechar: sábado 01:00 em ponto (04:00 UTC)
    (datetime(2026, 12, 19, 4, 0, tzinfo=UTC), False, "Fechado agora · abre hoje às 19:00"),
    # dia fechado: segunda 20:00 (23:00 UTC)
    (datetime(2026, 12, 14, 23, 0, tzinfo=UTC), False, "Fechado agora · abre amanhã às 19:00"),
])
def test_status_usa_horario_de_sao_paulo_mesmo_com_relogio_em_utc(agora_utc, aberto, texto):
    st = store_hours.status(HORAS, agora_utc)
    assert (st["is_open"], st["label"]) == (aberto, texto)


def test_fechamento_e_abertura_vem_com_fuso_de_sao_paulo():
    aberto = store_hours.status(HORAS, datetime(2026, 12, 18, 22, 0, tzinfo=UTC))
    fechado = store_hours.status(HORAS, datetime(2026, 12, 18, 6, 18, tzinfo=UTC))
    assert aberto["closes_at"] == "2026-12-19T01:00:00-03:00"
    assert fechado["next_open"] == "2026-12-18T19:00:00-03:00"


def test_relogio_do_servidor_em_utc_nao_muda_o_resultado(monkeypatch):
    # O Render roda em UTC: o "agora" padrão tem que ser convertido para São Paulo.
    agora_utc = datetime(2026, 12, 18, 6, 18, tzinfo=UTC)
    monkeypatch.setattr(reservations, "now_local", lambda: agora_utc)
    assert store_hours.status(HORAS)["is_open"] is False
    assert reservations.LOCAL_TZ.utcoffset(agora_utc) == timedelta(hours=-3)


# ---------------------------------------------------------------- só delivery (segunda)
SEGUNDA_ABERTA = {**HORARIO, "1": {"open": "19:00", "close": "01:00"}}
SO_DELIVERY = {"schedule": SEGUNDA_ABERTA, "closed_dates": [], "delivery_only_days": [1]}


@pytest.mark.parametrize("agora, esperado", [
    (datetime(2026, 12, 14, 0, 30, tzinfo=TZ), False),   # madrugada de segunda: ainda é a noite de domingo
    (datetime(2026, 12, 14, 15, 0, tzinfo=TZ), True),    # segunda antes de abrir: a próxima noite
    (datetime(2026, 12, 14, 20, 0, tzinfo=TZ), True),
    (datetime(2026, 12, 15, 0, 59, tzinfo=TZ), True),    # madrugada de terça: ainda é a noite de segunda
    (datetime(2026, 12, 15, 1, 0, tzinfo=TZ), False),
    (datetime(2026, 12, 14, 23, 0, tzinfo=timezone.utc), True),  # relógio do servidor em UTC
])
def test_noite_so_de_delivery(agora, esperado):
    assert store_hours.delivery_only(SO_DELIVERY, agora) is esperado
    assert store_hours.delivery_only({**SO_DELIVERY, "delivery_only_days": []}, agora) is False


def test_documento_antigo_sem_o_campo():
    horas = store_hours.from_docs({"schedule": SEGUNDA_ABERTA, "closed_dates": []}, None)
    assert horas["delivery_only_days"] == [] and store_hours.delivery_only(horas, QUARTA_20H) is False
    assert store_hours.from_docs(None, None)["delivery_only_days"] == []


def test_config_pedido_e_tela_antiga(db, clock):
    assert admin("PUT", "/api/settings/store-hours", SO_DELIVERY)[1]["delivery_only_days"] == [1]
    clock["now"] = datetime(2026, 12, 14, 20, 0, tzinfo=TZ)
    antes = call("GET", "/api/public/config")[1]
    assert antes["pickup_enabled"] is False and antes["store_status"]["is_open"] is True
    st, body = pedido()
    assert st == 409 and "só por delivery" in body["detail"] and db.orders.docs == []
    # tela antiga salva sem o campo: o dia continua só delivery
    st, body = admin("PUT", "/api/settings/store-hours", {"schedule": SEGUNDA_ABERTA, "closed_dates": []})
    assert st == 200 and body["delivery_only_days"] == [1]
    assert admin("GET", "/api/settings/store-hours")[1]["delivery_only_days"] == [1]
    clock["now"] = datetime(2026, 12, 15, 20, 0, tzinfo=TZ)
    depois = call("GET", "/api/public/config")[1]
    assert depois["pickup_enabled"] is True and set(depois) == set(antes)
    assert pedido()[0] == 200
    assert admin("PUT", "/api/settings/store-hours", {**SO_DELIVERY, "delivery_only_days": []})[1]["delivery_only_days"] == []


@pytest.mark.parametrize("dias", [[0], [8], ["1"], [True], "1", {"1": True}])
def test_dias_invalidos(db, dias):
    assert admin("PUT", "/api/settings/store-hours", {**SO_DELIVERY, "delivery_only_days": dias})[0] == 400


def test_reserva_do_site_nao_oferece_nem_aceita_a_noite_so_de_delivery():
    cfg = {**reservations.DEFAULT_SETTINGS, **SO_DELIVERY, "online_enabled": True}
    agora = datetime(2026, 12, 13, 12, 0, tzinfo=TZ)
    dias = [d["date"] for d in reservations.public_calendar(cfg, agora)]
    assert "2026-12-13" in dias and "2026-12-14" not in dias and "2026-12-15" in dias
    dados = {"customer_name": "Ana", "customer_phone": "16900000000", "people": 2, "area": reservations.AREAS[0],
             "date": "2026-12-14", "time": "20:00", "consent": True}
    with pytest.raises(reservations.ReservationError, match="só por delivery"):
        reservations.normalize_public(dados, cfg, agora)
    assert reservations.normalize_public({**dados, "date": "2026-12-15"}, cfg, agora)["date"] == "2026-12-15"


def test_bot_diz_so_delivery_no_horario():
    from bot.funcionamento import semana_em_texto
    assert semana_em_texto(SO_DELIVERY).startswith("segunda: só delivery, 19:00 às 01:00; terça")
