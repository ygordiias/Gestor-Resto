#!/usr/bin/env python3
"""Teste do contador do Nº do pedido (order_numbers.py) num MongoDB LOCAL de verdade.

O teste offline (tests/test_numero_pedido.py) usa um banco falso; este confere
no MongoDB real que:
  1. 20 pedidos pegando número ao mesmo tempo (em 4 conexões separadas, como
     vários processos do servidor) recebem 1..20, sem repetir nem pular;
  2. o índice único (business_date, order_number) é criado com pedidos antigos
     sem número no banco e recusa um número repetido no mesmo dia;
  3. a virada do dia de operação acontece às 05:00 (04:59 ainda é a noite anterior).

SEGURANÇA: só aceita MongoDB em localhost/127.0.0.1 e usa um banco descartável
(gestor_resto_teste_contador), apagado no início e no fim. Não lê .env e não
usa a MONGO_URL de produção (se ela estiver no ambiente, é ignorada).

Uso (PowerShell, na pasta do projeto):
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\testar_contador_pedidos.py
Opcional: --url mongodb://127.0.0.1:27017  (padrão)
Código de saída: 0 passou; 1 falhou; 2 MongoDB local indisponível ou endereço recusado.
"""
import argparse
import asyncio
import logging
import os
import sys
from datetime import datetime
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402
from pymongo.errors import DuplicateKeyError, PyMongoError  # noqa: E402

import db_indexes  # noqa: E402
import order_numbers  # noqa: E402

DB_NAME = "gestor_resto_teste_contador"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
SIMULTANEOS = 20
CONEXOES = 4


def endereco_local(url: str) -> bool:
    if not url.startswith("mongodb://"):  # mongodb+srv:// é sempre remoto (Atlas)
        return False
    hosts = urlsplit(url).netloc.rsplit("@", 1)[-1]
    for host in hosts.split(","):
        name = host.rsplit(":", 1)[0].strip("[]") if not host.startswith("[") else host[1:host.index("]")]
        if name not in LOCAL_HOSTS:
            return False
    return True


def resultado(ok: bool, texto: str) -> bool:
    print(f"[{'PASSOU' if ok else 'FALHOU'}] {texto}")
    return ok


async def rodar(url: str) -> int:
    clientes = [AsyncIOMotorClient(url, serverSelectionTimeoutMS=5000) for _ in range(CONEXOES)]
    principal = clientes[0]
    try:
        await principal.admin.command("ping")
    except PyMongoError as e:
        print(f"MongoDB local indisponível ({type(e).__name__}). Ligue o serviço: Start-Service MongoDB")
        return 2
    db = principal[DB_NAME]
    oks = []
    try:
        await principal.drop_database(DB_NAME)
        await db.orders.insert_many([{"id": "antigo-1"}, {"id": "antigo-2"}])  # pedidos de antes do Nº

        # 1. 20 ao mesmo tempo, em 4 conexões
        agora = datetime(2026, 12, 5, 20, 0, tzinfo=order_numbers.SAO_PAULO)
        tarefas = [order_numbers.assign(clientes[i % CONEXOES][DB_NAME], agora) for i in range(SIMULTANEOS)]
        numeros = await asyncio.gather(*tarefas)
        lista = sorted(n["order_number"] for n in numeros)
        oks.append(resultado(lista == list(range(1, SIMULTANEOS + 1)),
                             f"{SIMULTANEOS} pedidos simultâneos em {CONEXOES} conexões: {lista}"))

        # 2. índice único parcial
        _, falhas = await db_indexes.ensure_indexes(db, logging.getLogger("teste"))
        oks.append(resultado("orders_business_date_number_unique" not in falhas,
                             "índice único (business_date, order_number) criado com pedidos antigos sem número"))
        for i, n in enumerate(numeros):
            await db.orders.insert_one({"id": f"novo-{i}", **n})
        try:
            await db.orders.insert_one({"id": "repetido", **numeros[0]})
            oks.append(resultado(False, "número repetido no mesmo dia foi aceito"))
        except DuplicateKeyError:
            oks.append(resultado(True, "número repetido no mesmo dia: recusado pelo banco"))

        # 3. virada às 05:00
        noite = await order_numbers.assign(db, datetime(2026, 12, 6, 4, 59, tzinfo=order_numbers.SAO_PAULO))
        manha = await order_numbers.assign(db, datetime(2026, 12, 6, 5, 0, tzinfo=order_numbers.SAO_PAULO))
        oks.append(resultado(noite == {"order_number": SIMULTANEOS + 1, "business_date": "2026-12-05"},
                             f"04:59 continua a noite anterior: {noite}"))
        oks.append(resultado(manha == {"order_number": 1, "business_date": "2026-12-06"},
                             f"05:00 recomeça em 1: {manha}"))
    finally:
        await principal.drop_database(DB_NAME)
        print(f"Banco de teste {DB_NAME} apagado.")
        for c in clientes:
            c.close()
    print("RESULTADO:", "PASSOU" if all(oks) else "FALHOU")
    return 0 if all(oks) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="mongodb://127.0.0.1:27017",
                        help="MongoDB LOCAL (só localhost/127.0.0.1)")
    url = parser.parse_args().url
    if not endereco_local(url):
        print("Recusado: este teste só roda num MongoDB local (localhost/127.0.0.1).")
        return 2
    return asyncio.run(rodar(url))


if __name__ == "__main__":
    sys.exit(main())
