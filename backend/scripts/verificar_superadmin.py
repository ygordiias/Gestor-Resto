#!/usr/bin/env python3
"""Confere que há pelo menos um superadmin ATIVO. SOMENTE LEITURA.

No PR 3 só o superadmin abre Configurações, Financeiro, Bot, exportação, cadastro de
mesas e Aparelhos. Rode antes do deploy: sem superadmin ativo ninguém mexe nisso.

Lê MONGO_URL e DB_NAME das variáveis de ambiente (não lê arquivo .env). Só faz find.

Uso:
    MONGO_URL=... DB_NAME=... python3 backend/scripts/verificar_superadmin.py
Código de saída: 0 há superadmin ativo; 1 não há; 2 erro de conexão ou de configuração.
"""
import os
import sys

FILTRO = {"role": "superadmin", "is_active": {"$ne": False}}
CAMPOS = {"_id": 0, "name": 1, "username": 1, "email": 1}


def resultado(supers: list) -> int:
    if not supers:
        print("NÃO há superadmin ativo. Promova alguém pela tela Usuários antes do deploy do PR 3.")
        return 1
    print(f"Superadmin ativo: {len(supers)}")
    for s in supers:
        print(f"  {s.get('name', '')}  {s.get('username') or s.get('email') or ''}")
    return 0


def main() -> int:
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
            supers = list(client[db_name].users.find(FILTRO, CAMPOS).sort("name", 1))
        finally:
            client.close()
    except PyMongoError as exc:
        print(f"Erro ao consultar o banco ({type(exc).__name__}).", file=sys.stderr)
        return 2
    return resultado(supers)


if __name__ == "__main__":
    sys.exit(main())
