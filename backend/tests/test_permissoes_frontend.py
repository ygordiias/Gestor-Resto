"""PR 3: o frontend (lib/permissoes.js e App.js) é espelho do backend (permissoes.py).

- Todo código usado no frontend existe no backend.
- Toda aba do backend tem tela no menu do frontend.
- Toda rota protegida do App.js tem tela em lib/permissoes.js (senão ninguém abriria).
- Telas iniciais iguais nos dois lados.

Teste OFFLINE (só lê arquivos). Rodar: cd backend && python -m pytest tests/test_permissoes_frontend.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import permissoes as P  # noqa: E402

SRC = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src")
JS = open(os.path.join(SRC, "lib", "permissoes.js"), encoding="utf-8").read()
APP = open(os.path.join(SRC, "App.js"), encoding="utf-8").read()


def _codigos_js():
    achados = set()
    for lista in re.findall(r"codigos: \[([^\]]*)\]", JS):
        achados |= set(re.findall(r"'([a-z_]+)'", lista))
    return achados


def _codigos_em_tem():
    usados = set()
    for raiz, _, arquivos in os.walk(SRC):
        for nome in arquivos:
            if nome.endswith(".js") and not nome.endswith(".test.js"):
                texto = open(os.path.join(raiz, nome), encoding="utf-8").read()
                for args in re.findall(r"\btem\((?:user|eu|u)\s*,\s*([^)]*)\)", texto):
                    usados |= set(re.findall(r"'([a-z_]+)'", args))
    return usados


def test_todo_codigo_do_frontend_existe_no_backend():
    assert _codigos_js() <= set(P.CODIGOS)
    assert _codigos_em_tem() <= set(P.CODIGOS), _codigos_em_tem() - set(P.CODIGOS)


def test_toda_aba_tem_tela_no_menu():
    abas = {c for c, (_, _, tipo) in P.CODIGOS.items() if tipo == "aba"}
    assert abas <= _codigos_js(), abas - _codigos_js()


def test_toda_rota_protegida_tem_tela():
    rotas_js = set(re.findall(r"'(/[a-z\-/:A-Za-z]+)'", JS.split("export const TELA_INICIAL")[0]))
    protegidas = set()
    for bloco in re.findall(r'<Route\s+path="([^"]+)"\s+element=\{\s*<ProtectedRoute', APP):
        protegidas.add(bloco)
    assert protegidas, "não achei as rotas do App.js"
    assert protegidas <= rotas_js, protegidas - rotas_js


def test_telas_iniciais_iguais():
    bloco = JS.split("export const TELA_INICIAL = {")[1].split("};")[0]
    js = dict(re.findall(r"(\w+): '([^']+)'", bloco))
    assert js == P.TELA_INICIAL
