"""Dados pessoais vencidos (retencao.py): 90 dias para pedidos online e reservas.

Teste OFFLINE (banco falso em memória).
Rodar: cd backend && python -m pytest tests/test_retencao.py
"""
import asyncio
import copy
import logging
from datetime import datetime, timedelta, timezone

import pytest

import retencao
from _fake_mongo import FakeDB
from _offline_app import server

AGORA = datetime(2026, 12, 19, 15, 0, tzinfo=timezone.utc)
TELEFONE, ENDERECO, NOME = "16987654321", "Rua das Flores, 10", "Maria Silva"


def ha(dias, **extra):
    return (AGORA - timedelta(days=dias, **extra)).isoformat()


def pedido(id, criado, **extra):
    return {"id": id, "source": "online", "origin": "web", "created_at": criado, "customer_name": NOME,
            "customer_phone": TELEFONE, "address": ENDERECO, "delivery_zone": {"name": "Centro"},
            "items": [{"id": "i1", "unit_price": 30.0, "quantity": 1}], "total": 36.0, "is_closed": True, **extra}


def reserva(id, data, **extra):
    return {"id": id, "date": data, "time": "19:00", "people": 4, "area": "salao", "status": "completed",
            "customer_name": NOME, "customer_phone": TELEFONE, "note": "aniversário da Maria",
            "history": [{"action": "created", "at": "x", "by_name": "Caixa"},
                        {"action": "edited", "fields": ["customer_phone", "people"], "reason": f"ligou do {TELEFONE}",
                         "before": {"customer_name": NOME, "customer_phone": TELEFONE, "note": "x", "people": 2}},
                        {"action": "cancelled", "note": f"{NOME} desistiu"}], **extra}


@pytest.fixture
def db():
    return FakeDB()


def limpar(db):
    return asyncio.run(retencao.limpar(db, AGORA))


def test_pedido_online_perde_telefone_e_endereco_depois_de_90_dias(db):
    db.orders.docs += [pedido("velho", ha(91)), pedido("no-dia", ha(90)), pedido("novo", ha(89, hours=23))]
    antes = copy.deepcopy(db.orders.docs)
    assert limpar(db) == {"pedidos": 2, "reservas": 0}
    velho, no_dia, novo = db.orders.docs
    for limpo, original in ((velho, antes[0]), (no_dia, antes[1])):
        assert limpo.pop("personal_data_removed_at")
        # Só os dois campos saem: nome, itens, valores e bairro ficam iguais.
        assert limpo == {k: v for k, v in original.items() if k not in ("customer_phone", "address")}
    assert novo == antes[2]


def test_pedido_de_plataforma_tambem(db):
    db.orders.docs.append(pedido("99", ha(100), external_source="nostfood", customer_address={"rua": "x"},
                                 latitude=-22.0, longitude=-47.8))
    assert limpar(db)["pedidos"] == 1
    assert not set(retencao.CAMPOS_PEDIDO) & set(db.orders.docs[0])


def test_pedido_de_mesa_nao_e_tocado(db):
    mesa = {"id": "m", "table_number": 5, "created_at": ha(400), "total": 50.0}
    db.orders.docs.append(dict(mesa))
    assert limpar(db)["pedidos"] == 0
    assert db.orders.docs == [mesa]


def test_reserva_anonimizada_com_as_copias_do_historico(db):
    db.reservations.docs += [reserva("velha", "2026-09-20"), reserva("nova", "2026-09-21")]
    nova = copy.deepcopy(db.reservations.docs[1])
    assert limpar(db) == {"pedidos": 0, "reservas": 1}
    velha = db.reservations.docs[0]
    assert (velha["customer_name"], velha["customer_phone"], velha["note"]) == ("Anonimizado", "", "")
    assert not [x for x in (NOME, "Maria", TELEFONE) if x in repr(velha)]
    assert (velha["date"], velha["time"], velha["people"], velha["area"], velha["status"]) == (
        "2026-09-20", "19:00", 4, "salao", "completed")
    assert [e["action"] for e in velha["history"]] == ["created", "edited", "cancelled"]
    assert velha["history"][1]["before"] == {"people": 2}
    assert db.reservations.docs[1] == nova


def test_data_da_reserva_usa_o_dia_de_sao_paulo(db):
    # 01:00 UTC do dia 19 ainda é dia 18 em São Paulo: a de 20/09 só vence no dia 19 daqui.
    db.reservations.docs.append(reserva("r", "2026-09-20"))
    cedo = datetime(2026, 12, 19, 1, 0, tzinfo=timezone.utc)
    assert asyncio.run(retencao.limpar(db, cedo))["reservas"] == 0
    assert limpar(db)["reservas"] == 1


def test_rodar_de_novo_nao_muda_nada(db):
    db.orders.docs.append(pedido("a", ha(120)))
    db.reservations.docs.append(reserva("b", "2026-01-10"))
    limpar(db)
    depois = copy.deepcopy([db.orders.docs, db.reservations.docs])
    assert limpar(db) == {"pedidos": 0, "reservas": 0}
    assert [db.orders.docs, db.reservations.docs] == depois


def test_log_so_tem_a_contagem(db, caplog):
    agora = datetime.now(timezone.utc)
    db.orders.docs.append(pedido("a", (agora - timedelta(days=200)).isoformat()))
    db.reservations.docs.append(reserva("b", "2020-01-10"))
    with caplog.at_level(logging.INFO):
        asyncio.run(retencao.passada(db, logging.getLogger("teste")))
    assert "1 pedido(s), 1 reserva(s)" in caplog.text
    assert not [x for x in (NOME, "Maria", TELEFONE, ENDERECO) if x in caplog.text]


def test_falha_no_banco_nao_derruba_nem_vaza(caplog):
    class Quebrado:
        @property
        def orders(self):
            raise RuntimeError(f"mongodb://usuario:senha {TELEFONE}")
    asyncio.run(retencao.passada(Quebrado(), logging.getLogger("teste")))
    assert "RuntimeError" in caplog.text
    assert TELEFONE not in caplog.text and "senha" not in caplog.text


def test_roda_sozinha_e_repete(db, monkeypatch):
    esperas = []

    async def dormir(segundos):
        esperas.append(segundos)
        if len(esperas) == 3:
            raise asyncio.CancelledError
    monkeypatch.setattr(retencao.asyncio, "sleep", dormir)
    db.orders.docs.append(pedido("a", "2020-01-01T00:00:00+00:00"))
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(retencao.rodar_sempre(lambda: db, logging.getLogger("teste")))
    assert esperas == [retencao.ESPERA_INICIAL_SEGUNDOS] + [retencao.INTERVALO_SEGUNDOS] * 2
    assert "customer_phone" not in db.orders.docs[0]


def test_servidor_liga_a_rotina_ao_subir_e_para_ao_desligar(db, monkeypatch):
    class Admin:
        async def command(self, *a):
            return {"ok": 1.0}

    class Cliente:
        admin = Admin()

        def close(self):
            pass
    monkeypatch.setattr(server, "client", Cliente())
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(retencao, "ESPERA_INICIAL_SEGUNDOS", 0)
    db.orders.docs.append(pedido("a", "2020-01-01T00:00:00+00:00"))

    async def ciclo():
        await server.startup_validate_db()
        tarefa = server._background_tasks["retencao"]
        for _ in range(100):
            if "customer_phone" not in db.orders.docs[0]:
                break
            await asyncio.sleep(0.01)
        await server.shutdown_db_client()
        with pytest.raises(asyncio.CancelledError):
            await tarefa
    asyncio.run(ciclo())
    assert "customer_phone" not in db.orders.docs[0]
