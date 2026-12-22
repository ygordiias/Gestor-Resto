#!/usr/bin/env python3
"""Quem é admin e superadmin hoje, antes do PR 3 (permissões). SOMENTE LEITURA.

No PR 3 o admin vira GERENTE e perde Configurações, Financeiro, Bot, exportação,
mesas e aparelhos, que ficam só com o superadmin. Esta lista serve para o dono
decidir quem vira superadmin ANTES do deploy.

Mostra, de cada admin e superadmin: nome, usuário curto, e-mail, cargo, se está ativo
e se já tem PIN (só sim/não: o hash nunca sai do banco). No fim, conta as contas da
equipe por função e aponta nomes repetidos (a mesma pessoa com duas contas).

Lê MONGO_URL e DB_NAME das variáveis de ambiente (não lê arquivo .env).
Só faz find. Nunca busca senha, hash de senha nem hash de PIN.

Uso:
    MONGO_URL=... DB_NAME=... python3 backend/scripts/listar_gestao.py
Código de saída: 0 há superadmin ativo; 1 nenhum superadmin ativo; 2 erro de conexão ou de configuração.
"""
import os
import sys
import unicodedata
from collections import Counter, defaultdict

from pymongo import MongoClient
from pymongo.errors import PyMongoError

GESTAO = ("superadmin", "admin")
# Projeção por lista de permissão: só estes campos saem do banco.
CAMPOS = {"_id": 0, "id": 1, "name": 1, "username": 1, "email": 1, "role": 1, "roles": 1, "is_active": 1, "created_at": 1}
NOME_CARGO = {"superadmin": "superadmin", "admin": "admin -> gerente"}


def chave_nome(nome: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


def ativo(u: dict) -> bool:
    return u.get("is_active", True) is not False


def tabela(cab, linhas):
    larg = [max(len(c), *(len(l[i]) for l in linhas)) if linhas else len(c) for i, c in enumerate(cab)]
    fmt = "  ".join(f"{{:<{w}}}" for w in larg)
    print(fmt.format(*cab))
    print(fmt.format(*("-" * w for w in larg)))
    for l in linhas:
        print(fmt.format(*l))


def relatorio(todos: list, com_pin: set) -> int:
    """Imprime a lista e devolve o código de saída. Puro: não toca no banco."""
    gestao = sorted(
        (u for u in todos if u.get("role") in GESTAO),
        key=lambda u: (not ativo(u), GESTAO.index(u["role"]), chave_nome(u.get("name", ""))),
    )
    print("ADMIN E SUPERADMIN HOJE")
    tabela(
        ("NOME", "USUÁRIO", "E-MAIL", "CARGO NO PR 3", "ATIVO", "PIN"),
        [
            (
                str(u.get("name", "")),
                str(u.get("username") or "(sem)"),
                str(u.get("email") or ""),
                NOME_CARGO[u["role"]],
                "sim" if ativo(u) else "NÃO",
                "sim" if u.get("id") in com_pin else "não",
            )
            for u in gestao
        ],
    )

    supers = [u for u in gestao if u["role"] == "superadmin" and ativo(u)]
    admins = [u for u in gestao if u["role"] == "admin" and ativo(u)]
    print(f"\nAtivos: {len(supers)} superadmin(s), {len(admins)} admin(s) que viram gerente.")

    equipe = Counter(u.get("role") for u in todos if u.get("role") not in GESTAO and ativo(u))
    if equipe:
        print("Equipe ativa por função: " + ", ".join(f"{r} {n}" for r, n in sorted(equipe.items(), key=lambda x: str(x[0]))))
    ja_tem_roles = sum(1 for u in todos if u.get("roles"))
    print(f"Contas que já têm a lista de funções (roles): {ja_tem_roles} de {len(todos)}.")

    por_nome = defaultdict(list)
    for u in todos:
        if ativo(u) and chave_nome(u.get("name", "")):
            por_nome[chave_nome(u["name"])].append(u)
    repetidos = {k: v for k, v in por_nome.items() if len(v) > 1}
    if repetidos:
        print("\nNOMES REPETIDOS (talvez a mesma pessoa com duas contas; nada é juntado sozinho):")
        for lista in repetidos.values():
            print("  " + lista[0].get("name", "") + ": " + ", ".join(f"{u.get('username') or u.get('email')} ({u.get('role')})" for u in lista))

    if not supers:
        print("\nATENÇÃO: nenhum superadmin ativo. Promova alguém antes do deploy do PR 3.")
        return 1
    return 0



def main() -> int:
    mongo_url, db_name = os.environ.get("MONGO_URL"), os.environ.get("DB_NAME")
    faltando = [n for n, v in (("MONGO_URL", mongo_url), ("DB_NAME", db_name)) if not v]
    if faltando:
        print(f"Erro: defina as variáveis de ambiente: {', '.join(faltando)}", file=sys.stderr)
        return 2
    kwargs = {"serverSelectionTimeoutMS": 10000, "connectTimeoutMS": 10000}
    if mongo_url.startswith("mongodb+srv://") or "mongodb.net" in mongo_url:
        kwargs["tls"] = True
    try:
        client = MongoClient(mongo_url, **kwargs)
        try:
            users = client[db_name].users
            todos = list(users.find({}, CAMPOS))
            # O banco só diz se o PIN existe; o valor não sai de lá.
            com_pin = {u["id"] for u in users.find({"role": {"$in": list(GESTAO)}, "pin_hash": {"$type": "string"}}, {"_id": 0, "id": 1})}
        finally:
            client.close()
    except PyMongoError as exc:
        # Só o tipo do erro: a mensagem pode conter detalhes da conexão.
        print(f"Erro ao consultar o banco ({type(exc).__name__}).", file=sys.stderr)
        return 2

    print(f"Banco: {db_name}\n")
    return relatorio(todos, com_pin)


if __name__ == "__main__":
    sys.exit(main())
