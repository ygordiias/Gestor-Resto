"""Relatório de consumo de funcionários (employee_credit_report.py) e a planilha .xlsx.

Teste OFFLINE (banco falso em memória).
Rodar: cd backend && python -m pytest tests/test_relatorio_consumo.py
"""
import io
from datetime import datetime

import pytest
from openpyxl import load_workbook

import employee_credit_report as report
from _offline_app import call, server, token_for
from test_consumo_funcionarios import (ADMIN, CAIXA, GARCOM, buy, db, old_month, open_register,  # noqa: F401
                                       rid, set_clock, settle)

PERIODO = "?start=2026-12-01&end=2026-12-31"


def ver(query=PERIODO, user=ADMIN):
    status, data = call("GET", f"/api/employee-credit/report{query}", token_for(user["id"]))
    assert status == 200, data
    return data


def estornar(purchase_id, employee_id="emp-1"):
    status, data = call("POST", f"/api/employee-credit/employees/{employee_id}/void-purchase", token_for(ADMIN["id"]),
                        {"request_id": rid("void"), "purchase_id": purchase_id, "note": "lançado errado"})
    assert status == 200, data


def comprar(user, itens, **extra):
    status, data = buy(user, itens, **extra)
    assert status == 200, data
    return data["transaction"]


def segundo_funcionario(db):
    db.employee_credit_employees.docs.append(
        {"id": "emp-2", "name": "Bruno", "active": True, "monthly_limit_cents": 20000, "discount_pct": 10})


def test_uma_linha_por_item_com_desconto_e_lancamento(db):
    segundo_funcionario(db)
    tx = comprar(CAIXA, [("p-lanche", 2), ("p-suco", 1)], employee_id="emp-2")
    linhas = {r["item"]: r for r in ver()["rows"]}
    lanche = linhas["Lanche"]
    assert (lanche["employee"], lanche["quantity"], lanche["unit_price"], lanche["discount_pct"], lanche["total"],
            lanche["created_by"], lanche["at"], lanche["voided"]) == \
        ("Bruno", 2, 30.0, 10, 54.0, "Caixa", tx["at"], False)
    assert linhas["Suco"]["total"] == 9.0
    assert linhas["Suco"]["launch"] == lanche["launch"] == tx["id"][-6:]


def test_dia_de_operacao_vira_as_5_mas_a_hora_e_a_real(db, monkeypatch):
    db.employee_credit_accounts.docs.append({
        "employee_id": "emp-1", "month": "2026-12", "limit_cents": 10000, "charged_cents": 4000, "paid_cents": 0,
        "transactions": [
            # 01:00 e 05:00 do dia 6 em São Paulo; o primeiro não tem business_date (lançamento antigo).
            {"id": "a", "type": "purchase", "amount": 10.0, "at": "2026-12-06T04:00:00+00:00",
             "items": [{"product_id": "p-suco", "product_name": "Suco", "quantity": 1, "unit_price": 10.0, "line_total": 10.0}]},
            {"id": "b", "type": "purchase", "amount": 30.0, "at": "2026-12-06T08:00:00+00:00",
             "items": [{"product_id": "p-lanche", "product_name": "Lanche", "quantity": 1, "unit_price": 30.0, "line_total": 30.0}]}]})
    dia5 = ver("?start=2026-12-05&end=2026-12-05")
    assert [(r["item"], r["business_date"], r["at"]) for r in dia5["rows"]] == \
        [("Suco", "2026-12-05", "2026-12-06T04:00:00+00:00")]
    assert [r["item"] for r in ver("?start=2026-12-06&end=2026-12-06")["rows"]] == ["Lanche"]


def test_estorno_marcado_e_fora_de_todos_os_totais(db, monkeypatch):
    comprar(CAIXA, [("p-suco", 1)])
    errado = comprar(CAIXA, [("p-lanche", 1)])
    set_clock(monkeypatch, 2026, 12, 7, 20, 0)
    estornar(errado["id"])
    # O estorno foi no dia 7: mesmo olhando só o dia 5, o consumo já sai dos totais.
    r = ver("?start=2026-12-05&end=2026-12-05")
    lanche = next(x for x in r["rows"] if x["item"] == "Lanche")
    assert lanche["voided"] and lanche["voided_by"] == "Admin" and lanche["void_note"] == "lançado errado"
    assert r["totals"] == {"consumed": 10.0, "paid": 0, "balance": 10.0, "voided": 30.0}
    assert [p["item"] for p in r["by_item"]] == ["Suco"]
    assert r["by_employee"][0]["consumed"] == 10.0
    # No dia do estorno não há consumo: nada negativo.
    assert ver("?start=2026-12-07&end=2026-12-07")["totals"]["consumed"] == 0


def test_consumido_e_pago_no_periodo_e_saldo_de_hoje(db):
    old_month(db, "2026-11", charged=5000, paid=2000)
    open_register(db)
    comprar(CAIXA, [("p-lanche", 1)])
    assert settle(CAIXA, 15, "cash")[0] == 200
    assert settle(ADMIN, 5, "payroll")[0] == 200
    joana = ver()["by_employee"]
    assert joana == [{"employee_id": "emp-1", "employee": "Joana", "consumed": 30.0, "paid": 20.0, "balance": 40.0}]
    # Período antigo: consumo de novembro, sem pagamento nele, e o MESMO saldo de hoje.
    nov = ver("?start=2026-11-01&end=2026-11-30")
    assert nov["totals"] == {"consumed": 50.0, "paid": 0, "balance": 40.0, "voided": 0}
    assert nov["rows"][0]["item"] == report.NO_ITEMS


def test_filtro_por_funcionario(db):
    segundo_funcionario(db)
    comprar(CAIXA, [("p-lanche", 1)])
    comprar(CAIXA, [("p-suco", 3)], employee_id="emp-2")
    todos = ver()
    assert [p["employee"] for p in todos["by_employee"]] == ["Bruno", "Joana"]
    assert todos["totals"]["consumed"] == 57.0
    um = ver(PERIODO + "&employee_id=emp-2")
    assert {r["employee"] for r in um["rows"]} == {"Bruno"}
    assert um["totals"] == {"consumed": 27.0, "paid": 0, "balance": 27.0, "voided": 0}
    assert [p["item"] for p in um["by_item"]] == ["Suco"]


def test_itens_mais_consumidos_primeiro(db):
    segundo_funcionario(db)
    comprar(CAIXA, [("p-suco", 1), ("p-lanche", 1)])
    comprar(CAIXA, [("p-suco", 2)], employee_id="emp-2")
    assert ver()["by_item"] == [
        {"item": "Suco", "quantity": 3, "launches": 2, "total": 28.0},
        {"item": "Lanche", "quantity": 1, "launches": 1, "total": 30.0}]


def test_sem_datas_usa_o_mes_ate_hoje_e_recusa_periodo_invalido(db):
    r = ver("")
    assert (r["start"], r["end"], r["today"], r["rows"], r["by_employee"]) == ("2026-12-01", "2026-12-05", "2026-12-05", [], [])
    for query, esperado in (("?start=2026-12-05&end=2026-12-01", 422), ("?start=05/12/2026", 422), ("?employee_id=nada", 404)):
        assert call("GET", f"/api/employee-credit/report{query}", token_for(ADMIN["id"]))[0] == esperado


@pytest.mark.parametrize("rota", ["report", "report.xlsx"])
def test_so_admin_e_superadmin(db, rota):
    db.users.docs.append({**ADMIN, "id": "u-super", "email": "s@x", "role": "superadmin"})
    url = f"/api/employee-credit/{rota}"
    assert call("GET", url)[0] in (401, 403)
    for usuario in (CAIXA, GARCOM):
        assert call("GET", url, token_for(usuario["id"]))[0] == 403
    assert call("GET", url, token_for("u-super"))[0] == 200
    # PR 3: o gerente vê o relatório na tela, mas exportar (.xlsx) é só do superadmin.
    assert call("GET", url, token_for("u-admin"))[0] == (403 if rota == "report.xlsx" else 200)


def planilha(query=PERIODO):
    # PR 3: exportar (.xlsx) só com o superadmin.
    db = server.db
    if not any(u["id"] == "u-super" for u in db.users.docs):
        db.users.docs.append({**ADMIN, "id": "u-super", "email": "s@x", "role": "superadmin"})
    status, dados, cabecalhos = call("GET", f"/api/employee-credit/report.xlsx{query}", token_for("u-super"),
                                     with_headers=True, raw_body=True)
    assert status == 200
    assert "consumo-funcionarios-2026-12-01-a-2026-12-31.xlsx" in cabecalhos["content-disposition"]
    return load_workbook(io.BytesIO(dados))


def linhas(aba):
    return [list(r) for r in aba.iter_rows(values_only=True)]


def test_planilha_com_3_abas_e_os_mesmos_numeros_da_tela(db):
    open_register(db)
    comprar(CAIXA, [("p-suco", 2)])
    estornar(comprar(CAIXA, [("p-lanche", 1)])["id"])
    db.employee_credit_accounts.docs[0]["transactions"][0]["at"] = "2026-12-06T02:30:00+00:00"  # 23:30 do dia 5 aqui
    settle(CAIXA, 5, "pix")
    livro = planilha()
    assert livro.sheetnames == ["Detalhado", "Por funcionário", "Por item"]
    detalhado = linhas(livro["Detalhado"])
    assert detalhado[0] == ["Data e hora", "Funcionário", "Item", "Quantidade", "Valor unitário", "Desconto %", "Total",
                            "Quem lançou", "Lançamento", "Situação"]
    suco = next(r for r in detalhado if r[2] == "Suco")
    assert suco[:8] == [datetime(2026, 12, 5, 23, 30), "Joana", "Suco", 2, 10, 0, 20, "Caixa"] and suco[9] == "Válido"
    assert next(r for r in detalhado if r[2] == "Lanche")[9] == "Estornado"
    assert detalhado[-1][0] == "Total (sem estornos)" and detalhado[-1][6] == 20
    assert linhas(livro["Por funcionário"]) == [
        ["Funcionário", "Consumido no período", "Pago/descontado no período", "Saldo devedor em 05/12/2026"],
        ["Joana", 20, 5, 15], ["Total", 20, 5, 15]]
    assert linhas(livro["Por item"]) == [["Item", "Quantidade", "Lançamentos", "Total"], ["Suco", 2, 1, 20], ["Total", 2, None, 20]]


def test_planilha_nome_com_igual_nao_vira_formula(db):
    db.products.docs[0]["name"] = '=HYPERLINK("http://x","y")\x07'
    comprar(CAIXA, [("p-lanche", 1)])
    celula = planilha()["Detalhado"]["C2"]
    assert (celula.data_type, celula.value) == ("s", '=HYPERLINK("http://x","y")')


def test_planilha_vazia_abre(db):
    assert len(linhas(planilha()["Detalhado"])) == 2


def test_relatorio_nao_altera_o_banco(db):
    import copy
    comprar(CAIXA, [("p-lanche", 1)])
    antes = copy.deepcopy(db.employee_credit_accounts.docs)
    ver()
    planilha()
    assert db.employee_credit_accounts.docs == antes
