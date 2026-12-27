"""PR 3: as checagens dentro das rotas e do tempo real seguem os códigos da pessoa,
inclusive os liberados e retirados à mão.

Teste OFFLINE. Rodar: cd backend && python -m pytest tests/test_permissoes_nas_telas.py
"""
import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

PESSOAS = {
    "garcom": {"role": "waiter"},
    "joao": {"role": "waiter", "liberados": ["caixa"]},            # garçom + caixa
    "caixa": {"role": "cashier"},
    "caixa_sem_dados": {"role": "cashier", "retirados": ["caixa", "pedidos_online"]},
    "cozinha_salao": {"role": "kitchen", "liberados": ["mesas"]},
    "gerente": {"role": "admin"},
}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [{"id": n, "name": n, "email": f"{n}@x", "is_active": True, **d} for n, d in PESSOAS.items()]
    fake.orders.docs.append({"id": "o1", "table_id": "m1", "is_closed": False, "status": "pending", "items": [],
                             "customer_name": "Joana Prado", "customer_phone": "16988887777",
                             "address": "Rua das Flores, 1", "created_at": "2026-12-22T12:00:00+00:00"})
    monkeypatch.setattr(server, "db", fake)
    return fake


@pytest.mark.parametrize("pessoa,ve", [("garcom", False), ("joao", True), ("caixa", True),
                                       ("caixa_sem_dados", False), ("gerente", True)])
def test_telefone_e_endereco_seguem_o_codigo(db, pessoa, ve):
    status, pedidos = call("GET", "/api/orders/open", token_for(pessoa))
    assert status == 200
    assert ("customer_phone" in pedidos[0]) is ve
    assert pedidos[0]["customer_name"] == ("Joana Prado" if ve else "Joana")


def test_reserva_forcada_e_aprovacao_seguem_caixa():
    assert server.permissoes.tem({"role": "waiter", "liberados": ["caixa"]}, "caixa")
    assert not server.permissoes.tem({"role": "cashier", "retirados": ["caixa"]}, "caixa")


def test_cadastro_de_mesa_so_com_mesas_cadastro(db):
    db.tables.docs.append({"id": "m1", "number": 1, "status": "available", "capacity": 4})
    assert call("PUT", "/api/tables/m1", token_for("gerente"), body={"capacity": 8})[0] == 403
    db.users.docs.append({"id": "g2", "name": "g2", "email": "g2@x", "role": "admin", "is_active": True,
                          "liberados": ["mesas_cadastro"]})
    assert call("PUT", "/api/tables/m1", token_for("g2"), body={"capacity": 8})[0] == 200


# Tarefas por setor (operational_modules.py usam o banco real, não o falso): conferidas
# no ponta a ponta com o MongoDB local; a soma dos setores está em test_permissoes.py.


def test_salas_do_tempo_real_seguem_os_codigos():
    joao = {"id": "joao", "role": "waiter", "liberados": ["caixa"]}
    salas = server.socket_rooms_for(joao)
    assert server.SOCKET_PEDIDOS_COMPLETA in salas and server.SOCKET_PEDIDOS_RESTRITA not in salas
    assert "cod:caixa" in salas and "cod:mesas" in salas and server.SOCKET_GESTAO_ROOM not in salas
    cozinha = server.socket_rooms_for({"id": "k", "role": "kitchen"})
    assert server.SOCKET_PEDIDOS_RESTRITA in cozinha and server.SOCKET_PEDIDOS_COMPLETA not in cozinha
    assert server.SOCKET_GESTAO_ROOM in server.socket_rooms_for({"id": "b", "role": "bar", "liberados": ["estoque"]})
    assert server.socket_rooms_for({"id": "t", "role": "kitchen", "is_device": True}) == [
        "staff", "user:t", server.SOCKET_PEDIDOS_RESTRITA, "cod:churrasqueira", "cod:cozinha"]
