"""scripts/listar_gestao.py: lista admin e superadmin sem nunca ler senha nem PIN.

Teste OFFLINE (sem MongoDB). Rodar: cd backend && python -m pytest tests/test_listar_gestao.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import listar_gestao as m  # noqa: E402


def contas():
    return [
        {"id": "s", "name": "Sol Super", "role": "superadmin", "username": "sol.emaus"},
        {"id": "a", "name": "Ana Gerente", "role": "admin", "email": "ana@x.com"},
        {"id": "z", "name": "Zé Antigo", "role": "admin", "is_active": False},
        {"id": "w", "name": "Ána  gerente", "role": "waiter"},
        {"id": "c", "name": "Carla", "role": "cashier", "roles": ["cashier"]},
    ]


def test_lista_gestao_com_cargo_pin_e_nomes_repetidos(capsys):
    assert m.relatorio(contas(), {"a"}) == 0
    out = capsys.readouterr().out
    linhas = out.splitlines()
    assert any("Sol Super" in l and "sol.emaus" in l and "superadmin" in l for l in linhas)
    assert any("Ana Gerente" in l and "admin -> gerente" in l and l.rstrip().endswith("sim") for l in linhas)
    assert any("Zé Antigo" in l and "NÃO" in l for l in linhas)
    assert "Carla" not in out.split("Ativos:")[0]  # equipe não entra na tabela de gestão
    assert "Ativos: 1 superadmin(s), 1 admin(s)" in out
    assert "cashier 1, waiter 1" in out
    assert "já têm a lista de funções (roles): 1 de 5" in out
    assert "NOMES REPETIDOS" in out and "Ana Gerente:" in out  # acento e espaço não enganam


def test_sem_superadmin_ativo_sai_com_1(capsys):
    todos = [u for u in contas() if u["role"] != "superadmin"]
    assert m.relatorio(todos, set()) == 1
    assert "nenhum superadmin ativo" in capsys.readouterr().out


def test_projecao_nunca_pede_senha_nem_pin():
    assert all(v in (0, 1) for v in m.CAMPOS.values())
    for campo in ("password", "pin_hash", "hashed_password"):
        assert campo not in m.CAMPOS


def test_sem_variaveis_sai_com_2(monkeypatch, capsys):
    monkeypatch.delenv("MONGO_URL", raising=False)
    monkeypatch.delenv("DB_NAME", raising=False)
    assert m.main() == 2
    assert "MONGO_URL" in capsys.readouterr().err
