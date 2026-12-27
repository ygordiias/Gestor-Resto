"""Alerta repetido da NostFood, cliente HTTP compartilhado e registro de memória. Teste OFFLINE."""
import asyncio
import logging
import re
import tracemalloc

import httpx
import pytest

import memoria
import nostfood_integration as nf
from _offline_app import server
from test_nostfood_integration import env  # noqa: F401 (fixture)


# ---------- (a) alerta de cancelado depois de fechado ----------

def test_cancelado_depois_de_fechado_avisa_so_uma_vez(env, monkeypatch, caplog):  # noqa: F811
    env.db.orders.docs.append({"id": "o1", "source": "online", "external_source": "nostfood", "external_order_id": "1",
                               "external_order_number": "PED-498", "status": "delivered", "is_closed": True, "items": []})
    gravacoes, original = [], env.db.orders.update_one

    async def contar(*a, **k):
        gravacoes.append(a)
        return await original(*a, **k)

    monkeypatch.setattr(env.db.orders, "update_one", contar)

    def cancelar():
        return asyncio.run(nf.cancel_external(1, "PED-498", "cliente desistiu", "polling"))

    def alertas():
        return [e for e, _ in env.emitted if e == "nostfood_alert"]

    caplog.set_level(logging.WARNING)
    assert cancelar() == "cancelled_after_close"
    assert env.db.orders.docs[0]["nostfood_cancelled_after_close"] is True
    assert env.db.orders.docs[0]["nostfood_cancel_reason"] == "cliente desistiu"
    primeira = (len(gravacoes), len(alertas()), len(caplog.records))
    assert primeira == (1, 1, 1)
    for _ in range(5):
        assert cancelar() == "cancelled_after_close"
    assert (len(gravacoes), len(alertas()), len(caplog.records)) == primeira


# ---------- (b) cliente compartilhado ----------

@pytest.fixture
def rede(monkeypatch):
    """httpx.AsyncClient de verdade, com transporte falso. Conta quantos clientes nascem."""
    criados, pedidos = [], []

    def responder(request):
        pedidos.append(request)
        return httpx.Response(200, json={"success": True}, headers={"set-cookie": "PHPSESSID=abc; Path=/"})

    class Cliente(httpx.AsyncClient):
        def __init__(self, **kw):
            criados.append(self)
            self.opcoes = dict(kw)
            super().__init__(transport=httpx.MockTransport(responder), **kw)

    monkeypatch.setattr(httpx, "AsyncClient", Cliente)
    monkeypatch.setitem(nf._state, "http_client", None)
    monkeypatch.setenv("NOSTFOOD_API_KEY", "chave-teste")
    monkeypatch.setenv("NOSTFOOD_BASE_URL", "https://nostfood.example/api/public")
    return criados, pedidos


def test_cliente_compartilhado_reaproveitado_e_fechado(rede):
    criados, pedidos = rede

    async def rodar():
        for _ in range(3):
            assert await nf.nostfood_request("GET", "pedidos.php", params={"limit": 1}) == {"success": True}
        assert len(criados) == 1 and not criados[0].is_closed
        await nf._close_http_client()
        assert criados[0].is_closed and nf._state["http_client"] is None
        await nf._close_http_client()  # fechar de novo não falha

    asyncio.run(rodar())
    # Mesmo tempo limite, sem seguir redirecionamento, mesma chave; nenhum cookie guardado entre chamadas.
    assert criados[0].opcoes == {"timeout": nf.HTTP_TIMEOUT_SECONDS, "follow_redirects": False}
    assert [p.headers["x-api-key"] for p in pedidos] == ["chave-teste"] * 3
    assert all("cookie" not in p.headers for p in pedidos)


def test_startup_cria_e_shutdown_fecha(rede, monkeypatch):
    ciclo = {}

    class App:
        def add_event_handler(self, evento, fn):
            ciclo[evento] = fn

    class Rotas:
        def include_router(self, *a, **k):
            pass

    async def nada(*a, **k):
        return None

    monkeypatch.setenv("NOSTFOOD_ENABLED", "true")
    monkeypatch.setattr(nf, "S", nf.S)
    for nome in ("ensure_indexes", "get_enabled_at", "_poll_loop"):
        monkeypatch.setattr(nf, nome, nada)
    monkeypatch.setitem(nf._state, "poll_task", None)
    nf.register(Rotas(), App(), server)

    async def rodar():
        await ciclo["startup"]()
        assert nf._state["http_client"] is rede[0][0]
        await ciclo["shutdown"]()

    asyncio.run(rodar())
    assert len(rede[0]) == 1 and rede[0][0].is_closed


# ---------- (c) registro de memória ----------

LINHA = re.compile(r"^\[MEMORIA\] rss_mb=\d+\.\d threads=\d+ cpus=\d+ tarefas=\d+ sockets=0$")


def test_registro_de_memoria_gera_uma_linha(monkeypatch, caplog):
    monkeypatch.delenv("MEMORIA_DETALHADA", raising=False)
    caplog.set_level(logging.INFO)
    asyncio.run(memoria.registrar(server.sio, logging.getLogger("teste")))
    assert len(caplog.messages) == 1 and LINHA.match(caplog.messages[0]), caplog.messages
    assert float(re.search(r"rss_mb=([\d.]+)", caplog.messages[0]).group(1)) > 10
    assert not tracemalloc.is_tracing()


def test_detalhada_inclui_as_dez_maiores(monkeypatch, caplog):
    monkeypatch.setenv("MEMORIA_DETALHADA", "1")
    caplog.set_level(logging.INFO)

    async def rodar():
        tarefa = asyncio.create_task(memoria.rodar_sempre(server.sio, logging.getLogger("teste")))
        for _ in range(500):
            await asyncio.sleep(0.01)
            if len(caplog.messages) >= 11:
                break
        tarefa.cancel()

    try:
        asyncio.run(rodar())
        assert LINHA.match(caplog.messages[0])
        assert [m.split(":")[0] for m in caplog.messages[1:]] == [f"[MEMORIA] top {i}" for i in range(1, 11)]
    finally:
        tracemalloc.stop()


def test_falha_no_registro_nao_derruba(caplog):
    asyncio.run(memoria.registrar(None, logging.getLogger("teste")))
    assert "registro falhou (AttributeError)" in caplog.text
