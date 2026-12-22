#!/usr/bin/env python3
"""Prepara as contas antigas para o login por usuário curto (contas.py).

Por padrão só MOSTRA o que faria (--dry-run): nome, e-mail, perfil e o usuário sugerido
(ana.emaus; repetido: ana2.emaus). Com --aplicar, grava só os campos novos:
  - `username`, apenas em quem ainda não tem;
  - `email_key` (o e-mail em minúsculas), apenas em quem ainda não tem.
Nunca mexe em senha, PIN, perfil, nome nem e-mail. Rodar de novo não muda o que já foi feito.
Pode rodar antes do merge: o login antigo (por e-mail) continua valendo.

E-mails iguais mudando só a maiúscula aparecem como ATENÇÃO e ficam sem `email_key`:
corrija um deles na tela de Usuários antes de entrar por e-mail.

Lê MONGO_URL e DB_NAME das variáveis de ambiente (não lê arquivo .env).

Uso:
    MONGO_URL=... DB_NAME=... python3 backend/scripts/migrar_usuarios.py            # só mostra
    MONGO_URL=... DB_NAME=... python3 backend/scripts/migrar_usuarios.py --aplicar  # grava
Código de saída: 0 ok; 1 há ATENÇÃO para resolver; 2 erro de conexão ou de configuração.
"""
import argparse
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import contas  # noqa: E402

CAMPOS = {"_id": 0, "id": 1, "name": 1, "email": 1, "email_key": 1, "username": 1, "role": 1, "is_active": 1, "created_at": 1}


def planejar(usuarios: list) -> dict:
    """O que gravar em cada conta. Puro: não toca no banco."""
    por_email = defaultdict(list)
    for u in usuarios:
        chave = contas.email_key(u.get("email"))
        if chave:
            por_email[chave].append(u)
    repetidos = {k for k, lista in por_email.items() if len(lista) > 1}

    ocupados = {u["username"] for u in usuarios if u.get("username")}
    linhas, avisos = [], []
    # Ativos primeiro: quem trabalha hoje fica com o usuário sem número.
    ordem = sorted(usuarios, key=lambda u: (u.get("is_active", True) is False, u.get("created_at") or "", u.get("name") or ""))
    for u in ordem:
        novo = {}
        if not u.get("username"):
            novo["username"] = contas.sugerir(u.get("name") or "", ocupados)
            ocupados.add(novo["username"])
        chave = contas.email_key(u.get("email"))
        if chave and not u.get("email_key"):
            if chave in repetidos:
                avisos.append(f"ATENÇÃO: e-mail repetido mudando só a maiúscula ({u.get('name')}): fica sem email_key")
            else:
                novo["email_key"] = chave
        linhas.append({"user": u, "set": novo})
    return {"linhas": linhas, "avisos": sorted(set(avisos))}


def mostrar(plano: dict, aplicar: bool) -> None:
    for linha in plano["linhas"]:
        u, novo = linha["user"], linha["set"]
        usuario = novo.get("username") or u.get("username")
        situacao = "" if u.get("is_active", True) is not False else " (inativo)"
        acao = ("grava " + ", ".join(sorted(novo))) if novo else "nada a fazer"
        print(f"  {u.get('role', ''):<11} {u.get('name', '')}{situacao}  <{u.get('email') or 'sem e-mail'}>"
              f"  usuário: {usuario}  [{acao}]")
    for aviso in plano["avisos"]:
        print(aviso)
    total = sum(1 for linha in plano["linhas"] if linha["set"])
    print(f"{'Gravadas' if aplicar else 'A gravar'}: {total} conta(s) de {len(plano['linhas'])}."
          + ("" if aplicar else " Nada foi gravado (rode com --aplicar)."))


def aplicar_plano(users, plano: dict) -> int:
    """Grava só o que falta: o filtro confere que o campo continua vazio."""
    gravadas = 0
    for linha in plano["linhas"]:
        for campo, valor in linha["set"].items():
            filtro = {"id": linha["user"]["id"], campo: {"$exists": False}}
            if campo == "username" and users.find_one({"username": valor}, {"_id": 0, "id": 1}):
                print(f"  pulado: {valor} foi usado por outra conta nesse meio-tempo")
                continue
            gravadas += users.update_one(filtro, {"$set": {campo: valor}}).modified_count
    return gravadas


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--dry-run", action="store_true", help="só mostra (padrão)")
    modo.add_argument("--aplicar", action="store_true", help="grava username e email_key")
    args = parser.parse_args(argv)

    mongo_url, db_name = os.environ.get("MONGO_URL"), os.environ.get("DB_NAME")
    faltando = [n for n, v in (("MONGO_URL", mongo_url), ("DB_NAME", db_name)) if not v]
    if faltando:
        print(f"Erro: defina as variáveis de ambiente: {', '.join(faltando)}", file=sys.stderr)
        return 2
    from pymongo import MongoClient
    from pymongo.errors import PyMongoError
    kwargs = {"serverSelectionTimeoutMS": 10000, "connectTimeoutMS": 10000}
    if mongo_url.startswith("mongodb+srv://") or "mongodb.net" in mongo_url:
        kwargs["tls"] = True
    try:
        client = MongoClient(mongo_url, **kwargs)
        try:
            users = client[db_name].users
            plano = planejar(list(users.find({}, CAMPOS)))
            mostrar(plano, args.aplicar)
            if args.aplicar:
                print(f"Campos gravados: {aplicar_plano(users, plano)}.")
        finally:
            client.close()
    except PyMongoError as exc:
        # Só o tipo do erro: a mensagem pode conter detalhes da conexão.
        print(f"Erro ao consultar o banco ({type(exc).__name__}).", file=sys.stderr)
        return 2
    return 1 if plano["avisos"] else 0


if __name__ == "__main__":
    sys.exit(main())
