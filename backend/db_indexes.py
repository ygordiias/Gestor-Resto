"""Índices das coleções de vendas, pagamentos, notas, caixa e consumo de funcionários.

Criados na subida do servidor (server.py, startup). `create_index` não faz
nada quando o índice já existe com a mesma definição, então rodar de novo é
seguro. Nenhum índice aqui apaga, altera ou reordena dados.

Os índices únicos em `id` (orders e cash_registers) só entraram depois de
`scripts/verificar_duplicados.py` não achar nenhum `id` repetido nem documento
sem `id` na produção (27/11/2026: 3586 orders, 94 cash_registers). Se um
duplicado aparecer depois, a criação falha, fica no log e nada é alterado.

Uma falha (por exemplo, um índice com o mesmo nome e outra definição criado à
mão no Atlas) é registrada no log e o servidor continua: sem o índice as
consultas só ficam mais lentas.
"""
from pymongo import ASCENDING, DESCENDING

# (coleção, chaves, nome, opções)
INDEXES = [
    ("orders", [("id", ASCENDING)], "orders_id_unique", {"unique": True}),
    ("cash_registers", [("id", ASCENDING)], "cash_registers_id_unique", {"unique": True}),
    # Consumo de funcionários (employee_credit.py). O nome é o padrão do MongoDB porque a
    # produção já tem este índice, criado antes pela própria rota de consumo.
    ("employee_credit_accounts", [("employee_id", ASCENDING), ("month", ASCENDING)], "employee_id_1_month_1",
     {"unique": True}),
    # Quitações: o id é o request_id da tela, e o único impede registrar duas vezes.
    ("employee_credit_settlements", [("id", ASCENDING)], "employee_credit_settlements_id_unique", {"unique": True}),
    ("employee_credit_settlements", [("employee_id", ASCENDING), ("at", DESCENDING)], "employee_credit_settlements_employee"),
    ("orders", [("is_closed", ASCENDING), ("closed_at", DESCENDING)], "orders_is_closed_closed_at"),
    ("orders", [("created_at", DESCENDING), ("_id", DESCENDING)], "orders_created_at"),
    ("orders", [("table_id", ASCENDING), ("is_closed", ASCENDING)], "orders_table_is_closed"),
    ("payments", [("order_id", ASCENDING)], "payments_order_id"),
    ("payments", [("register_id", ASCENDING)], "payments_register_id"),
    ("payments", [("created_at", DESCENDING), ("_id", DESCENDING)], "payments_created_at"),
    ("invoices", [("order_id", ASCENDING)], "invoices_order_id"),
    ("invoices", [("created_at", DESCENDING), ("_id", DESCENDING)], "invoices_created_at"),
    ("invoices", [("status", ASCENDING), ("created_at", DESCENDING)], "invoices_status_created_at"),
    ("cash_registers", [("closed_at", DESCENDING)], "cash_registers_closed_at"),
    ("payment_reversals", [("order_id", ASCENDING)], "payment_reversals_order_id"),
]


async def ensure_indexes(db, logger):
    """Cria os índices que faltam. Retorna (criados_ou_existentes, falhas)."""
    ok, failed = [], []
    for collection, keys, name, *opts in INDEXES:
        try:
            await db[collection].create_index(keys, name=name, **(opts[0] if opts else {}))
            ok.append(name)
        except Exception as e:  # nunca derruba a subida do servidor
            failed.append(name)
            # Só o tipo do erro: a mensagem do driver pode conter dados do banco.
            logger.warning(f"Índice {collection}.{name} não foi criado ({type(e).__name__})")
    logger.info(f"Índices verificados: {len(ok)} ok, {len(failed)} com falha")
    return ok, failed
