"""Fase 2: consumo de funcionários (employee_credit.py).

Teste OFFLINE (banco falso em memória, sem servidor e sem rede).
Rodar: cd backend && python -m pytest tests/test_consumo_funcionarios.py

Regras conferidas: mês do dia de operação (virada às 05:00), prazo até o dia
10 para o saldo do mês anterior, mensagem de bloqueio com valores, exceção
liberada por admin com motivo e teto de R$ 50, quitação (mais antigo primeiro,
parcial, dinheiro/Pix/cartão no caixa fora das vendas, folha fora do caixa),
extrato por período e permissões do caixa.
"""
from datetime import datetime

import pytest

import employee_credit as ec
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for
from _pin import COM_PIN, pin_hash

SP = ec.order_numbers.SAO_PAULO
PASSWORD = "senha-do-admin"
HASH = server.get_password_hash(PASSWORD)  # bcrypt é lento: calcula uma vez
ADMIN = {"id": "u-admin", "name": "Admin", "email": "admin@x", "role": "admin", "is_active": True, "password": HASH}
CAIXA = {"id": "u-caixa", "name": "Caixa", "email": "caixa@x", "role": "cashier", "is_active": True}
GARCOM = {"id": "u-garcom", "name": "Garçom", "email": "g@x", "role": "waiter", "is_active": True}
EMP = {"id": "emp-1", "name": "Joana", "active": True, "monthly_limit_cents": 10000, "discount_pct": 0}
LANCHE = {"id": "p-lanche", "name": "Lanche", "price": 30.0, "is_available": True}
SUCO = {"id": "p-suco", "name": "Suco", "price": 10.0, "is_available": True}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA), dict(GARCOM)]
    fake.employee_credit_employees.docs.append(dict(EMP))
    fake.products.docs += [dict(LANCHE), dict(SUCO)]
    monkeypatch.setattr(server, "db", fake)
    set_clock(monkeypatch, 2026, 12, 5, 20, 0)
    return fake


def set_clock(monkeypatch, *args):
    monkeypatch.setattr(ec, "now", lambda: datetime(*args, tzinfo=SP))


_seq = [0]


def rid(prefix="req"):
    _seq[0] += 1
    return f"{prefix}-{_seq[0]:012d}"


def buy(user, items, exception=None, employee_id="emp-1"):
    body = {"employee_id": employee_id, "request_id": rid("buy"),
            "items": [{"product_id": p, "quantity": q} for p, q in items]}
    if exception is not None:
        body["exception"] = exception
    return call("POST", "/api/employee-credit/purchases", token_for(user["id"]), body)


def settle(user, amount, method, request_id=None, note=""):
    return call("POST", "/api/employee-credit/employees/emp-1/settlements", token_for(user["id"]),
                {"request_id": request_id or rid("settle"), "amount": amount, "method": method, "note": note})


def account(db, month):
    return next(a for a in db.employee_credit_accounts.docs if a["month"] == month)


def old_month(db, month, charged, paid=0):
    db.employee_credit_accounts.docs.append({
        "employee_id": "emp-1", "month": month, "limit_cents": 10000,
        "charged_cents": charged, "paid_cents": paid,
        "transactions": [{"id": f"old-{month}", "type": "purchase", "amount": charged / 100,
                          "at": f"{month}-15T15:00:00+00:00", "items": []}]})


def open_register(db):
    db.cash_registers.docs.append({"id": "reg-1", "is_open": True, "initial_amount": 100.0,
                                   "opened_at": "2026-12-05T12:00:00+00:00"})


def overview(user=ADMIN, query=""):
    status, data = call("GET", f"/api/employee-credit/overview{query}", token_for(user["id"]))
    assert status == 200, data
    return data["employees"][0]


# ---------- regras puras ----------

@pytest.mark.parametrize("today, blocking, grace", [
    ("2026-12-01", 0, 4000),    # dentro do prazo
    ("2026-12-10", 0, 4000),    # último dia do prazo
    ("2026-12-11", 4000, None),  # vencido
])
def test_prazo_ate_dia_10(today, blocking, grace):
    accs = [{"month": "2026-11", "charged_cents": 5000, "paid_cents": 1000}]
    st = ec.credit_status(accs, today, 10)
    assert st["blocking_cents"] == blocking
    assert (st["grace"] or {}).get("amount_cents") == grace


def test_dois_meses_atras_sempre_vencido_e_janeiro_olha_dezembro():
    accs = [{"month": "2026-10", "charged_cents": 2000, "paid_cents": 0},
            {"month": "2026-11", "charged_cents": 3000, "paid_cents": 0}]
    st = ec.credit_status(accs, "2026-12-02", 10)
    assert st["blocking_cents"] == 2000 and st["blocking_months"] == ["2026-10"]
    assert st["grace"]["month"] == "2026-11"
    assert ec.previous_month("2027-01") == "2026-12"
    assert ec.grace_message(st["grace"]) == "saldo de novembro/2026 em aberto: R$ 30,00, quitar até dia 10"


def test_brl():
    assert ec.brl(123456) == "R$ 1.234,56" and ec.brl(5) == "R$ 0,05"


# ---------- saldo e mês do dia de operação ----------

def test_consumo_desconta_do_limite_e_nao_e_venda(db):
    status, data = buy(CAIXA, [("p-lanche", 2)])
    assert status == 200, data
    acc = account(db, "2026-12")
    assert acc["charged_cents"] == 6000 and acc["transactions"][0]["business_date"] == "2026-12-05"
    emp = overview(CAIXA)
    assert (emp["limit"], emp["used"], emp["available"], emp["outstanding_total"]) == (100, 60, 40, 60)
    # Não é venda: nada em pedidos, pagamentos nem caixa.
    assert not db.orders.docs and not db.payments.docs and not db.cash_movements.docs


def test_madrugada_do_dia_1_conta_no_mes_anterior(db, monkeypatch):
    set_clock(monkeypatch, 2026, 12, 1, 1, 30)  # 01:30 do dia 1º: ainda é 30/11
    assert buy(CAIXA, [("p-suco", 1)])[0] == 200
    assert account(db, "2026-11")["charged_cents"] == 1000
    set_clock(monkeypatch, 2026, 12, 1, 5, 0)
    assert buy(CAIXA, [("p-suco", 1)])[0] == 200
    assert account(db, "2026-12")["charged_cents"] == 1000


def test_virada_configurada_em_outra_hora(db, monkeypatch):
    db.settings.docs.append({"_id": "operations", "business_day_start_hour": 2})
    set_clock(monkeypatch, 2026, 12, 1, 3, 0)  # depois da virada das 02:00
    assert buy(CAIXA, [("p-suco", 1)])[0] == 200
    assert account(db, "2026-12")["charged_cents"] == 1000


# ---------- bloqueio por limite ----------

def test_bloqueio_por_limite_com_valores_na_mensagem(db):
    buy(CAIXA, [("p-lanche", 3)])  # 90 de 100
    status, data = buy(CAIXA, [("p-lanche", 1)])
    assert status == 409
    d = data["detail"]
    assert d["code"] == "limit" and d["can_exception"] is True
    assert d["message"] == ("Limite de R$ 100,00 atingido: usado R$ 90,00, "
                            "disponível R$ 10,00, este consumo R$ 30,00")
    assert (d["available"], d["attempt"], d["exception_room"]) == (10, 30, 60)
    assert account(db, "2026-12")["charged_cents"] == 9000


def test_inativo_bloqueia_sem_excecao(db):
    db.employee_credit_employees.docs[0]["active"] = False
    status, data = buy(ADMIN, [("p-suco", 1)], exception={"reason": "teste"})
    assert status == 409 and data["detail"]["code"] == "inactive"


# ---------- prazo do mês anterior ----------

def test_saldo_do_mes_anterior_no_prazo_so_avisa(db, monkeypatch):
    old_month(db, "2026-11", 4000)
    set_clock(monkeypatch, 2026, 12, 10, 22, 0)
    status, data = buy(CAIXA, [("p-suco", 1)])
    assert status == 200
    assert data["grace"] == "saldo de novembro/2026 em aberto: R$ 40,00, quitar até dia 10"
    emp = overview(CAIXA)
    assert emp["grace"]["message"] == data["grace"] and emp["blocked"] is False


def test_saldo_vencido_bloqueia_a_partir_do_dia_11(db, monkeypatch):
    old_month(db, "2026-11", 4000)
    set_clock(monkeypatch, 2026, 12, 11, 12, 0)
    status, data = buy(CAIXA, [("p-suco", 1)])
    assert status == 409 and data["detail"]["code"] == "overdue"
    assert data["detail"]["message"] == ("Bloqueado: saldo de novembro/2026 em aberto: R$ 40,00 "
                                         "(o prazo para quitar era dia 10)")
    emp = overview(CAIXA)
    assert emp["blocked"] is True and emp["available"] == 0 and emp["overdue"] == 40


def test_dia_do_prazo_configuravel(db, monkeypatch):
    old_month(db, "2026-11", 4000)
    assert call("PUT", "/api/employee-credit/settings", token_for(ADMIN["id"]),
                {"settle_day": 15, "exception_cap": 50})[0] == 200
    set_clock(monkeypatch, 2026, 12, 11, 12, 0)
    assert buy(CAIXA, [("p-suco", 1)])[0] == 200
    set_clock(monkeypatch, 2026, 12, 16, 12, 0)
    assert buy(CAIXA, [("p-suco", 1)])[0] == 409


# ---------- exceção ----------

def test_caixa_libera_excecao_com_senha_do_admin(db):
    buy(CAIXA, [("p-lanche", 3)])
    exc = {"reason": "Dobra no feriado", "admin_email": "admin@x", "admin_password": PASSWORD}
    status, data = buy(CAIXA, [("p-lanche", 1)], exception=exc)
    assert status == 200, data
    tx = data["transaction"]
    assert tx["exception"]["authorized_by"] == "Admin"
    assert tx["exception"]["reason"] == "Dobra no feriado"
    assert tx["exception"]["over_limit"] == 20
    assert account(db, "2026-12")["charged_cents"] == 12000


def test_excecao_exige_motivo_e_senha_certa(db):
    buy(CAIXA, [("p-lanche", 3)])
    assert buy(CAIXA, [("p-lanche", 1)], exception={"reason": "", "admin_email": "admin@x",
                                                    "admin_password": PASSWORD})[0] == 422
    assert buy(CAIXA, [("p-lanche", 1)], exception={"reason": "Motivo ok"})[0] == 403
    assert buy(CAIXA, [("p-lanche", 1)], exception={"reason": "Motivo ok", "admin_email": "admin@x",
                                                    "admin_password": "errada"})[0] == 403
    # Senha de um caixa não vale como admin.
    assert buy(CAIXA, [("p-lanche", 1)], exception={"reason": "Motivo ok", "admin_email": "caixa@x",
                                                    "admin_password": PASSWORD})[0] == 403
    assert account(db, "2026-12")["charged_cents"] == 9000


def test_admin_logado_libera_direto(db):
    buy(ADMIN, [("p-lanche", 3)])
    status, data = buy(ADMIN, [("p-lanche", 1)], exception={"reason": "Liberado na hora"})
    assert status == 200 and data["transaction"]["exception"]["authorized_by"] == "Admin"


def test_teto_da_excecao_50_acima_do_limite(db):
    buy(ADMIN, [("p-lanche", 3)])  # 90
    ok = {"reason": "Teto"}
    assert buy(ADMIN, [("p-lanche", 2)], exception=ok)[0] == 200  # 150 = limite + 50
    status, data = buy(ADMIN, [("p-suco", 1)], exception=ok)       # 160: passa do teto
    assert status == 409 and data["detail"]["code"] == "exception_cap"
    assert "só aumentando o limite no cadastro" in data["detail"]["message"]
    assert data["detail"]["can_exception"] is False
    assert account(db, "2026-12")["charged_cents"] == 15000


def test_teto_configuravel(db):
    call("PUT", "/api/employee-credit/settings", token_for(ADMIN["id"]), {"settle_day": 10, "exception_cap": 0})
    buy(ADMIN, [("p-lanche", 3)])
    status, data = buy(ADMIN, [("p-lanche", 1)], exception={"reason": "Sem teto"})
    assert status == 409 and data["detail"]["code"] == "exception_cap"


def test_excecao_libera_saldo_vencido(db, monkeypatch):
    old_month(db, "2026-11", 4000)
    set_clock(monkeypatch, 2026, 12, 12, 12, 0)
    status, data = buy(ADMIN, [("p-suco", 1)], exception={"reason": "Acerto combinado"})
    assert status == 200 and data["transaction"]["exception"]["overdue_bypassed"] == 40


# ---------- quitação ----------

def test_dinheiro_exige_caixa_aberto(db):
    old_month(db, "2026-11", 4000)
    status, data = settle(CAIXA, 10, "cash")
    assert status == 409 and "Abra o caixa" in data["detail"]
    assert account(db, "2026-11")["paid_cents"] == 0


def test_quita_mais_antigo_primeiro_parcial_e_entra_no_caixa(db):
    open_register(db)
    old_month(db, "2026-10", 2000)
    old_month(db, "2026-11", 4000)
    status, data = settle(CAIXA, 35, "cash", note="Pagou no balcão")
    assert status == 200, data
    assert account(db, "2026-10")["paid_cents"] == 2000  # quitado inteiro
    assert account(db, "2026-11")["paid_cents"] == 1500  # parcial
    assert [a["amount"] for a in data["settlement"]["allocations"]] == [20, 15]
    reg = db.cash_registers.docs[0]
    assert reg["employee_receipts_cash_cents"] == 3500
    mov = db.cash_movements.docs[0]
    assert (mov["type"], mov["method"], mov["amount"]) == ("employee_receipt", "cash", 35)
    assert not db.payments.docs and not db.orders.docs  # não é venda
    assert overview(CAIXA)["outstanding_total"] == 25


def test_quitacao_nao_registra_duas_vezes(db):
    open_register(db)
    old_month(db, "2026-11", 4000)
    assert settle(CAIXA, 10, "pix", request_id="mesmo-pedido-0001")[0] == 200
    status, data = settle(CAIXA, 10, "pix", request_id="mesmo-pedido-0001")
    assert status == 200 and data["already_recorded"] is True
    assert account(db, "2026-11")["paid_cents"] == 1000
    assert db.cash_registers.docs[0]["employee_receipts_pix_cents"] == 1000
    assert len(db.cash_movements.docs) == 1


def test_pix_e_cartao_no_caixa_por_forma(db):
    open_register(db)
    old_month(db, "2026-11", 4000)
    assert settle(CAIXA, 10, "pix")[0] == 200
    assert settle(ADMIN, 5, "card")[0] == 200
    reg = db.cash_registers.docs[0]
    assert reg["employee_receipts_pix_cents"] == 1000 and reg["employee_receipts_card_cents"] == 500
    assert "employee_receipts_cash_cents" not in reg


def test_desconto_em_folha_so_admin_e_fora_do_caixa(db):
    open_register(db)
    old_month(db, "2026-11", 4000)
    assert settle(CAIXA, 40, "payroll")[0] == 403
    status, data = settle(ADMIN, 40, "payroll", note="Folha de dezembro")
    assert status == 200, data
    assert account(db, "2026-11")["paid_cents"] == 4000
    assert not db.cash_movements.docs
    assert not any(k.startswith("employee_receipts") for k in db.cash_registers.docs[0])


def test_folha_nao_precisa_de_caixa_aberto(db):
    old_month(db, "2026-11", 4000)
    assert settle(ADMIN, 40, "payroll")[0] == 200


def test_quitacao_maior_que_o_saldo(db):
    open_register(db)
    old_month(db, "2026-11", 4000)
    status, data = settle(CAIXA, 41, "cash")
    assert status == 409 and "R$ 40,00" in data["detail"]
    assert not db.employee_credit_settlements.docs


def test_quitar_libera_o_bloqueio(db, monkeypatch):
    open_register(db)
    old_month(db, "2026-11", 4000)
    set_clock(monkeypatch, 2026, 12, 11, 12, 0)
    assert buy(CAIXA, [("p-suco", 1)])[0] == 409
    assert settle(CAIXA, 40, "cash")[0] == 200
    assert buy(CAIXA, [("p-suco", 1)])[0] == 200


def test_garcom_nao_quita_nem_consulta(db):
    assert settle(GARCOM, 10, "cash")[0] == 403
    assert call("GET", "/api/employee-credit/overview", token_for(GARCOM["id"]))[0] == 403


# ---------- fechamento do caixa ----------

def test_fechamento_mostra_recebimentos_separados(db):
    open_register(db)
    old_month(db, "2026-11", 9000)
    settle(CAIXA, 30, "cash")
    settle(CAIXA, 20, "pix")
    settle(CAIXA, 10, "card")
    status, report = call("GET", "/api/cash-register/preview", token_for(CAIXA["id"]))
    assert status == 200, report
    assert report["employee_receipts"] == {"cash": 30, "pix": 20, "card": 10, "total": 60}
    assert report["expected_cash"] == 130  # fundo 100 + dinheiro 30; Pix e cartão fora da gaveta
    assert report["total_sales"] == 0
    assert all(v == 0 for v in report["payment_methods"].values())


# ---------- extrato ----------

def test_extrato_por_periodo_com_saldo_corrido(db, monkeypatch):
    open_register(db)
    old_month(db, "2026-11", 4000)  # lançamento em 15/11
    set_clock(monkeypatch, 2026, 12, 3, 20, 0)
    buy(CAIXA, [("p-suco", 2)])      # +20 em 03/12
    set_clock(monkeypatch, 2026, 12, 5, 20, 0)
    settle(CAIXA, 50, "cash")       # -50 em 05/12 (quita 40 de nov + 10 de dez)
    status, data = call("GET", "/api/employee-credit/employees/emp-1/statement?start=2026-12-01&end=2026-12-31",
                        token_for(CAIXA["id"]))
    assert status == 200, data
    assert data["opening_balance"] == 40 and data["closing_balance"] == 10
    rows = data["transactions"]
    assert [(r["type"], r["delta"], r["balance"]) for r in rows] == [
        ("purchase", 20, 60), ("settlement", -40, 20), ("settlement", -10, 10)]
    assert rows[1]["method_label"] == "Dinheiro"
    assert data["totals"]["consumed"] == 20 and data["totals"]["settled"]["cash"] == 50
    # Novembro sozinho
    _, nov = call("GET", "/api/employee-credit/employees/emp-1/statement?start=2026-11-01&end=2026-11-30",
                  token_for(ADMIN["id"]))
    assert nov["opening_balance"] == 0 and nov["closing_balance"] == 40 and len(nov["transactions"]) == 1


def test_extrato_datas_invalidas(db):
    assert call("GET", "/api/employee-credit/employees/emp-1/statement?start=2026-13-01",
                token_for(ADMIN["id"]))[0] == 422
    assert call("GET", "/api/employee-credit/employees/emp-1/statement?start=2026-12-10&end=2026-12-01",
                token_for(ADMIN["id"]))[0] == 422


def test_visao_geral_totais_do_periodo(db):
    buy(CAIXA, [("p-lanche", 1)])
    emp = overview(CAIXA, "?start=2026-12-01&end=2026-12-31")
    assert emp["period"]["consumed"] == 30 and emp["period"]["settled_total"] == 0


# ---------- permissões e estorno ----------

def test_caixa_nao_edita_cadastro_nem_estorna(db):
    _, data = buy(CAIXA, [("p-suco", 1)])
    t = token_for(CAIXA["id"])
    assert call("PUT", "/api/employee-credit/employees/emp-1", t, {"monthly_limit": 500})[0] == 403
    assert call("POST", "/api/employee-credit/employees", t, {"name": "Novo", "monthly_limit": 10})[0] == 403
    assert call("PUT", "/api/employee-credit/settings", t, {"settle_day": 20, "exception_cap": 999})[0] == 403
    assert call("POST", "/api/employee-credit/employees/emp-1/void-purchase", t,
                {"request_id": rid(), "purchase_id": data["transaction"]["id"], "note": "erro de lançamento"})[0] == 403
    assert call("GET", "/api/employee-credit/settings", t)[0] == 200


def test_admin_estorna_uma_vez(db):
    _, data = buy(CAIXA, [("p-lanche", 1)])
    body = {"request_id": rid(), "purchase_id": data["transaction"]["id"], "note": "lançado errado"}
    assert call("POST", "/api/employee-credit/employees/emp-1/void-purchase", token_for(ADMIN["id"]), body)[0] == 200
    assert account(db, "2026-12")["charged_cents"] == 0
    body["request_id"] = rid()
    status, again = call("POST", "/api/employee-credit/employees/emp-1/void-purchase", token_for(ADMIN["id"]), body)
    assert status == 200 and again["already_recorded"] is True
    assert account(db, "2026-12")["charged_cents"] == 0


def test_caixa_estorna_consumo_com_o_pin(db):
    next(u for u in db.users.docs if u["id"] == ADMIN["id"])["pin_hash"] = pin_hash()
    _, data = buy(CAIXA, [("p-lanche", 1)])
    url = "/api/employee-credit/employees/emp-1/void-purchase"
    body = {"request_id": rid(), "purchase_id": data["transaction"]["id"], "note": "lançado errado"}
    assert call("POST", url, token_for(CAIXA["id"]), {**body, "pin": "9999"})[0] == 403
    assert account(db, "2026-12")["charged_cents"] > 0
    assert call("POST", url, token_for(CAIXA["id"]), {**body, **COM_PIN})[0] == 200
    estorno = account(db, "2026-12")["transactions"][-1]
    assert estorno["authorized_by_id"] == ADMIN["id"] and estorno["created_by"] == CAIXA["name"]
    assert account(db, "2026-12")["charged_cents"] == 0


def test_consumo_repetido_nao_lanca_duas_vezes(db):
    body = {"employee_id": "emp-1", "request_id": "mesmo-consumo-01", "items": [{"product_id": "p-suco", "quantity": 1}]}
    call("POST", "/api/employee-credit/purchases", token_for(CAIXA["id"]), body)
    status, data = call("POST", "/api/employee-credit/purchases", token_for(CAIXA["id"]), body)
    assert status == 200 and data["already_recorded"] is True
    assert account(db, "2026-12")["charged_cents"] == 1000


def test_lancamentos_antigos_sem_business_date(db):
    # Lançamento gravado antes desta versão: às 02:00 de 01/12 (SP) conta em 30/11.
    assert ec.tx_business_date({"at": "2026-12-01T05:00:00+00:00"}, 5) == "2026-11-30"
