#!/usr/bin/env python3
"""Lista os admins e superadmins ATIVOS que ainda não têm PIN de autorização. SOMENTE LEITURA.

Lê MONGO_URL e DB_NAME das variáveis de ambiente (não lê arquivo .env).
Só faz find. O banco responde apenas se o PIN existe: o hash nunca sai de lá.
Antes do PIN entrar no ar, todos aparecem sem PIN: a lista diz quem vai precisar criar.

Uso:
    MONGO_URL=... DB_NAME=... python3 backend/scripts/listar_admins_sem_pin.py
Código de saída: 0 todos têm PIN; 1 falta alguém; 2 erro de conexão ou de configuração.
"""
import os
import sys

from pymongo import MongoClient
from pymongo.errors import PyMongoError

ATIVOS = {"role": {"$in": ["admin", "superadmin"]}, "is_active": {"$ne": False}}
CAMPOS = {"_id": 0, "id": 1, "name": 1, "email": 1, "role": 1}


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
            todos = list(users.find(ATIVOS, CAMPOS).sort([("role", -1), ("name", 1)]))
            com_pin = {u["id"] for u in users.find({**ATIVOS, "pin_hash": {"$type": "string"}}, {"_id": 0, "id": 1})}
        finally:
            client.close()
    except PyMongoError as exc:
        # Só o tipo do erro: a mensagem pode conter detalhes da conexão.
        print(f"Erro ao consultar o banco ({type(exc).__name__}).", file=sys.stderr)
        return 2

    sem_pin = [u for u in todos if u.get("id") not in com_pin]
    print(f"Admins e superadmins ativos: {len(todos)}. Com PIN: {len(todos) - len(sem_pin)}. Sem PIN: {len(sem_pin)}.")
    if not any(u.get("role") == "superadmin" for u in todos):
        print("ATENÇÃO: nenhum superadmin ativo. Só ele zera PIN e recebe aviso de bloqueio.")
    for u in sem_pin:
        print(f"  {u.get('role', ''):<11} {u.get('name', '')}  <{u.get('email') or 'sem e-mail'}>")
    return 1 if sem_pin else 0


if __name__ == "__main__":
    sys.exit(main())
