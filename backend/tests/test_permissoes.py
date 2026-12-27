"""permissoes.py: códigos, modelos aprovados, ajustes por pessoa e quem pode liberar.

Teste OFFLINE. Rodar: cd backend && python -m pytest tests/test_permissoes.py
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import permissoes as P  # noqa: E402

# Cópia literal da tabela "modelo × códigos" aprovada em 22/12/2026 (plano, seção 4).
# Mudar um modelo exige mudar aqui também, de propósito.
# cartas e cartas_gerir (27/12/2026): tela que entrou pela main; mesmo acesso que cada perfil já tinha lá.
APROVADA = {
    "mesas":            "w c . . . g s",
    "reservas":         "w c . . . g s",
    "cartas":           "w c . b . g s",
    "caixa":            ". c . . . g s",
    "pedidos_online":   ". c . . . g s",
    "entrega_ligar":    ". c . . . g s",
    "notas":            ". c . . . g s",
    "atendimento":      ". c . . . g s",
    "cozinha":          ". . k . . g s",
    "bar":              ". . . b . g s",
    "churrasqueira":    ". . k . r g s",
    "tarefas":          "w c k b . g s",
    "tarefas_gerir":    ". . . . . g s",
    "fichas":           "w c k b . g s",
    "fichas_editar":    ". . . . . g s",
    "producao":         ". . . . . g s",
    "dashboard":        ". . . . . g s",
    "cardapio":         ". . . . . g s",
    "estoque":          ". . . . . g s",
    "cmv":              ". . . . . g s",
    "relatorios":       ". . . . . g s",
    "consumo_cadastro": ". . . . . g s",
    "cartas_gerir":     ". . . . . g s",
    "usuarios":         ". . . . . g s",
    "configuracoes":    ". . . . . . s",
    "financeiro":       ". . . . . . s",
    "exportar":         ". . . . . . s",
    "bot":              ". . . . . . s",
    "mesas_cadastro":   ". . . . . . s",
    "aparelhos":        ". . . . . . s",
}
COLUNAS = ["waiter", "cashier", "kitchen", "bar", "grill", "admin", "superadmin"]


def test_sao_30_codigos_23_abas_e_7_acoes():
    assert len(P.CODIGOS) == 30
    tipos = [t for _, _, t in P.CODIGOS.values()]
    assert tipos.count("aba") == 23 and tipos.count("acao") == 7
    assert set(APROVADA) == set(P.CODIGOS)
    assert all(a in P.AREAS for a, _, _ in P.CODIGOS.values())


@pytest.mark.parametrize("modelo", COLUNAS)
def test_modelo_igual_a_tabela_aprovada(modelo):
    i = COLUNAS.index(modelo)
    esperado = {c for c, linha in APROVADA.items() if linha.split()[i] != "."}
    assert set(P.MODELOS[modelo]) == esperado
    assert P.codigos({"role": modelo}) == esperado


def test_modelos_da_equipe_so_tem_codigos_da_equipe():
    for m in P.MODELOS_DA_EQUIPE:
        assert P.MODELOS[m] <= P.CODIGOS_DA_EQUIPE, m


def test_ajuste_por_pessoa_libera_e_retira():
    joao = {"role": "waiter", "liberados": ["caixa"], "retirados": ["reservas"]}
    assert P.codigos(joao) == {"mesas", "cartas", "caixa", "tarefas", "fichas"}
    assert P.tem(joao, "caixa") and not P.tem(joao, "reservas")
    assert P.ve_dados_cliente(joao)
    assert not P.ve_dados_cliente({"role": "waiter"})


def test_codigo_desconhecido_e_lixo_sao_ignorados():
    u = {"role": "waiter", "liberados": ["voar", 3, None, "bar"], "retirados": "mesas"}
    assert P.codigos(u) == {"mesas", "reservas", "cartas", "tarefas", "fichas", "bar"}


def test_sem_ajustes_e_o_modelo_de_hoje():
    assert P.codigos({"role": "cashier"}) == P.MODELOS["cashier"]
    assert P.codigos({"role": "inventado"}) == frozenset()
    assert P.codigos(None) == frozenset()


def test_superadmin_tem_tudo_mesmo_com_retirados():
    assert P.codigos({"role": "superadmin", "retirados": ["financeiro"]}) == P.TODOS


def test_aparelho_fixo_so_tem_as_telas_do_setor():
    # A Cozinha é um computador com duas telas: /kds/kitchen e /kds/grill.
    assert P.codigos({"role": "kitchen", "is_device": True}) == {"cozinha", "churrasqueira"}
    assert P.codigos({"role": "bar", "is_device": True}) == {"bar"}
    assert P.codigos({"role": "grill", "is_device": True, "liberados": ["caixa"]}) == {"churrasqueira"}


def test_setores_de_tarefa_somam():
    u = {"role": "waiter", "liberados": ["cozinha", "caixa"]}
    assert P.setores_de_tarefa(u) == {"service", "kitchen", "cashier"}


def test_normalizar_descarta_o_que_nao_muda_nada():
    assert P.normalizar_ajustes("waiter", ["mesas", "caixa", "caixa"], ["bar", "reservas"]) == (["caixa"], ["reservas"])
    assert P.normalizar_ajustes("waiter", ["caixa"], ["caixa"]) == (["caixa"], [])


def test_foto_para_o_historico():
    f = P.foto({"role": "bar", "liberados": ["mesas"]})
    assert f == {"role": "bar", "liberados": ["mesas"], "retirados": [], "codigos": sorted(P.MODELOS["bar"] | {"mesas"})}


SUPER = {"role": "superadmin"}
GERENTE = {"role": "admin"}
GARCOM = {"role": "waiter"}


def test_superadmin_muda_tudo():
    assert P.recusa_de_mudanca(SUPER, GERENTE, {"role": "admin", "liberados": ["financeiro"]}) is None
    assert P.recusa_de_mudanca(SUPER, None, {"role": "superadmin"}) is None


def test_gerente_libera_codigos_da_equipe():
    assert P.recusa_de_mudanca(GERENTE, GARCOM, {"role": "waiter", "liberados": ["caixa", "cozinha"]}) is None
    assert P.recusa_de_mudanca(GERENTE, GARCOM, {"role": "cashier"}) is None  # troca de modelo da equipe
    assert P.recusa_de_mudanca(GERENTE, None, {"role": "bar", "retirados": ["tarefas"]}) is None


@pytest.mark.parametrize("codigo", sorted(set(P.CODIGOS) - P.CODIGOS_DA_EQUIPE))
def test_gerente_nunca_libera_gestao_nem_sistema(codigo):
    motivo = P.recusa_de_mudanca(GERENTE, GARCOM, {"role": "waiter", "liberados": [codigo]})
    assert motivo and codigo in motivo


def test_gerente_nao_desfaz_liberacao_do_superadmin():
    joao = {"role": "waiter", "liberados": ["relatorios"]}
    assert P.recusa_de_mudanca(GERENTE, joao, {"role": "waiter", "liberados": []})
    # mas mexe no resto sem tocar no que o superadmin liberou
    assert P.recusa_de_mudanca(GERENTE, joao, {"role": "waiter", "liberados": ["relatorios", "caixa"]}) is None


def test_gerente_nao_cria_nem_promove_gestao():
    assert P.recusa_de_mudanca(GERENTE, None, {"role": "admin"})
    assert P.recusa_de_mudanca(GERENTE, GARCOM, {"role": "superadmin"})
    assert P.recusa_de_mudanca(GERENTE, {"role": "admin"}, {"role": "waiter"})
    assert P.recusa_de_mudanca(GERENTE, SUPER, {"role": "superadmin"})


def test_equipe_sem_usuarios_nao_muda_ninguem():
    assert P.recusa_de_mudanca(GARCOM, {"role": "bar"}, {"role": "bar", "liberados": ["mesas"]})
    com_usuarios = {"role": "cashier", "liberados": ["usuarios"]}
    assert P.recusa_de_mudanca(com_usuarios, {"role": "bar"}, {"role": "bar", "liberados": ["mesas"]}) is None
    assert P.recusa_de_mudanca(com_usuarios, None, {"role": "admin"})


def test_catalogo_completo():
    c = P.catalogo()
    assert len(c["codigos"]) == 30 and len(c["modelos"]) == 7 and len(c["areas"]) == 5
