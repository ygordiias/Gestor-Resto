"""Relatório "Consumo de funcionários" (Relatórios; só admin e superadmin).

Só leitura, sobre o que employee_credit.py já grava. Regras:
- O período é por dia de operação (virada às 05:00), mas cada linha traz a data e a hora reais.
- Uma linha por item do lançamento; `launch` é o código curto dos itens lançados juntos.
- O unitário é o preço cheio; o total da linha já tem o desconto do funcionário.
- Consumo estornado aparece marcado e fica fora de todos os totais, seja qual for o dia do estorno.
- Consumido e pago são do período; o saldo devedor é o de hoje, somando todos os meses. O pagamento
  quita o mês mais antigo, por isso não existe "pago" por item.
"""
import io
import re
from datetime import datetime, timezone

import employee_credit as credit
import order_numbers

NO_ITEMS = "(sem itens detalhados)"


def launch_code(tx_id) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", str(tx_id or ""))[-6:].upper()


def _lines(tx):
    """Itens do lançamento; sem itens gravados, uma linha só com o valor total."""
    for item in tx.get("items") or []:
        yield (item.get("product_id") or item.get("product_name"), item.get("product_name") or NO_ITEMS,
               item.get("quantity") or 0, item.get("unit_price"), credit.cents(item.get("line_total", 0)))
    if not tx.get("items"):
        yield None, NO_ITEMS, None, None, credit.cents(tx.get("amount", 0))


def build(employees, accounts, start, end, start_hour, employee_id=None) -> dict:
    names = {e["id"]: e["name"] for e in employees}
    people = {}
    if employee_id:
        accounts = [a for a in accounts if a["employee_id"] == employee_id]
        people[employee_id] = {"consumed": 0, "paid": 0, "balance": 0}
    rows, products, voided_total = [], {}, 0
    for acc in accounts:
        emp_id = acc["employee_id"]
        person = people.setdefault(emp_id, {"consumed": 0, "paid": 0, "balance": 0})
        person["balance"] += credit.outstanding(acc)
        txs = acc.get("transactions", [])
        voids = {t.get("purchase_id"): t for t in txs if t.get("type") == "void"}
        for tx in txs:
            if not (start <= credit.tx_business_date(tx, start_hour) <= end):
                continue
            if tx.get("type") == "settlement":
                person["paid"] += credit.cents(tx.get("amount", 0))
                continue
            if tx.get("type") != "purchase":
                continue
            voided = tx.get("id") in voids or tx.get("id") in acc.get("voided_purchase_ids", [])
            void = voids.get(tx.get("id")) or {}
            launch = launch_code(tx.get("id"))
            for key, name, quantity, unit, total in _lines(tx):
                rows.append({
                    "at": tx.get("at"), "business_date": credit.tx_business_date(tx, start_hour),
                    "employee_id": emp_id, "employee": names.get(emp_id, "Funcionário sem cadastro"),
                    "item": name, "quantity": quantity, "unit_price": unit,
                    "discount_pct": tx.get("discount_pct") or 0, "total": credit.money(total),
                    "created_by": tx.get("created_by") or "", "launch": launch, "voided": voided,
                    "voided_at": void.get("at"), "voided_by": void.get("created_by"), "void_note": void.get("note"),
                })
                if voided:
                    voided_total += total
                    continue
                person["consumed"] += total
                product = products.setdefault(key, {"item": name, "quantity": 0, "launches": set(), "total": 0, "at": ""})
                product["quantity"] += quantity or 0
                product["launches"].add((emp_id, tx.get("id")))
                product["total"] += total
                if (tx.get("at") or "") >= product["at"]:  # nome mais recente do produto
                    product["item"], product["at"] = name, tx.get("at") or ""
    rows.sort(key=lambda r: (r["at"] or "", r["launch"]), reverse=True)

    by_employee = [
        {"employee_id": emp_id, "employee": names.get(emp_id, "Funcionário sem cadastro"),
         "consumed": credit.money(p["consumed"]), "paid": credit.money(p["paid"]), "balance": credit.money(p["balance"])}
        for emp_id, p in people.items() if any(p.values()) or emp_id == employee_id]
    by_employee.sort(key=lambda p: p["employee"].casefold())
    by_item = [
        {"item": p["item"], "quantity": p["quantity"], "launches": len(p["launches"]), "total": credit.money(p["total"])}
        for p in products.values()]
    by_item.sort(key=lambda p: (-p["quantity"], -p["total"], p["item"].casefold()))
    return {
        "start": start, "end": end, "employee_id": employee_id,
        "rows": rows, "by_employee": by_employee, "by_item": by_item,
        "totals": {**{k: credit.money(sum(p[k] for p in people.values())) for k in ("consumed", "paid", "balance")},
                   "voided": credit.money(voided_total)},
    }


# ---------- planilha ----------

MONEY = '"R$" #,##0.00'
DATE_TIME = "dd/mm/yyyy hh:mm"


def _text(value) -> str:
    """Sem caracteres de controle, que o Excel não aceita."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value or ""))


def _local(iso):
    """Data e hora de São Paulo, sem fuso (o Excel não guarda fuso)."""
    try:
        moment = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(order_numbers.SAO_PAULO).replace(tzinfo=None)


def xlsx(report: dict, today: str) -> bytes:
    # Importado só aqui: a biblioteca é pesada e só esta rota usa.
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    book = Workbook()
    book.remove(book.active)

    def sheet(title, columns, rows, total, struck=()):
        """columns: [(título, largura, formato)]; total: última linha, em negrito."""
        ws = book.create_sheet(title)
        for r, values in enumerate([[c[0] for c in columns], *rows, total], start=1):
            for c, value in enumerate(values, start=1):
                cell = ws.cell(row=r, column=c)
                if isinstance(value, str):
                    # Sempre texto: um nome começado com "=" não vira fórmula.
                    cell.value = _text(value)
                    cell.data_type = "s"
                else:
                    cell.value = value
                    if value is not None and columns[c - 1][2]:
                        cell.number_format = columns[c - 1][2]
                if r == 1 or r == len(rows) + 2:
                    cell.font = Font(bold=True)
                elif r - 2 in struck:
                    cell.font = Font(strike=True, color="808080")
        for c, column in enumerate(columns, start=1):
            ws.column_dimensions[get_column_letter(c)].width = column[1]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(rows) + 1}"

    rows, totals = report["rows"], report["totals"]
    sheet("Detalhado", [
        ("Data e hora", 17, DATE_TIME), ("Funcionário", 24, None), ("Item", 34, None), ("Quantidade", 12, "0"),
        ("Valor unitário", 15, MONEY), ("Desconto %", 12, "0.##"), ("Total", 14, MONEY), ("Quem lançou", 22, None),
        ("Lançamento", 13, None), ("Situação", 14, None),
    ], [[_local(r["at"]), r["employee"], r["item"], r["quantity"], r["unit_price"], r["discount_pct"], r["total"],
         r["created_by"], r["launch"], "Estornado" if r["voided"] else "Válido"] for r in rows],
        ["Total (sem estornos)", None, None, None, None, None, totals["consumed"], None, None, None],
        struck={i for i, r in enumerate(rows) if r["voided"]})
    day = "/".join(reversed(today.split("-")))
    sheet("Por funcionário", [
        ("Funcionário", 28, None), ("Consumido no período", 22, MONEY), ("Pago/descontado no período", 27, MONEY),
        (f"Saldo devedor em {day}", 28, MONEY),
    ], [[p["employee"], p["consumed"], p["paid"], p["balance"]] for p in report["by_employee"]],
        ["Total", totals["consumed"], totals["paid"], totals["balance"]])
    sheet("Por item", [
        ("Item", 34, None), ("Quantidade", 12, "0"), ("Lançamentos", 13, "0"), ("Total", 14, MONEY),
    ], [[p["item"], p["quantity"], p["launches"], p["total"]] for p in report["by_item"]],
        ["Total", sum(p["quantity"] for p in report["by_item"]), None, totals["consumed"]])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
