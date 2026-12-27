"""scripts/migrar_permissoes.py e verificar_superadmin.py.

Teste OFFLINE (sem MongoDB). Rodar: cd backend && python -m pytest tests/test_migrar_permissoes.py
"""
import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import migrar_permissoes as m  # noqa: E402
import verificar_superadmin as v  # noqa: E402

from _fake_mongo import match  # noqa: E402


class SyncUsers:
    def __init__(self, docs):
        self.docs = docs

    def update_one(self, query, update):
        class R:
            modified_count = 0
        for d in self.docs:
            if match(d, query):
                d.update(update["$set"])
                R.modified_count = 1
                break
        return R


def contas():
    return [
        {"id": "1", "name": "Sol", "role": "superadmin", "password": "hash"},
        {"id": "2", "name": "Ana", "role": "admin", "pin_hash": "x"},
        {"id": "3", "name": "João", "role": "waiter", "liberados": ["caixa"], "retirados": []},
        {"id": "4", "name": "Velha", "role": "waiter", "is_active": False},
        {"id": "5", "name": "Cris", "role": "kitchen"},
    ]


def test_simula_por_padrao_e_mostra_os_codigos(capsys):
    plano = m.planejar(contas())
    m.mostrar(plano, aplicar=False)
    out = capsys.readouterr().out
    assert "A gravar: 4 conta(s) de 5. Nada foi gravado" in out
    assert "João" in out and "+caixa" in out and "[nada a fazer]" in out
    assert plano["avisos"] == []


def test_aplicar_grava_so_listas_vazias_e_nao_muda_codigos():
    docs = contas()
    antes = {d["id"]: m.permissoes.codigos(d) for d in docs}
    originais = copy.deepcopy(docs)
    assert m.aplicar_plano(SyncUsers(docs), m.planejar(docs)) == 8
    for d, o in zip(docs, originais):
        assert m.permissoes.codigos(d) == antes[d["id"]]
        assert {k: v for k, v in d.items() if k not in ("liberados", "retirados")} == \
               {k: v for k, v in o.items() if k not in ("liberados", "retirados")}  # nada além disso
        assert "liberados" in d and "retirados" in d
    assert docs[2]["liberados"] == ["caixa"]  # já tinha: intocado
    # rodar de novo não grava nada
    assert m.aplicar_plano(SyncUsers(docs), m.planejar(docs)) == 0


def test_avisos(capsys):
    docs = [u for u in contas() if u["role"] != "superadmin"]
    docs.append({"id": "9", "name": "Estranho", "role": "gerente-geral"})
    docs.append({"id": "8", "name": "Lixo", "role": "bar", "liberados": ["voar"]})
    avisos = m.planejar(docs)["avisos"]
    assert any("nenhum superadmin ativo" in a for a in avisos)
    assert any("Estranho" in a and "desconhecido" in a for a in avisos)
    assert any("Lixo" in a and "voar" in a for a in avisos)


def test_projecao_sem_senha_nem_pin():
    for campo in ("password", "pin_hash"):
        assert campo not in m.CAMPOS and campo not in v.CAMPOS


def test_verificar_superadmin(capsys):
    assert v.resultado([{"name": "Sol", "username": "sol.emaus"}]) == 0
    assert "sol.emaus" in capsys.readouterr().out
    assert v.resultado([]) == 1


def test_sem_variaveis_sai_com_2(monkeypatch):
    monkeypatch.delenv("MONGO_URL", raising=False)
    monkeypatch.delenv("DB_NAME", raising=False)
    assert m.main([]) == 2 and v.main() == 2
