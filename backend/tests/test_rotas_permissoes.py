"""PR 3: o código da aba é conferido em TODA rota do servidor.

1. Toda rota registrada tem código em rotas_permissoes.ROTAS (e não sobra código de
   rota que não existe). Rota nova sem código faz este teste falhar.
2. Toda rota de /api passa por conferir_permissao.
3. Cada modelo reproduz o acesso de antes do PR 3 (foto em fixtures/acesso_antes_pr3.json,
   tirada do require_role de cada rota na main bf23eba;
   as rotas de Cartas, Fidelidade, foto e /devices/sair, na main 9ac317e), com só as diferenças aprovadas.
4. Para cada rota e cada pessoa de teste (modelos e ajustes): quem não tem o código
   recebe 403 de verdade pelo HTTP; quem tem passa na checagem.

Teste OFFLINE. Rodar: cd backend && python -m pytest tests/test_rotas_permissoes.py
"""
import asyncio
import json
import os
import re

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from starlette.requests import Request

from _offline_app import call, server, token_for
import permissoes as P
import rotas_permissoes as RP

FOTO = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "acesso_antes_pr3.json")))
APP = server.app.other_asgi_app
ROTAS_APP = {f"{m} {r.path}": r for r in APP.routes if isinstance(r, APIRoute) for m in r.methods - {"HEAD"}}

PESSOAS = {
    "waiter": {"role": "waiter"},
    "cashier": {"role": "cashier"},
    "kitchen": {"role": "kitchen"},
    "bar": {"role": "bar"},
    "grill": {"role": "grill"},
    "admin": {"role": "admin"},
    "superadmin": {"role": "superadmin"},
    "joao_garcom_com_caixa": {"role": "waiter", "liberados": ["caixa"]},
    "cozinha_sem_churrasqueira": {"role": "kitchen", "retirados": ["churrasqueira"]},
    "gerente_com_financeiro": {"role": "admin", "liberados": ["financeiro"]},
    "caixa_sem_reservas": {"role": "cashier", "retirados": ["reservas"]},
}
USERS = {n: {"id": f"u-{n}", "name": n, "email": f"{n}@x.invalid", "is_active": True, **d} for n, d in PESSOAS.items()}

# Diferenças aprovadas entre "antes" e "depois", por modelo. Qualquer outra faz o teste falhar.
# P1: o gerente perde as rotas que só têm códigos de Sistema e que o admin abria antes.
P1 = {k for k, v in RP.ROTAS.items() if isinstance(v, tuple) and not set(v) & P.MODELOS["admin"]
      and isinstance(FOTO.get(k), list) and "admin" in FOTO[k]}
P2 = {"GET /api/delivery-settings"}
# O modelo Caixa traz `mesas`, que marca item entregue na tela de Mesas (pergunta ao dono no PR).
CAIXA_MESAS = {"PUT /api/orders/{order_id}/item/{item_id}/status"}
# Rotas que antes abriam para qualquer pessoa logada e que nenhuma tela do setor usa.
SO_MESAS_E_CAIXA = {"GET /api/tabs", "GET /api/tabs/config", "GET /api/tables/{table_id}/tabs",
                    "POST /api/tables/{table_id}/tabs", "POST /api/orders", "GET /api/products/{product_id}/cmv"}
LEITURAS_DE_GESTAO = {"GET /api/recipes", "GET /api/recipes/by-product/{product_id}", "GET /api/recipes/{recipe_id}",
                      "GET /api/production-recipes", "GET /api/production-recipes/by-stock/{stock_id}",
                      "GET /api/production-recipes/{recipe_id}", "GET /api/technical-sheets",
                      "GET /api/technical-sheets/by-product/{product_id}", "GET /api/technical-sheets/{sheet_id}",
                      "GET /api/operations/tasks", "PATCH /api/operations/tasks/{task_id}/complete"}
ESPERADO = {
    "waiter": {"perde": set(), "ganha": set()},
    "cashier": {"perde": set(), "ganha": P2 | CAIXA_MESAS},
    "kitchen": {"perde": SO_MESAS_E_CAIXA, "ganha": set()},
    "bar": {"perde": SO_MESAS_E_CAIXA, "ganha": set()},
    # A churrasqueira só tinha a tela /grill: perde as leituras de fichas e tarefas que nunca usou.
    "grill": {"perde": SO_MESAS_E_CAIXA | LEITURAS_DE_GESTAO, "ganha": set()},
    "admin": {"perde": P1, "ganha": set()},
}


def _abria_antes(role, chave):
    antes = FOTO[chave]
    if antes in ("public", "auth") or role == "superadmin":
        return True
    return role in antes


def _abre_depois(user, chave):
    regra = RP.ROTAS[chave]
    if regra in (RP.PUBLICO, RP.LOGADO) or user["role"] == "superadmin":
        return True
    if regra == RP.GESTAO:
        return P.cargo(user) != "equipe"
    return P.tem(user, *regra)


# ------------------------------------------------------------ 1. classificação
def test_toda_rota_tem_codigo_e_nao_sobra_codigo():
    sem_codigo = sorted(set(ROTAS_APP) - set(RP.ROTAS))
    sobrando = sorted(set(RP.ROTAS) - set(ROTAS_APP))
    assert not sem_codigo, f"Rotas sem código de permissão em rotas_permissoes.py: {sem_codigo}"
    assert not sobrando, f"Códigos de rotas que não existem mais: {sobrando}"


def test_so_codigos_conhecidos():
    for chave, regra in RP.ROTAS.items():
        if regra in (RP.PUBLICO, RP.LOGADO, RP.GESTAO):
            continue
        assert isinstance(regra, tuple) and regra, chave
        assert set(regra) <= set(P.CODIGOS), (chave, regra)


def test_publicas_sao_so_as_de_antes():
    publicas = {k for k, v in RP.ROTAS.items() if v == RP.PUBLICO}
    assert publicas == {k for k, v in FOTO.items() if v == "public"} | (publicas - set(FOTO))
    for k in publicas - set(FOTO):  # rota pública nova precisa ser pensada, não esquecida
        assert re.match(r"^(GET|POST) /api/public/", k), k


# ------------------------------------------------------------ 2. ligada em toda rota
def _tem_conferir(dep):
    return dep.call is server.conferir_permissao or any(_tem_conferir(d) for d in dep.dependencies)


def test_toda_rota_da_api_passa_pela_checagem():
    faltando = [k for k, r in ROTAS_APP.items() if r.path.startswith("/api") and not _tem_conferir(r.dependant)]
    assert not faltando


# ------------------------------------------------------------ 3. igual a antes, salvo o aprovado
@pytest.mark.parametrize("modelo", sorted(ESPERADO))
def test_modelo_reproduz_o_acesso_de_antes(modelo):
    user = {"role": modelo}
    perde, ganha = set(), set()
    for chave in FOTO:
        antes, depois = _abria_antes(modelo, chave), _abre_depois(user, chave)
        if antes and not depois:
            perde.add(chave)
        elif depois and not antes:
            ganha.add(chave)
    assert perde == ESPERADO[modelo]["perde"]
    assert ganha == ESPERADO[modelo]["ganha"]


def test_p1_gerente_perde_so_configuracoes_financeiro_exportar_bot_e_mesas_cadastro():
    assert {c for k in P1 for c in RP.ROTAS[k]} == {"configuracoes", "financeiro", "exportar", "bot", "mesas_cadastro"}


# ------------------------------------------------------------ 4. pelo HTTP e pela checagem
class _Users:
    async def find_one(self, query, projection=None):
        u = next((u for u in USERS.values() if u["id"] == query.get("id")), None)
        return dict(u) if u else None


class _Vazio:
    async def find_one(self, *a, **k):
        return None


class _FakeDB:
    users = _Users()

    def __getattr__(self, name):
        return _Vazio()


@pytest.fixture
def fake_db(monkeypatch):
    monkeypatch.setattr(server, "db", _FakeDB())


def _caminho(path):
    return re.sub(r"\{[^}]+\}", "x1", path)


def _conferir(chave, user_id):
    metodo, path = chave.split(" ", 1)
    route = ROTAS_APP[chave]
    scope = {"type": "http", "method": metodo, "path": _caminho(path), "headers": [
        (b"authorization", f"Bearer {token_for(user_id)}".encode())], "route": route, "query_string": b""}
    try:
        asyncio.run(server.conferir_permissao(Request(scope)))
        return True
    except HTTPException as exc:
        assert exc.status_code == 403 and exc.detail == "Insufficient permissions", (chave, exc.detail)
        return False


@pytest.mark.parametrize("pessoa", sorted(PESSOAS))
def test_cada_pessoa_em_cada_rota(fake_db, pessoa):
    user = USERS[pessoa]
    for chave in sorted(RP.ROTAS):
        if chave not in ROTAS_APP or not ROTAS_APP[chave].path.startswith("/api"):
            continue
        esperado = _abre_depois(user, chave)
        assert _conferir(chave, user["id"]) == esperado, (pessoa, chave)
        if not esperado:  # a recusa chega de verdade pelo HTTP (o handler nem roda)
            metodo, path = chave.split(" ", 1)
            status, body = call(metodo, _caminho(path), token_for(user["id"]), body={})
            assert status == 403 and body == {"detail": "Insufficient permissions"}, (pessoa, chave, status)


def test_ajustes_por_pessoa_valem_no_servidor(fake_db):
    assert _conferir("POST /api/cash-register/open", "u-joao_garcom_com_caixa")
    assert not _conferir("POST /api/cash-register/open", "u-waiter")
    assert _conferir("POST /api/orders/{order_id}/observacao/{obs_id}/ciente", "u-cozinha_sem_churrasqueira")
    assert not _conferir("POST /api/orders/{order_id}/observacao", "u-cozinha_sem_churrasqueira")
    assert _conferir("GET /api/finance/expenses", "u-gerente_com_financeiro")
    assert not _conferir("GET /api/finance/expenses", "u-admin")
    assert not _conferir("GET /api/reservations", "u-caixa_sem_reservas")


def test_sem_token_e_recusado(fake_db):
    assert call("GET", "/api/orders/open")[0] in (401, 403)


def test_rota_sem_codigo_e_recusada(fake_db, monkeypatch):
    monkeypatch.delitem(RP.ROTAS, "GET /api/orders/open")
    status, body = call("GET", "/api/orders/open", token_for("u-superadmin"))
    assert status == 403 and body["detail"] == "Rota sem código de permissão"


def test_tirar_10_continua_do_caixa_sem_pin(fake_db):
    # Decisão 4: o caixa tira os 10% sem PIN (o motivo é conferido no handler, test_tirar_10.py).
    assert RP.ROTAS["POST /api/orders/{order_id}/service-fee/remove"] == ("caixa",)
    assert _conferir("POST /api/orders/{order_id}/service-fee/remove", "u-cashier")
