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
    # Nº do Gestor por dia de operação (order_numbers.py). Só pedidos com número:
    # os anteriores a este campo ficam fora do índice.
    ("orders", [("business_date", ASCENDING), ("order_number", ASCENDING)], "orders_business_date_number_unique",
     {"unique": True, "partialFilterExpression": {"order_number": {"$exists": True}}}),
    # Link de acompanhar do pedido do site (só pedidos que têm o código).
    ("orders", [("tracking_token", ASCENDING)], "orders_tracking_token_unique",
     {"unique": True, "partialFilterExpression": {"tracking_token": {"$type": "string"}}}),
    ("payments", [("order_id", ASCENDING)], "payments_order_id"),
    ("payments", [("register_id", ASCENDING)], "payments_register_id"),
    ("payments", [("created_at", DESCENDING), ("_id", DESCENDING)], "payments_created_at"),
    ("invoices", [("order_id", ASCENDING)], "invoices_order_id"),
    ("invoices", [("created_at", DESCENDING), ("_id", DESCENDING)], "invoices_created_at"),
    ("invoices", [("status", ASCENDING), ("created_at", DESCENDING)], "invoices_status_created_at"),
    ("cash_registers", [("closed_at", DESCENDING)], "cash_registers_closed_at"),
    ("payment_reversals", [("order_id", ASCENDING)], "payment_reversals_order_id"),
    # Reservas (reservations.py): coleção nova. Lista por dia e checagem de conflito por mesa.
    ("reservations", [("date", ASCENDING), ("time", ASCENDING)], "reservations_date_time"),
    ("reservations", [("table_id", ASCENDING), ("date", ASCENDING)], "reservations_table_date"),
    # Página pública de reservas: pendentes e limite por telefone.
    ("reservations", [("status", ASCENDING), ("customer_phone", ASCENDING)], "reservations_status_phone"),
    # Limite de pedidos por IP (só o hash do IP); o documento some quando a janela vence.
    ("public_rate_limits", [("expires_at", ASCENDING)], "public_rate_limits_ttl", {"expireAfterSeconds": 0}),
    # PIN de autorização (autorizacao.py): a contagem de erros some no prazo; os avisos, em 90 dias.
    ("pin_attempts", [("expires_at", ASCENDING)], "pin_attempts_ttl", {"expireAfterSeconds": 0}),
    # Tentativas de login (limite_login.py): só hashes, apagados pelo TTL.
    ("login_attempts", [("expires_at", ASCENDING)], "login_attempts_ttl", {"expireAfterSeconds": 0}),
    ("security_alerts", [("created_at", ASCENDING)], "security_alerts_ttl", {"expireAfterSeconds": 90 * 24 * 3600}),
    # Contas (contas.py): usuário curto único, só para quem tem. Campo novo, sem legado.
    ("users", [("username", ASCENDING)], "users_username_unique",
     {"unique": True, "partialFilterExpression": {"username": {"$type": "string"}}}),
    # E-mail em minúsculas para o login. Sem único: contas antigas podem repetir o e-mail
    # mudando só a maiúscula (scripts/migrar_usuarios.py aponta antes).
    ("users", [("email_key", ASCENDING)], "users_email_key"),
    # Aparelhos fixos (aparelhos.py). Coleção nova: o único não tem legado.
    ("devices", [("id", ASCENDING)], "devices_id_unique", {"unique": True}),
    ("devices", [("code_hash", ASCENDING)], "devices_code_hash"),
    # Sessões das telas fixas (kiosk_sessions.py). Coleção nova: o único não tem legado.
    ("sessions", [("token_hash", ASCENDING)], "sessions_token_hash_unique", {"unique": True}),
    ("sessions", [("user_id", ASCENDING)], "sessions_user_id"),
    # Apaga a sessão quando ela vence (30 dias sem uso).
    ("sessions", [("expires_at", ASCENDING)], "sessions_ttl", {"expireAfterSeconds": 0}),
    # Financeiro (finance_module.py): coleções novas, vazias na primeira subida.
    ("orders", [("settlement_status", ASCENDING), ("closed_at", DESCENDING)], "orders_settlement_status_closed_at"),
    ("expenses", [("id", ASCENDING)], "expenses_id_unique", {"unique": True}),
    ("expenses", [("origem_chave", ASCENDING)], "expenses_origem_chave_unique",
     {"unique": True, "partialFilterExpression": {"origem_chave": {"$type": "string"}}}),
    ("expenses", [("data_pagamento", ASCENDING), ("data_vencimento", ASCENDING)], "expenses_pagamento_vencimento"),
    ("expenses", [("categoria", ASCENDING), ("data_competencia", ASCENDING)], "expenses_categoria_competencia"),
    ("expenses", [("payroll_profile_id", ASCENDING), ("data_vencimento", ASCENDING)], "expenses_folha_vencimento"),
    # Notas de compra: a mesma nota não entra duas vezes (cancelada pode ser lançada de novo).
    ("expenses", [("chave_nota", ASCENDING)], "expenses_chave_nota_unique",
     {"unique": True, "partialFilterExpression": {"chave_nota": {"$type": "string"}, "cancelada": False}}),
    ("expenses", [("cnpj_fornecedor", ASCENDING), ("criado_em", DESCENDING)], "expenses_cnpj_criado",
     {"partialFilterExpression": {"cnpj_fornecedor": {"$type": "string"}}}),
    # Estoque automático (estoque_auto.py): coleções novas.
    ("stock_entries", [("id", ASCENDING)], "stock_entries_id_unique", {"unique": True}),
    ("stock_entries", [("criado_em", DESCENDING)], "stock_entries_criado"),
    ("stock_entries", [("despesa_id", ASCENDING)], "stock_entries_despesa"),
    ("stock_rules", [("chave", ASCENDING)], "stock_rules_chave_unique", {"unique": True}),
    ("stock_aliases", [("chave", ASCENDING)], "stock_aliases_chave_unique", {"unique": True}),
    ("payroll_profiles", [("id", ASCENDING)], "payroll_profiles_id_unique", {"unique": True}),
    ("receivables", [("id", ASCENDING)], "receivables_id_unique", {"unique": True}),
    ("receivables", [("order_id", ASCENDING)], "receivables_order_id_unique",
     {"unique": True, "partialFilterExpression": {"order_id": {"$type": "string"}}}),
    ("receivables", [("data_recebida", ASCENDING), ("data_prevista", ASCENDING)], "receivables_recebida_prevista"),
    ("cash_balance_snapshots", [("informado_em", DESCENDING)], "cash_balance_snapshots_informado_em"),
    # Histórico de alterações do Financeiro (só inclusão).
    ("finance_audit", [("id", ASCENDING)], "finance_audit_id_unique", {"unique": True}),
    ("finance_audit", [("entidade", ASCENDING), ("entidade_id", ASCENDING), ("em", DESCENDING)],
     "finance_audit_entidade_em"),
    # WhatsApp (5B): mensagem da Meta repetida é ignorada; um registro de conversa por número.
    ("whatsapp_mensagens", [("wa_message_id", ASCENDING)], "whatsapp_mensagens_wa_id_unique",
     {"unique": True, "partialFilterExpression": {"wa_message_id": {"$type": "string"}}}),
    ("whatsapp_mensagens", [("conversa_id", ASCENDING), ("at", ASCENDING)], "whatsapp_mensagens_conversa_at"),
    ("whatsapp_mensagens", [("wa_message_id_saida", ASCENDING)], "whatsapp_mensagens_saida",
     {"partialFilterExpression": {"wa_message_id_saida": {"$type": "string"}}}),
    ("whatsapp_conversas", [("wa_id", ASCENDING)], "whatsapp_conversas_wa_id_unique", {"unique": True}),
    ("whatsapp_conversas", [("id", ASCENDING)], "whatsapp_conversas_id_unique", {"unique": True}),
    # PR 3: histórico de permissões (quem, quando, antes e depois) e da entrega ligada/desligada.
    ("user_audit", [("user_id", ASCENDING), ("em", DESCENDING)], "user_audit_user_em"),
    ("delivery_audit", [("em", DESCENDING)], "delivery_audit_em"),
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
