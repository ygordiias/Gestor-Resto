"""Financeiro: rotas /api/finance/* com banco falso (permissões, geração, recebíveis, relatórios).

Teste OFFLINE. Rodar: cd backend && python -m pytest tests/test_finance_routes.py
"""
from datetime import timedelta

import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

import finance_calc as fc

ROLES = ["superadmin", "admin", "waiter", "cashier", "kitchen", "bar"]
USERS = {r: {"id": f"u-{r}", "name": r, "email": f"{r}@x", "role": r, "is_active": True} for r in ROLES}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs.extend(dict(u) for u in USERS.values())
    monkeypatch.setattr(server, "db", fake)
    return fake


def tok(role):
    return token_for(USERS[role]["id"])


EXPENSE = {"descricao": "Conta de luz", "categoria": "energia", "fornecedor": "CPFL", "valor": 432.10,
           "data_vencimento": "2026-12-15"}


# ------------------------------------------------------------------ permissões
@pytest.mark.parametrize("path", [
    "/api/finance/expenses", "/api/finance/receivables", "/api/finance/payroll",
    "/api/finance/settings", "/api/finance/cash-balance",
    "/api/finance/reports/sales_summary?inicio=2026-12-01&fim=2026-12-02",
    "/api/finance/reports/cash_projection?ate=2026-12-20",
])
@pytest.mark.parametrize("role", ["admin", "waiter", "cashier", "kitchen", "bar"])  # PR 3: gerente (admin) não vê o Financeiro
def test_only_admin_reads_finance(db, path, role):
    assert call("GET", path, token=tok(role))[0] == 403


def test_without_token_is_rejected(db):
    assert call("GET", "/api/finance/expenses")[0] in (401, 403)


def test_role_comes_from_jwt_user_not_from_body(db):
    status, _ = call("POST", "/api/finance/expenses", token=tok("cashier"),
                     body={**EXPENSE, "role": "admin", "criado_por": {"id": "u-admin"}})
    assert status == 403
    assert db.expenses.docs == []


@pytest.mark.parametrize("role", ["superadmin"])  # PR 3: Financeiro só com o superadmin
def test_admin_and_superadmin_create_expense(db, role):
    status, body = call("POST", "/api/finance/expenses", token=tok(role),
                        body={**EXPENSE, "numero_nota": "NF 123", "observacao": "dezembro"})
    assert status == 200, body
    assert body["valor"] == 432.10 and body["status"] == "em_aberto"
    assert body["numero_nota"] == "NF 123" and body["data_competencia"] == "2026-12-15"
    assert body["criado_por"]["id"] == USERS[role]["id"]
    assert db.expenses.docs[0]["valor_cents"] == 43210


def test_invalid_category_and_date(db):
    assert call("POST", "/api/finance/expenses", token=tok("superadmin"), body={**EXPENSE, "categoria": "x"})[0] == 422
    assert call("POST", "/api/finance/expenses", token=tok("superadmin"),
                body={**EXPENSE, "data_vencimento": "15/12/2026"})[0] == 422


# ------------------------------------------------------------------ despesas
def test_pay_expense_once_and_list_by_status(db):
    _, e = call("POST", "/api/finance/expenses", token=tok("superadmin"), body=EXPENSE)
    status, paid = call("POST", f"/api/finance/expenses/{e['id']}/pay", token=tok("superadmin"),
                        body={"data_pagamento": "2026-12-14", "forma_pagamento": "pix"})
    assert status == 200 and paid["status"] == "paga"
    assert call("POST", f"/api/finance/expenses/{e['id']}/pay", token=tok("superadmin"),
                body={"data_pagamento": "2026-12-14"})[0] == 409
    _, aberto = call("GET", "/api/finance/expenses?status=em_aberto", token=tok("superadmin"))
    _, pagas = call("GET", "/api/finance/expenses?status=paga", token=tok("superadmin"))
    assert aberto["total"] == 0 and pagas["total"] == 1


def test_expense_list_is_paginated(db):
    for i in range(5):
        call("POST", "/api/finance/expenses", token=tok("superadmin"),
             body={**EXPENSE, "data_vencimento": f"2026-12-1{i}"})
    _, body = call("GET", "/api/finance/expenses?skip=1&limit=2", token=tok("superadmin"))
    assert body["total"] == 5 and len(body["items"]) == 2
    assert [x["data_vencimento"] for x in body["items"]] == ["2026-12-11", "2026-12-12"]
    assert call("GET", "/api/finance/expenses?limit=5000", token=tok("superadmin"))[0] == 422


# ------------------------------------------------------------------ geração do mês
def test_generate_month_is_idempotent(db):
    call("POST", "/api/finance/expenses", token=tok("superadmin"),
         body={**EXPENSE, "descricao": "Aluguel", "categoria": "aluguel", "valor": 3000,
               "recorrente": {"frequencia": "mensal", "dia": 10}})
    call("POST", "/api/finance/expenses", token=tok("superadmin"),
         body={**EXPENSE, "descricao": "Gelo", "categoria": "insumos", "valor": 50,
               "recorrente": {"frequencia": "semanal", "dia": 4}})
    db.employee_credit_employees.docs.append({"id": "ec1", "name": "Ana"})
    status, prof = call("POST", "/api/finance/payroll/profiles", token=tok("superadmin"),
                        body={"nome": "Ana", "tipo": "mensal", "valor": 2000, "dias_pagamento": [5],
                              "vale": 800, "dia_vale": 20, "employee_credit_id": "ec1", "user_id": "u-waiter"})
    assert status == 200, prof
    status, first = call("POST", "/api/finance/generate-month?mes=2026-12", token=tok("superadmin"))
    assert status == 200
    assert first["criados"] == {"recorrentes": 1 + 4, "folha": 2}  # aluguel + 4 sextas; vale + salário
    _, again = call("POST", "/api/finance/generate-month?mes=2026-12", token=tok("superadmin"))
    assert again["criados"] == {"recorrentes": 0, "folha": 0}
    # Modelo recorrente não aparece como conta a pagar.
    _, aberto = call("GET", "/api/finance/expenses?status=em_aberto&limit=200", token=tok("superadmin"))
    assert aberto["total"] == 7


def test_payroll_shows_credit_as_suggestion_only(db):
    db.employee_credit_employees.docs.append({"id": "ec1", "name": "Ana"})
    db.employee_credit_accounts.docs.extend([
        {"employee_id": "ec1", "month": "2026-11", "charged_cents": 5000, "paid_cents": 2000},
        {"employee_id": "ec1", "month": "2026-12", "charged_cents": 3000, "paid_cents": 0},
        {"employee_id": "ec1", "month": "2027-01", "charged_cents": 9999, "paid_cents": 0},
    ])
    call("POST", "/api/finance/payroll/profiles", token=tok("superadmin"),
         body={"nome": "Ana", "tipo": "mensal", "valor": 2000, "employee_credit_id": "ec1"})
    call("POST", "/api/finance/generate-month?mes=2026-12", token=tok("superadmin"))
    before = [dict(a) for a in db.employee_credit_accounts.docs]
    status, body = call("GET", "/api/finance/payroll?mes=2026-12", token=tok("superadmin"))
    assert status == 200
    row = body["funcionarios"][0]
    assert row["abatimento_credito_sugerido"] == 60.0  # 30 (nov) + 30 (dez)
    assert row["total_mes"] == 2000.0
    assert db.employee_credit_accounts.docs == before  # nada baixado


def test_payroll_profile_rejects_unknown_links(db):
    body = {"nome": "Ana", "tipo": "mensal", "valor": 2000}
    assert call("POST", "/api/finance/payroll/profiles", token=tok("superadmin"),
                body={**body, "user_id": "nao-existe"})[0] == 422
    assert call("POST", "/api/finance/payroll/profiles", token=tok("superadmin"),
                body={**body, "employee_credit_id": "nao-existe"})[0] == 422
    assert call("POST", "/api/finance/payroll/profiles", token=tok("superadmin"),
                body={**body, "tipo": "diaria"})[0] == 422


# ------------------------------------------------------------------ recebíveis
def _platform_orders(db):
    db.orders.docs.extend([
        {"id": "if1", "is_closed": True, "closed_at": "2026-12-01T15:00:00+00:00", "status": "delivered",
         "source": "online", "platform": "ifood", "total": 100, "settlement_status": "pending_platform"},
        {"id": "n99", "is_closed": True, "closed_at": "2026-12-01T15:00:00+00:00", "status": "delivered",
         "source": "online", "external_source": "nostfood", "external_origin_platform": "99food",
         "platform": "nostfood", "total": 57, "delivery_fee": 7, "delivery_type": "delivery",
         "settlement_status": "pending_platform"},
        {"id": "tst", "is_closed": True, "closed_at": "2026-12-01T15:00:00+00:00", "status": "delivered",
         "source": "online", "platform": "ifood", "total": 10, "settlement_status": "pending_platform",
         "is_test": True},
    ])


def test_receivables_sync_once_and_receive_with_real_value(db):
    _platform_orders(db)
    call("PUT", "/api/finance/settings", token=tok("superadmin"),
         body={"taxa_plataforma_pct": {"ifood": 12, "99food": 10},
               "prazo_repasse_dias": {"ifood": 30, "99food": 7, "mercado_pago": 1, "outros": 7}})
    assert call("POST", "/api/finance/receivables/sync", token=tok("superadmin"))[1] == {"criados": 2}
    assert call("POST", "/api/finance/receivables/sync", token=tok("superadmin"))[1] == {"criados": 0}
    _, lst = call("GET", "/api/finance/receivables?status=previsto", token=tok("superadmin"))
    by_order = {r["order_id"]: r for r in lst["items"]}
    assert by_order["if1"]["data_prevista"] == "2026-12-31"
    assert by_order["if1"]["valor_liquido_estimado"] == 88.0
    assert by_order["n99"]["origem"] == "99food" and by_order["n99"]["data_prevista"] == "2026-12-08"

    _, s = call("GET", "/api/finance/reports/sales_summary?inicio=2026-12-01&fim=2026-12-01", token=tok("superadmin"))
    assert s["por_canal"]["ifood"]["taxa_plataforma_status"] == "estimado"
    assert s["por_canal"]["ifood"]["taxa_plataforma"] == 12.0

    rid = by_order["if1"]["id"]
    status, r = call("POST", f"/api/finance/receivables/{rid}/receive", token=tok("superadmin"),
                     body={"valor_recebido": 85, "data_recebida": "2026-12-31"})
    assert status == 200 and r["status"] == "recebido"
    assert call("POST", f"/api/finance/receivables/{rid}/receive", token=tok("superadmin"),
                body={"valor_recebido": 85, "data_recebida": "2026-12-31"})[0] == 409
    _, s = call("GET", "/api/finance/reports/sales_summary?inicio=2026-12-01&fim=2026-12-01", token=tok("superadmin"))
    assert s["por_canal"]["ifood"]["taxa_plataforma_status"] == "real"
    assert s["por_canal"]["ifood"]["taxa_plataforma"] == 15.0
    assert s["entregas"]["por_canal"]["99food"] == {"entregas": 1, "taxa_entrega": 7.0, "taxa_media": 7.0}
    # Pedidos não foram alterados.
    assert "settlement_net" not in db.orders.docs[0]


def test_sales_summary_range_is_limited(db):
    assert call("GET", "/api/finance/reports/sales_summary?inicio=2025-01-01&fim=2026-12-31",
                token=tok("superadmin"))[0] == 422
    assert call("GET", "/api/finance/reports/sales_summary?inicio=2026-12-10&fim=2026-12-01",
                token=tok("superadmin"))[0] == 422


# ------------------------------------------------------------------ projeção
def test_cash_projection_requires_snapshot(db):
    assert call("GET", "/api/finance/reports/cash_projection?ate=2026-12-20", token=tok("superadmin"))[0] == 409


def _sold(oid, day, total, fee=0, **kw):
    return {"id": oid, "is_closed": True, "closed_at": f"{day}T15:00:00+00:00", "status": "delivered",
            "total": total, "service_fee": fee, "items": [], **kw}


def test_cash_projection_route_with_10pct_and_delivery(db):
    """Saldo informado na quarta 09/12/2026 às 17h; repasse do 10% às terças; projeção até 16/12."""
    call("PUT", "/api/finance/settings", token=tok("superadmin"),
         body={"taxa_plataforma_pct": {"ifood": 0, "99food": 0},
               "prazo_repasse_dias": {"ifood": 30, "99food": 7, "mercado_pago": 1, "outros": 7},
               "repasse_10_dia_semana": 1})
    db.cash_balance_snapshots.docs.append({"id": "s", "saldo_cents": 50000,
                                           "informado_em": "2026-12-09T20:00:00+00:00"})
    db.orders.docs.extend([
        _sold("qua", "2026-12-02", 880, 80),   # quarta: líquida 800, 10% 80 (já repassado em 08/12)
        _sold("seg", "2026-12-07", 220, 20),   # segunda: líquida 200, 10% 20
        _sold("hoje", "2026-12-09", 330, 30),  # dia do saldo: fora das médias, 10% 30 a repassar
        _sold("n99", "2026-12-04", 57, 0, source="online", external_source="nostfood",
              external_origin_platform="99food", platform="nostfood", delivery_fee=7,
              delivery_type="delivery"),       # sexta: líquida 50, entrega 7
    ])
    # Em aberto até o horizonte: conta; paga, cancelada e modelo recorrente: não.
    _, e = call("POST", "/api/finance/expenses", token=tok("superadmin"),
                body={**EXPENSE, "valor": 600, "data_vencimento": "2026-12-10"})
    _, paid = call("POST", "/api/finance/expenses", token=tok("superadmin"),
                   body={**EXPENSE, "valor": 9999, "data_vencimento": "2026-12-10"})
    call("POST", f"/api/finance/expenses/{paid['id']}/pay", token=tok("superadmin"), body={"data_pagamento": "2026-12-10"})
    _, canc = call("POST", "/api/finance/expenses", token=tok("superadmin"),
                   body={**EXPENSE, "valor": 9999, "data_vencimento": "2026-12-10"})
    call("POST", f"/api/finance/expenses/{canc['id']}/cancel", token=tok("superadmin"), body={"motivo": "lançado errado"})
    call("POST", "/api/finance/expenses", token=tok("superadmin"),
         body={**EXPENSE, "valor": 9999, "recorrente": {"frequencia": "mensal", "dia": 1}})
    call("POST", "/api/finance/receivables", token=tok("superadmin"),
         body={"origem": "mercado_pago", "valor": 300, "data_prevista": "2026-12-16"})

    status, r = call("GET", "/api/finance/reports/cash_projection?ate=2026-12-16", token=tok("superadmin"))
    assert status == 200, r
    by_day = {d["data"]: d for d in r["serie"]}
    assert list(by_day) == [f"2026-12-{d}" for d in range(10, 17)]
    assert by_day["2026-12-10"]["saidas"] == 600.0
    assert r["primeiro_dia_negativo"] == "2026-12-10"
    # Taxa de entrega entra como entrada prevista (média da sexta: 7 / 8 semanas).
    assert by_day["2026-12-11"]["entrega_prevista"] == 0.88
    assert by_day["2026-12-11"]["vendas_previstas"] == 6.25
    # 10% entra pela média do dia da semana (segunda 20/8, quarta 80/8)...
    assert by_day["2026-12-14"]["taxa_servico_prevista"] == 2.5
    assert by_day["2026-12-16"]["taxa_servico_prevista"] == 10.0
    # ...e sai no repasse de terça: semana 07-13/12 = 20 (segunda) + 30 (dia do saldo).
    assert r["repasses_10"] == [{"data": "2026-12-15", "semana_inicio": "2026-12-07", "valor": 50.0}]
    assert by_day["2026-12-15"]["repasse_10"] == 50.0
    assert by_day["2026-12-16"]["recebiveis"] == 300.0
    assert r["saldo_final"] == round(500 - 600 + 6.25 + 0.88 + 25 + 2.5 - 50 + 100 + 10 + 300, 2)


def test_cash_projection_horizon_limit(db):
    call("POST", "/api/finance/cash-balance", token=tok("superadmin"), body={"saldo": 1})
    far = (fc.today_local() + timedelta(days=400)).isoformat()
    assert call("GET", f"/api/finance/reports/cash_projection?ate={far}", token=tok("superadmin"))[0] == 422


# ------------------------------------------------------------------ outros relatórios
def test_cmv_flags_products_without_recipe(db):
    db.orders.docs.append({"id": "o1", "is_closed": True, "closed_at": "2026-12-01T15:00:00+00:00",
                           "status": "delivered", "total": 70, "service_fee": 0, "items": [
                               {"product_id": "p1", "product_name": "X-Burger", "quantity": 2, "unit_price": 25},
                               {"product_id": "p2", "product_name": "Suco", "quantity": 1, "unit_price": 10},
                               {"product_id": "p1", "product_name": "X-Burger", "quantity": 1, "unit_price": 0,
                                "is_courtesy": True, "courtesy_original_price": 25}]})
    db.recipes.docs.append({"id": "r1", "product_id": "p1", "ingredients": [{"stock_item_id": "s1", "quantity": 1}]})
    db.stock.docs.append({"id": "s1", "name": "Pão+carne", "unit_cost": 8})
    status, r = call("GET", "/api/finance/reports/cmv?inicio=2026-12-01&fim=2026-12-01", token=tok("superadmin"))
    assert status == 200, r
    assert r["cmv_parcial"] is True and r["produtos_sem_ficha"] == ["Suco"]
    burger = next(i for i in r["items"] if i["product_id"] == "p1")
    assert burger["quantidade"] == 2 and burger["quantidade_cortesia"] == 1
    assert burger["cmv"] == 24.0  # 3 unidades x 8 (cortesia também consome)
    assert r["receita_produtos"] == 60.0

    _, sp = call("GET", "/api/finance/reports/sales_by_product?inicio=2026-12-01&fim=2026-12-01&limit=1",
                 token=tok("superadmin"))
    assert sp["total"] == 2 and sp["items"][0]["produto"] == "X-Burger" and sp["items"][0]["receita"] == 50.0


def test_purchases_and_expenses_by_category(db):
    for forn, v in (("Atacadão", 300), ("Atacadão", 200), ("Hortifruti", 80)):
        call("POST", "/api/finance/expenses", token=tok("superadmin"),
             body={**EXPENSE, "categoria": "insumos", "fornecedor": forn, "valor": v,
                   "data_vencimento": "2026-12-03", "numero_nota": "NF"})
    call("POST", "/api/finance/expenses", token=tok("superadmin"), body=EXPENSE)
    _, p = call("GET", "/api/finance/reports/purchases?inicio=2026-12-01&fim=2026-12-31", token=tok("superadmin"))
    assert p["valor_total"] == 580.0 and p["total"] == 3
    assert p["por_fornecedor"][0] == {"fornecedor": "Atacadão", "valor": 500.0}
    _, c = call("GET", "/api/finance/reports/expenses_by_category?inicio=2026-12-01&fim=2026-12-31",
                token=tok("superadmin"))
    cats = {x["categoria"]: x for x in c["categorias"]}
    assert cats["insumos"]["total"] == 580.0 and cats["energia"]["em_aberto"] == 432.1
    assert c["total"] == 1012.1


def test_growth_route(db):
    status, r = call("GET", "/api/finance/reports/growth?granularidade=semanal&periodos=4", token=tok("superadmin"))
    assert status == 200 and len(r["periodos"]) == 4


def test_snapshot_is_append_only(db):
    call("POST", "/api/finance/cash-balance", token=tok("superadmin"), body={"saldo": 100})
    call("POST", "/api/finance/cash-balance", token=tok("superadmin"), body={"saldo": -50.5})
    _, lst = call("GET", "/api/finance/cash-balance", token=tok("superadmin"))
    assert lst["total"] == 2
    assert sorted(x["saldo"] for x in lst["items"]) == [-50.5, 100.0]
    assert all(x["autor"]["id"] == "u-superadmin" for x in lst["items"])
