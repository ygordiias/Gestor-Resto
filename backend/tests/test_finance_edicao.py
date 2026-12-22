"""Financeiro: edição, bloqueio de pago, exclusão lógica, reabertura, folha em aberto e auditoria.

Teste OFFLINE. Rodar: cd backend && python -m pytest tests/test_finance_edicao.py
"""
from datetime import timedelta

import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

import finance_calc as fc

ROLES = ["superadmin", "admin", "waiter", "cashier", "kitchen", "bar"]
USERS = {r: {"id": f"u-{r}", "name": r, "email": f"{r}@x", "role": r, "is_active": True} for r in ROLES}
EXPENSE = {"descricao": "Conta de luz", "categoria": "energia", "fornecedor": "CPFL", "valor": 432.10,
           "data_vencimento": "2026-12-15"}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs.extend(dict(u) for u in USERS.values())
    monkeypatch.setattr(server, "db", fake)
    return fake


def tok(role="superadmin"):  # PR 3: Financeiro só com o superadmin
    return token_for(USERS[role]["id"])


def new_expense(**kw):
    status, body = call("POST", "/api/finance/expenses", token=tok(), body={**EXPENSE, **kw})
    assert status == 200, body
    return body


def audit_of(db, entity_id):
    return [a for a in db.finance_audit.docs if a["entidade_id"] == entity_id]


# ------------------------------------------------------------------ permissões
@pytest.mark.parametrize("role", ["admin", "waiter", "cashier", "kitchen", "bar"])  # PR 3: gerente (admin) não vê o Financeiro
@pytest.mark.parametrize("method,path,body", [
    ("PATCH", "/api/finance/expenses/x", {"valor": 1}),
    ("POST", "/api/finance/expenses/x/cancel", {"motivo": "teste errado"}),
    ("POST", "/api/finance/expenses/x/reopen", {"motivo": "teste errado"}),
    ("PUT", "/api/finance/payroll/profiles/x", {"nome": "Ana", "tipo": "mensal", "valor": 1}),
    ("POST", "/api/finance/payroll/profiles/x/deactivate", {"motivo": "saiu da casa"}),
    ("POST", "/api/finance/payroll/profiles/x/activate", None),
    ("GET", "/api/finance/payroll/profiles/x/open-entries", None),
    ("PATCH", "/api/finance/receivables/x", {"valor": 1}),
    ("GET", "/api/finance/audit", None),
])
def test_only_admin_edits(db, role, method, path, body):
    assert call(method, path, token=tok(role), body=body)[0] == 403


def test_superadmin_edits(db):
    e = new_expense()
    status, body = call("PATCH", f"/api/finance/expenses/{e['id']}", token=tok("superadmin"), body={"valor": 500})
    assert status == 200 and body["valor"] == 500.0
    assert audit_of(db, e["id"])[0]["por"]["id"] == "u-superadmin"


# ------------------------------------------------------------------ edição de despesa
def test_edit_open_expense_records_audit(db):
    e = new_expense()
    status, body = call("PATCH", f"/api/finance/expenses/{e['id']}", token=tok(), body={
        "valor": 450, "data_vencimento": "2026-12-20", "categoria": "agua", "descricao": "Conta de água",
        "fornecedor": "SAAE", "numero_nota": "NF 77"})
    assert status == 200, body
    assert (body["valor"], body["data_vencimento"], body["categoria"], body["numero_nota"]) == (
        450.0, "2026-12-20", "agua", "NF 77")
    assert body["data_competencia"] == "2026-12-15"  # não enviada: fica como estava
    [a] = audit_of(db, e["id"])
    changes = {m["campo"]: (m["antes"], m["depois"]) for m in a["mudancas"]}
    assert changes["valor"] == (432.1, 450.0)
    assert changes["data_vencimento"] == ("2026-12-15", "2026-12-20")
    assert changes["fornecedor"] == ("CPFL", "SAAE")
    assert a["acao"] == "editar" and a["por"]["id"] == "u-superadmin" and a["em"]
    # Sem mudança: nada novo na auditoria.
    call("PATCH", f"/api/finance/expenses/{e['id']}", token=tok(), body={"valor": 450})
    assert len(audit_of(db, e["id"])) == 1


def test_edit_rejects_empty_required_fields(db):
    e = new_expense()
    assert call("PATCH", f"/api/finance/expenses/{e['id']}", token=tok(), body={"valor": None})[0] == 422
    assert call("PATCH", f"/api/finance/expenses/{e['id']}", token=tok(), body={"categoria": "x"})[0] == 422


def test_paid_expense_cannot_be_edited_or_cancelled(db):
    e = new_expense()
    call("POST", f"/api/finance/expenses/{e['id']}/pay", token=tok(), body={"data_pagamento": "2026-12-14"})
    status, body = call("PATCH", f"/api/finance/expenses/{e['id']}", token=tok(), body={"valor": 1})
    assert status == 409 and "reabra" in body["detail"]
    # O PUT antigo também não edita pago.
    assert call("PUT", f"/api/finance/expenses/{e['id']}", token=tok(), body={**EXPENSE, "valor": 1})[0] == 409
    assert call("POST", f"/api/finance/expenses/{e['id']}/cancel", token=tok(),
                body={"motivo": "foi engano"})[0] == 409
    assert db.expenses.docs[0]["valor_cents"] == 43210
    assert audit_of(db, e["id"]) == []


def test_reopen_paid_expense_requires_reason_and_keeps_history(db):
    e = new_expense()
    call("POST", f"/api/finance/expenses/{e['id']}/pay", token=tok(),
         body={"data_pagamento": "2026-12-14", "forma_pagamento": "pix"})
    assert call("POST", f"/api/finance/expenses/{e['id']}/reopen", token=tok(), body={})[0] == 422
    assert call("POST", f"/api/finance/expenses/{e['id']}/reopen", token=tok(), body={"motivo": "x"})[0] == 422
    status, body = call("POST", f"/api/finance/expenses/{e['id']}/reopen", token=tok(),
                        body={"motivo": "pix voltou"})
    assert status == 200 and body["status"] == "em_aberto"
    [estorno] = body["estornos"]
    assert estorno["data_pagamento"] == "2026-12-14" and estorno["forma_pagamento"] == "pix"
    assert estorno["motivo"] == "pix voltou" and estorno["estornado_por"]["id"] == "u-superadmin"
    [a] = audit_of(db, e["id"])
    assert a["acao"] == "reabrir" and a["motivo"] == "pix voltou"
    # Reaberto volta a ser editável; não pago não pode ser "reaberto".
    assert call("PATCH", f"/api/finance/expenses/{e['id']}", token=tok(), body={"valor": 400})[0] == 200
    assert call("POST", f"/api/finance/expenses/{e['id']}/reopen", token=tok(),
                body={"motivo": "de novo"})[0] == 409


# ------------------------------------------------------------------ exclusão lógica
def test_cancel_is_logical_with_reason_and_leaves_projection(db):
    e = new_expense(valor=600, data_vencimento=(fc.today_local() + timedelta(days=1)).isoformat())
    assert call("POST", f"/api/finance/expenses/{e['id']}/cancel", token=tok(), body={})[0] == 422
    status, body = call("POST", f"/api/finance/expenses/{e['id']}/cancel", token=tok(),
                        body={"motivo": "lançado em dobro"})
    assert status == 200 and body["status"] == "cancelada"
    assert body["cancelamento_motivo"] == "lançado em dobro"
    assert len(db.expenses.docs) == 1  # continua no banco
    assert call("POST", f"/api/finance/expenses/{e['id']}/cancel", token=tok(),
                body={"motivo": "lançado em dobro"})[0] == 409
    assert call("PATCH", f"/api/finance/expenses/{e['id']}", token=tok(), body={"valor": 1})[0] == 409
    _, aberto = call("GET", "/api/finance/expenses?status=em_aberto", token=tok())
    assert aberto["total"] == 0
    call("POST", "/api/finance/cash-balance", token=tok(), body={"saldo": 100})
    ate = (fc.today_local() + timedelta(days=3)).isoformat()
    _, proj = call("GET", f"/api/finance/reports/cash_projection?ate={ate}", token=tok())
    assert proj["primeiro_dia_negativo"] is None
    assert all(d["saidas"] == 0 for d in proj["serie"])
    [a] = audit_of(db, e["id"])
    assert a["acao"] == "cancelar" and a["motivo"] == "lançado em dobro"


# ------------------------------------------------------------------ folha
def _month(offset=0):
    d = fc.today_local().replace(day=1)
    for _ in range(offset):
        d = (d + timedelta(days=32)).replace(day=1)
    return d.strftime("%Y-%m")


def _profile(db, **kw):
    body = {"nome": "Ana", "tipo": "mensal", "valor": 2000, "dias_pagamento": [5], "vale": 800, "dia_vale": 20, **kw}
    status, p = call("POST", "/api/finance/payroll/profiles", token=tok(), body=body)
    assert status == 200, p
    return body, p


def _folha(db, pid, month):
    return sorted(((e["data_vencimento"], e.get("folha_tipo"), e["valor_cents"], bool(e.get("cancelada")),
                    bool(e.get("data_pagamento")))
                   for e in db.expenses.docs if e.get("payroll_profile_id") == pid
                   and e["data_vencimento"].startswith(month)))


def test_edit_salary_without_updating_open_entries(db):
    body, p = _profile(db)
    cur = _month()
    call("POST", f"/api/finance/generate-month?mes={cur}", token=tok())
    before = _folha(db, p["id"], cur)
    status, out = call("PUT", f"/api/finance/payroll/profiles/{p['id']}", token=tok(), body={**body, "valor": 2500})
    assert status == 200 and out["valor"] == 2500.0 and out["recalculo"] is None
    assert _folha(db, p["id"], cur) == before
    [a] = audit_of(db, p["id"])
    assert {"campo": "valor", "antes": 2000.0, "depois": 2500.0} in a["mudancas"]


def test_edit_salary_updates_open_entries_but_never_paid(db):
    body, p = _profile(db)
    cur, nxt = _month(), _month(1)
    for m in (cur, nxt):
        call("POST", f"/api/finance/generate-month?mes={m}", token=tok())
    # O vale do mês atual já foi pago.
    vale = next(e for e in db.expenses.docs if e.get("folha_tipo") == "vale" and e["data_vencimento"].startswith(cur))
    call("POST", f"/api/finance/expenses/{vale['id']}/pay", token=tok(), body={"data_pagamento": vale["data_vencimento"]})
    _, info = call("GET", f"/api/finance/payroll/profiles/{p['id']}/open-entries", token=tok())
    assert info["quantidade"] == 3 and info["meses"] == [cur, nxt]

    status, out = call("PUT", f"/api/finance/payroll/profiles/{p['id']}", token=tok(),
                       body={**body, "valor": 2500, "atualizar_contas_em_aberto": True})
    assert status == 200, out
    assert out["recalculo"]["atualizadas"] == 2  # salário do mês atual e do próximo
    cur_rows = _folha(db, p["id"], cur)
    assert (f"{cur}-20", "vale", 80000, False, True) in cur_rows        # pago: intocado
    assert (f"{cur}-05", "salario", 170000, False, False) in cur_rows   # 2500 - 800
    assert (f"{nxt}-05", "salario", 170000, False, False) in _folha(db, p["id"], nxt)
    assert (f"{nxt}-20", "vale", 80000, False, False) in _folha(db, p["id"], nxt)
    salario = next(e for e in db.expenses.docs if e.get("folha_tipo") == "salario"
                   and e["data_vencimento"].startswith(cur))
    [a] = audit_of(db, salario["id"])
    assert a["mudancas"] == [{"campo": "valor", "antes": 1200.0, "depois": 1700.0}]
    assert a["origem"] == "recalculo_folha"


def test_changing_payment_day_cancels_and_recreates_only_in_months_without_paid(db):
    body, p = _profile(db)  # salário dia 5 (1200) + vale dia 20 (800)
    cur, nxt = _month(), _month(1)
    for m in (cur, nxt):
        call("POST", f"/api/finance/generate-month?mes={m}", token=tok())
    salario_cur = next(e for e in db.expenses.docs if e.get("folha_tipo") == "salario"
                       and e["data_vencimento"].startswith(cur))
    call("POST", f"/api/finance/expenses/{salario_cur['id']}/pay", token=tok(),
         body={"data_pagamento": salario_cur["data_vencimento"]})
    status, out = call("PUT", f"/api/finance/payroll/profiles/{p['id']}", token=tok(),
                       body={**body, "dias_pagamento": [10], "atualizar_contas_em_aberto": True})
    assert status == 200, out
    # Mês atual tem conta paga: o salário do dia 10 NÃO é criado (evita pagar duas vezes), com aviso.
    assert _folha(db, p["id"], cur) == [(f"{cur}-05", "salario", 120000, False, True),
                                        (f"{cur}-20", "vale", 80000, False, False)]
    assert any("não criada" in a for a in out["recalculo"]["avisos"])
    # Próximo mês, sem nada pago: dia 5 cancelado e dia 10 criado.
    assert _folha(db, p["id"], nxt) == [(f"{nxt}-05", "salario", 120000, True, False),
                                        (f"{nxt}-10", "salario", 120000, False, False),
                                        (f"{nxt}-20", "vale", 80000, False, False)]
    assert out["recalculo"]["canceladas"] == 1 and out["recalculo"]["criadas"] == 1


def test_deactivate_keeps_profile_and_optionally_cancels_open_entries(db):
    body, p = _profile(db)
    cur = _month()
    call("POST", f"/api/finance/generate-month?mes={cur}", token=tok())
    assert call("POST", f"/api/finance/payroll/profiles/{p['id']}/deactivate", token=tok(), body={})[0] == 422
    status, out = call("POST", f"/api/finance/payroll/profiles/{p['id']}/deactivate", token=tok(),
                       body={"motivo": "pediu demissão", "cancelar_contas_em_aberto": True})
    assert status == 200 and out["ativo"] is False and out["recalculo"]["canceladas"] == 2
    assert len(db.payroll_profiles.docs) == 1  # não apagou
    assert all(c[3] for c in _folha(db, p["id"], cur))
    # Inativo não entra na geração do mês seguinte.
    _, g = call("POST", f"/api/finance/generate-month?mes={_month(1)}", token=tok())
    assert g["criados"]["folha"] == 0
    # Reativar devolve as contas canceladas pela desativação.
    status, out = call("POST", f"/api/finance/payroll/profiles/{p['id']}/activate", token=tok())
    assert status == 200 and out["ativo"] is True and out["recalculo"]["reativadas"] == 2
    assert not any(c[3] for c in _folha(db, p["id"], cur))
    acoes = [a["acao"] for a in audit_of(db, p["id"])]
    assert acoes == ["desativar", "reativar"]


def test_manual_cancel_is_not_undone_by_recalc(db):
    body, p = _profile(db, vale=0, dia_vale=None)
    cur = _month()
    call("POST", f"/api/finance/generate-month?mes={cur}", token=tok())
    e = next(x for x in db.expenses.docs if x.get("payroll_profile_id") == p["id"])
    call("POST", f"/api/finance/expenses/{e['id']}/cancel", token=tok(), body={"motivo": "acerto em dinheiro"})
    call("PUT", f"/api/finance/payroll/profiles/{p['id']}", token=tok(),
         body={**body, "valor": 2500, "atualizar_contas_em_aberto": True})
    assert _folha(db, p["id"], cur) == [(f"{cur}-05", "salario", 200000, True, False)]


def test_profile_update_cannot_toggle_active(db):
    body, p = _profile(db)
    call("PUT", f"/api/finance/payroll/profiles/{p['id']}", token=tok(), body={**body, "ativo": False})
    assert db.payroll_profiles.docs[0]["ativo"] is True


# ------------------------------------------------------------------ recebíveis
def _ifood_receivable(db):
    db.orders.docs.append({"id": "if1", "is_closed": True, "closed_at": "2026-12-01T15:00:00+00:00",
                           "status": "delivered", "source": "online", "platform": "ifood", "total": 100,
                           "settlement_status": "pending_platform", "items": []})
    call("PUT", "/api/finance/settings", token=tok(),
         body={"taxa_plataforma_pct": {"ifood": 12, "99food": 10},
               "prazo_repasse_dias": {"ifood": 30, "99food": 7, "mercado_pago": 1, "outros": 7}})
    call("POST", "/api/finance/receivables/sync", token=tok())
    return db.receivables.docs[0]["id"]


def test_edit_receivable_before_settlement(db):
    rid = _ifood_receivable(db)
    status, r = call("PATCH", f"/api/finance/receivables/{rid}", token=tok(),
                     body={"data_prevista": "2027-01-05", "taxa_pct": 15})
    assert status == 200, r
    assert r["data_prevista"] == "2027-01-05" and r["valor_liquido_estimado"] == 85.0 and r["taxa_pct"] == 15
    _, s = call("GET", "/api/finance/reports/sales_summary?inicio=2026-12-01&fim=2026-12-01", token=tok())
    assert s["por_canal"]["ifood"]["taxa_plataforma"] == 15.0  # taxa editada vale no relatório
    status, r = call("PATCH", f"/api/finance/receivables/{rid}", token=tok(), body={"valor": 120})
    assert r["valor"] == 120.0 and r["valor_liquido_estimado"] == 102.0  # mantém os 15%
    [a1, a2] = sorted(audit_of(db, rid), key=lambda a: a["em"])
    assert {"campo": "data_prevista", "antes": "2026-12-31", "depois": "2027-01-05"} in a1["mudancas"]
    assert {"campo": "taxa_pct", "antes": 12.0, "depois": 15.0} in a1["mudancas"]


def test_settled_receivable_cannot_be_edited(db):
    rid = _ifood_receivable(db)
    call("POST", f"/api/finance/receivables/{rid}/receive", token=tok(),
         body={"valor_recebido": 85, "data_recebida": "2026-12-31"})
    assert call("PATCH", f"/api/finance/receivables/{rid}", token=tok(), body={"valor": 1})[0] == 409
    assert call("PATCH", f"/api/finance/receivables/{rid}", token=tok(), body={"valor": None})[0] == 409
    assert audit_of(db, rid) == []


# ------------------------------------------------------------------ histórico
def test_audit_is_append_only_and_listed(db):
    e = new_expense()
    for v in (450, 460, 470):
        call("PATCH", f"/api/finance/expenses/{e['id']}", token=tok(), body={"valor": v})
    status, body = call("GET", f"/api/finance/audit?entidade=expense&entidade_id={e['id']}", token=tok())
    assert status == 200 and body["total"] == 3
    trail = sorted((m["antes"], m["depois"]) for a in body["items"] for m in a["mudancas"])
    assert trail == [(432.1, 450.0), (450.0, 460.0), (460.0, 470.0)]
