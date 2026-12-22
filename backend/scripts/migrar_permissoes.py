#!/usr/bin/env python3
"""Prepara as contas para a permissão por aba (PR 3, permissoes.py).

Por padrão só MOSTRA o que faria (--dry-run). Com --aplicar, grava apenas
`liberados: []` e `retirados: []` em quem ainda não tem esses campos. Nunca mexe em
senha, PIN, nome, e-mail nem no `role` (que é o modelo). Rodar de novo não muda nada.

Não precisa rodar para ninguém continuar entrando: quem não tem os campos já é lido
só com o modelo. O script deixa isso explícito e mostra, conta por conta, os códigos
de antes e de depois (devem ser iguais).

Avisos (código de saída 1):
- conta ativa com `role` desconhecido (ficaria sem nenhum código);
- nenhum superadmin ativo (o gerente perde Configurações, Financeiro, Bot, exportar e
  cadastro de mesas no PR 3: promova alguém antes);
- conta que já tem ajustes com código desconhecido (é ignorado na leitura).

Lê MONGO_URL e DB_NAME das variáveis de ambiente (não lê arquivo .env).

Uso:
    MONGO_URL=... DB_NAME=... python3 backend/scripts/migrar_permissoes.py            # só mostra
    MONGO_URL=... DB_NAME=... python3 backend/scripts/migrar_permissoes.py --aplicar  # grava
Código de saída: 0 ok; 1 há ATENÇÃO; 2 erro de conexão ou de configuração.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import permissoes  # noqa: E402

CAMPOS = {"_id": 0, "id": 1, "name": 1, "username": 1, "email": 1, "role": 1, "is_active": 1,
          "liberados": 1, "retirados": 1}


def _ativo(u: dict) -> bool:
    return u.get("is_active", True) is not False


def planejar(usuarios: list) -> dict:
    """O que gravar em cada conta. Puro: não toca no banco."""
    linhas, avisos = [], []
    for u in sorted(usuarios, key=lambda u: (not _ativo(u), u.get("role") or "", u.get("name") or "")):
        novo = {campo: [] for campo in ("liberados", "retirados") if campo not in u}
        antes = permissoes.codigos(u)
        depois = permissoes.codigos({**u, **novo})
        if antes != depois:  # não deve acontecer: listas vazias não mudam nada
            avisos.append(f"ATENÇÃO: {u.get('name')}: os códigos mudariam ({sorted(antes ^ depois)})")
        if _ativo(u) and u.get("role") not in permissoes.MODELOS:
            avisos.append(f"ATENÇÃO: {u.get('name')}: perfil '{u.get('role')}' desconhecido, fica sem nenhuma tela")
        for campo in ("liberados", "retirados"):
            lixo = [c for c in (u.get(campo) or []) if c not in permissoes.CODIGOS]
            if lixo:
                avisos.append(f"ATENÇÃO: {u.get('name')}: {campo} com código desconhecido {lixo} (ignorado)")
        linhas.append({"user": u, "set": novo, "codigos": sorted(depois)})
    if not any(u.get("role") == "superadmin" and _ativo(u) for u in usuarios):
        avisos.append("ATENÇÃO: nenhum superadmin ativo. Promova alguém antes do deploy do PR 3.")
    return {"linhas": linhas, "avisos": avisos}


def mostrar(plano: dict, aplicar: bool) -> None:
    for linha in plano["linhas"]:
        u, novo = linha["user"], linha["set"]
        modelo = permissoes.NOME_MODELO.get(u.get("role"), u.get("role") or "?")
        lib, ret = permissoes.ajustes(u)
        extra = "".join([f" +{','.join(sorted(lib))}" if lib else "", f" -{','.join(sorted(ret))}" if ret else ""])
        situacao = "" if _ativo(u) else " (inativo)"
        acao = ("grava " + ", ".join(sorted(novo))) if novo else "nada a fazer"
        print(f"  {modelo:<13} {u.get('name', '')}{situacao}  {u.get('username') or u.get('email') or ''}"
              f"{extra}  [{acao}]")
        print(f"                códigos ({len(linha['codigos'])}): {', '.join(linha['codigos'])}")
    for aviso in plano["avisos"]:
        print(aviso)
    total = sum(1 for linha in plano["linhas"] if linha["set"])
    print(f"{'Gravadas' if aplicar else 'A gravar'}: {total} conta(s) de {len(plano['linhas'])}."
          + ("" if aplicar else " Nada foi gravado (rode com --aplicar)."))


def aplicar_plano(users, plano: dict) -> int:
    """Grava só o que falta: o filtro confere que o campo continua sem existir."""
    gravadas = 0
    for linha in plano["linhas"]:
        for campo, valor in linha["set"].items():
            filtro = {"id": linha["user"]["id"], campo: {"$exists": False}}
            gravadas += users.update_one(filtro, {"$set": {campo: valor}}).modified_count
    return gravadas


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--dry-run", action="store_true", help="só mostra (padrão)")
    modo.add_argument("--aplicar", action="store_true", help="grava liberados e retirados vazios")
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
