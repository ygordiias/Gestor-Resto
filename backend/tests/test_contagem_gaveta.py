"""Contagem da gaveta (gaveta.py): esperado x contado, diferença com justificativa e histórico."""
from datetime import datetime, timedelta, timezone

import pytest

import gaveta
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

CAIXA = {"id": "u-cx", "name": "Caixa Ana", "email": "cx@x", "role": "cashier", "is_active": True}
ABERTO = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs.append(dict(CAIXA))
    fake.cash_registers.docs.append({"id": "r1", "is_open": True, "opened_at": ABERTO, "initial_amount": 150.0,
                                     "deposits": 20.0, "withdrawals": 0, "opened_by": "Caixa Ana"})

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.sio, "emit", noop)
    return fake


def caixa(method, path, body=None):
    return call(method, path, token=token_for(CAIXA["id"]), body=body)


def fechar(**extra):
    st, prev = caixa("GET", "/api/cash-register/preview")
    assert st == 200, prev
    assert prev["expected_cash"] == 170.0
    return caixa("POST", "/api/cash-register/close",
                 {"preview_token": prev["preview_token"], "printed_confirmed": True, **extra})


def test_sem_valor_contado_nao_fecha(db):
    st, body = fechar()
    assert st == 400 and "dinheiro contado" in body["detail"]
    assert db.cash_registers.docs[0]["is_open"] is True


def test_bateu_fecha_sem_justificativa(db):
    st, body = fechar(counted_cash="170,00")
    assert st == 200, body
    rep = body["report"]
    assert (rep["expected_cash"], rep["counted_cash"], rep["cash_difference"]) == (170.0, 170.0, 0.0)
    reg = db.cash_registers.docs[0]
    assert reg["is_open"] is False and reg["counted_cash"] == 170.0


def test_diferenca_exige_justificativa(db):
    st, body = fechar(counted_cash=165)
    assert st == 400 and "falta de R$ 5,00" in body["detail"]
    st, body = fechar(counted_cash=172.5, difference_justification="ok")
    assert st == 400 and "sobra de R$ 2,50" in body["detail"]
    assert db.cash_registers.docs[0]["is_open"] is True
    st, body = fechar(counted_cash=165, difference_justification="  troco dado a mais na mesa 4 ")
    assert st == 200, body
    rep = body["report"]
    assert (rep["cash_difference"], rep["difference_justification"]) == (-5.0, "troco dado a mais na mesa 4")


def test_historico_do_caixa_mostra_contagem(db):
    fechar(counted_cash=165, difference_justification="troco dado a mais")
    st, hist = caixa("GET", "/api/cash-register/history")
    assert st == 200 and len(hist) == 1
    h = hist[0]
    assert (h["expected_cash"], h["counted_cash"], h["cash_difference"], h["difference_justification"], h["closed_by"]) == \
        (170.0, 165.0, -5.0, "troco dado a mais", "Caixa Ana")


@pytest.mark.parametrize("valor", [None, "", "abc", -1, True, "1e12"])
def test_valor_contado_invalido(valor):
    with pytest.raises(gaveta.GavetaError):
        gaveta.contado_em_centavos(valor)


def test_formatos_aceitos():
    assert gaveta.contado_em_centavos("R$ 1.234,56") == 123456
    assert gaveta.contado_em_centavos(10.1) == 1010
    assert gaveta.contado_em_centavos("0") == 0
