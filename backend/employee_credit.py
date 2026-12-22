"""Consumo de funcionários (crédito interno): regras, extrato e quitação.

Consumo de funcionário NÃO é venda: não vai para a cozinha, não baixa estoque,
não entra em vendas, nos 10% nem no faturamento.

Regras (definidas pelo dono em 05/12/2026):
- Período do limite: o mês do DIA DE OPERAÇÃO (virada às 05:00, igual ao Nº
  do pedido, order_numbers.py). Um consumo à 01:00 do dia 1º conta no mês
  anterior.
- Saldo de mês anterior: há prazo até o dia `settle_day` (padrão 10) do mês
  seguinte. Dentro do prazo a tela só avisa; a partir do dia seguinte, com
  saldo em aberto, bloqueia consumo novo. Saldo de dois meses atrás já está
  sempre vencido.
- Exceção: consumo acima do limite ou com saldo vencido passa se um admin
  liberar (admin logado direto, ou o caixa digita e-mail e senha de um admin),
  com motivo obrigatório. Teto: `exception_cap` (padrão R$ 50,00) acima do
  limite no mês, por funcionário. Acima disso, só aumentando o limite.
- Quitação: dinheiro, Pix e cartão (caixa ou admin, com caixa aberto) entram
  no caixa como "Recebimentos de funcionários", separados das vendas;
  dinheiro entra no esperado da gaveta. Desconto em folha (só admin) não
  entra no caixa. O valor quita os meses mais antigos primeiro; parcial vale.
- Caixa vê visão geral e extrato; cadastro, limite, desconto, estorno e
  configuração continuam só com o admin.
"""
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Literal, Optional
import re
import uuid

import permissoes
from fastapi import Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

import order_numbers

SETTINGS_ID = "employee_credit"
DEFAULT_SETTLE_DAY = 10
DEFAULT_EXCEPTION_CAP_CENTS = 5000
RECEIPT_METHODS = ("cash", "pix", "card")
SETTLEMENT_METHODS = RECEIPT_METHODS + ("payroll",)
METHOD_LABELS = {
    "cash": "Dinheiro", "pix": "Pix", "card": "Cartão", "payroll": "Desconto em folha",
    "external_manual_settlement": "Acerto manual",
}
MONTH_NAMES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
               "agosto", "setembro", "outubro", "novembro", "dezembro")


# ---------- valores ----------

def cents(value, *, max_value=100000):
    try:
        v = Decimal(str(value))
        if not v.is_finite() or v < 0 or v > Decimal(max_value):
            raise ValueError
        return int((v * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (ValueError, TypeError, InvalidOperation):
        raise HTTPException(status_code=422, detail="Valor monetário inválido")


def money(value_cents):
    return round(int(value_cents) / 100, 2)


def brl(value_cents):
    """1234,5 → 'R$ 1.234,50' (centavos inteiros na entrada)."""
    text = f"{int(value_cents) / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {text}"


def utc_iso():
    return datetime.now(timezone.utc).isoformat()


def now():
    """Relógio do módulo (os testes trocam esta função)."""
    return datetime.now(timezone.utc)


# ---------- período ----------

def month_label(month):
    year, mm = month.split("-")
    return f"{MONTH_NAMES[int(mm) - 1]}/{year}"


def previous_month(month):
    year, mm = (int(x) for x in month.split("-"))
    return f"{year - 1}-12" if mm == 1 else f"{year}-{mm - 1:02d}"


def tx_business_date(tx, start_hour):
    """Dia de operação de um lançamento (os antigos não têm o campo gravado)."""
    if tx.get("business_date"):
        return tx["business_date"]
    try:
        return order_numbers.business_date(datetime.fromisoformat(tx["at"]), start_hour)
    except (KeyError, TypeError, ValueError):
        return ""


def valid_day(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value or ""):
        raise HTTPException(status_code=422, detail="Data deve ser AAAA-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=422, detail="Data inválida")
    return value


def outstanding(account):
    return max(0, account.get("charged_cents", 0) - account.get("paid_cents", 0))


def credit_status(accounts, today, settle_day):
    """Situação do saldo de meses anteriores no dia de operação `today`.

    Devolve {"blocking_cents", "blocking_months", "grace": {...} | None}.
    `blocking` é o saldo com prazo vencido (bloqueia consumo novo); `grace`
    é o saldo do mês anterior ainda dentro do prazo (só aviso).
    """
    month, day = today[:7], int(today[8:10])
    prev = previous_month(month)
    blocking, blocking_months, grace = 0, [], None
    for acc in sorted(accounts, key=lambda a: a["month"]):
        due = outstanding(acc)
        if not due or acc["month"] >= month:
            continue
        if acc["month"] < prev or day > settle_day:
            blocking += due
            blocking_months.append(acc["month"])
        else:
            grace = {"month": acc["month"], "label": month_label(acc["month"]),
                     "amount_cents": due, "deadline_day": settle_day}
    return {"blocking_cents": blocking, "blocking_months": blocking_months, "grace": grace}


def grace_message(grace):
    return (f"saldo de {grace['label']} em aberto: {brl(grace['amount_cents'])}, "
            f"quitar até dia {grace['deadline_day']}")


def blocking_message(status, settle_day):
    months = ", ".join(month_label(m) for m in status["blocking_months"])
    return (f"Bloqueado: saldo de {months} em aberto: {brl(status['blocking_cents'])} "
            f"(o prazo para quitar era dia {settle_day})")


def limit_message(limit, used, attempt):
    return (f"Limite de {brl(limit)} atingido: usado {brl(used)}, "
            f"disponível {brl(max(0, limit - used))}, este consumo {brl(attempt)}")


# ---------- modelos ----------

class EmployeeCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    monthly_limit: float = Field(ge=0, le=100000)
    discount_pct: float = Field(default=0, ge=0, le=100)


class EmployeeUpdate(BaseModel):
    monthly_limit: float = Field(ge=0, le=100000)
    discount_pct: float = Field(default=0, ge=0, le=100)
    active: bool = True


class EmployeeItem(BaseModel):
    product_id: str
    quantity: int = Field(ge=1, le=30)


class LimitException(BaseModel):
    reason: str = Field(default="", max_length=250)
    pin: Optional[str] = Field(default=None, max_length=20, repr=False)
    device_id: Optional[str] = Field(default=None, max_length=100)
    # Só na transição, enquanto nenhum administrador tem PIN (autorizacao.py).
    admin_email: Optional[str] = Field(default=None, max_length=200)
    admin_password: Optional[str] = Field(default=None, max_length=200, repr=False)


class EmployeePurchase(BaseModel):
    employee_id: str
    request_id: str = Field(min_length=12, max_length=100)
    items: list[EmployeeItem] = Field(min_length=1, max_length=20)
    exception: Optional[LimitException] = None


class EmployeeSettlement(BaseModel):
    request_id: str = Field(min_length=12, max_length=100)
    amount: float = Field(gt=0, le=100000)
    method: Literal["cash", "pix", "card", "payroll"]
    note: str = Field(default="", max_length=250)


class EmployeeVoid(BaseModel):
    request_id: str = Field(min_length=12, max_length=100)
    purchase_id: str
    note: str = Field(min_length=4, max_length=250)
    pin: Optional[str] = Field(default=None, max_length=20, repr=False)
    device_id: Optional[str] = Field(default=None, max_length=100)
    admin_email: Optional[str] = Field(default=None, max_length=200)
    admin_password: Optional[str] = Field(default=None, max_length=200, repr=False)


class CreditSettings(BaseModel):
    settle_day: int = Field(ge=1, le=28)
    exception_cap: float = Field(ge=0, le=10000)


# ---------- rotas ----------

def register_employee_credit_routes(api_router, db, require_role, UserRole, authorize_admin):
    """`db` pode ser um proxy: é lido a cada uso (os testes trocam o banco)."""
    import employee_credit_report  # usa as funções deste módulo

    admin_only = require_role([UserRole.ADMIN])
    cashier_or_admin = require_role([UserRole.ADMIN, UserRole.CASHIER])

    async def _settings():
        doc = await db.settings.find_one({"_id": SETTINGS_ID}, {"_id": 0}) or {}
        day = doc.get("settle_day")
        cap = doc.get("exception_cap_cents")
        return {
            "settle_day": day if isinstance(day, int) and 1 <= day <= 28 else DEFAULT_SETTLE_DAY,
            "exception_cap_cents": cap if isinstance(cap, int) and cap >= 0 else DEFAULT_EXCEPTION_CAP_CENTS,
        }

    async def _today():
        return order_numbers.business_date(now(), await order_numbers.start_hour(db))

    async def _employee(employee_id):
        emp = await db.employee_credit_employees.find_one({"id": employee_id}, {"_id": 0})
        if not emp:
            raise HTTPException(status_code=404, detail="Funcionário não encontrado")
        return emp

    async def _monthly_account(emp, month):
        account = await db.employee_credit_accounts.find_one(
            {"employee_id": emp["id"], "month": month}, {"_id": 0})
        if account:
            return account
        record = {"employee_id": emp["id"], "month": month,
                  "limit_cents": emp["monthly_limit_cents"],
                  "charged_cents": 0, "paid_cents": 0, "transactions": [],
                  "created_at": utc_iso()}
        try:
            await db.employee_credit_accounts.update_one(
                {"employee_id": emp["id"], "month": month},
                {"$setOnInsert": record}, upsert=True)
        except DuplicateKeyError:
            pass  # outra requisição criou a conta ao mesmo tempo
        return await db.employee_credit_accounts.find_one(
            {"employee_id": emp["id"], "month": month}, {"_id": 0})

    async def _accounts_of(employee_id):
        return await db.employee_credit_accounts.find(
            {"employee_id": employee_id}, {"_id": 0}).to_list(length=None)

    def _employee_view(emp, accounts, today, settings):
        month = today[:7]
        current = next((a for a in accounts if a["month"] == month), None)
        limit = current["limit_cents"] if current else emp["monthly_limit_cents"]
        used = current.get("charged_cents", 0) if current else 0
        status = credit_status(accounts, today, settings["settle_day"])
        active = emp.get("active", True)
        if not active:
            block_reason = "Crédito desativado no cadastro"
        elif status["blocking_cents"]:
            block_reason = blocking_message(status, settings["settle_day"])
        elif used >= limit:
            block_reason = f"Limite de {brl(limit)} atingido: usado {brl(used)}"
        else:
            block_reason = None
        exception_room = max(0, limit + settings["exception_cap_cents"] - used)
        return {
            "id": emp["id"], "name": emp["name"], "active": active,
            "discount_pct": emp.get("discount_pct", 0), "month": month,
            "month_label": month_label(month),
            "limit": money(limit), "used": money(used),
            "available": money(max(0, limit - used)) if active and not status["blocking_cents"] else 0,
            "exception_room": money(exception_room) if active else 0,
            "outstanding_total": money(sum(outstanding(a) for a in accounts)),
            "overdue": money(status["blocking_cents"]),
            "grace": ({**status["grace"], "amount": money(status["grace"]["amount_cents"]),
                       "message": grace_message(status["grace"])} if status["grace"] else None),
            "blocked": block_reason is not None,
            "block_reason": block_reason,
        }

    def _period_totals(accounts, start, end, start_hour):
        out = {"consumed": 0, "voided": 0, "settled": {m: 0 for m in SETTLEMENT_METHODS + ("other",)}}
        for acc in accounts:
            for tx in acc.get("transactions", []):
                day = tx_business_date(tx, start_hour)
                if not (start <= day <= end):
                    continue
                amount = cents(tx.get("amount", 0))
                if tx.get("type") == "purchase":
                    out["consumed"] += amount
                elif tx.get("type") == "void":
                    out["voided"] += amount
                elif tx.get("type") == "settlement":
                    method = tx.get("method")
                    out["settled"][method if method in SETTLEMENT_METHODS else "other"] += amount
        return {"consumed": money(out["consumed"]), "voided": money(out["voided"]),
                "net_consumed": money(out["consumed"] - out["voided"]),
                "settled": {k: money(v) for k, v in out["settled"].items()},
                "settled_total": money(sum(out["settled"].values()))}

    async def _overview(start=None, end=None):
        settings = await _settings()
        today = await _today()
        start = valid_day(start) if start else f"{today[:7]}-01"
        end = valid_day(end) if end else today
        if start > end:
            raise HTTPException(status_code=422, detail="A data inicial é depois da final")
        start_hour = await order_numbers.start_hour(db)
        emps = await db.employee_credit_employees.find({}, {"_id": 0}).sort("name", 1).to_list(length=None)
        accounts = await db.employee_credit_accounts.find({}, {"_id": 0}).to_list(length=None)
        grouped = {}
        for a in accounts:
            grouped.setdefault(a["employee_id"], []).append(a)
        rows = []
        for emp in emps:
            docs = grouped.get(emp["id"], [])
            rows.append({**_employee_view(emp, docs, today, settings),
                         "period": _period_totals(docs, start, end, start_hour)})
        return {"today": today, "month": today[:7], "month_label": month_label(today[:7]),
                "start": start, "end": end,
                "settings": {"settle_day": settings["settle_day"],
                             "exception_cap": money(settings["exception_cap_cents"])},
                "employees": rows}

    # ----- consulta (caixa e admin) -----

    @api_router.get("/employee-credit/employees")
    async def list_employees(current_user: dict = Depends(cashier_or_admin)):
        return await _overview()

    @api_router.get("/employee-credit/overview")
    async def overview(start: Optional[str] = Query(default=None), end: Optional[str] = Query(default=None),
                       current_user: dict = Depends(cashier_or_admin)):
        return await _overview(start, end)

    @api_router.get("/employee-credit/employees/{employee_id}/statement")
    async def employee_statement(employee_id: str,
                                 start: Optional[str] = Query(default=None),
                                 end: Optional[str] = Query(default=None),
                                 current_user: dict = Depends(cashier_or_admin)):
        emp = await _employee(employee_id)
        settings = await _settings()
        today = await _today()
        start = valid_day(start) if start else f"{today[:7]}-01"
        end = valid_day(end) if end else today
        if start > end:
            raise HTTPException(status_code=422, detail="A data inicial é depois da final")
        start_hour = await order_numbers.start_hour(db)
        accounts = await _accounts_of(employee_id)
        entries = []
        for acc in accounts:
            for tx in acc.get("transactions", []):
                entries.append({**tx, "month": acc["month"],
                                "business_date": tx_business_date(tx, start_hour)})
        entries.sort(key=lambda t: (t.get("at", ""), t["business_date"]))
        balance = opening = 0
        rows = []
        for tx in entries:
            amount = cents(tx.get("amount", 0))
            delta = amount if tx.get("type") == "purchase" else -amount
            if tx["business_date"] < start:
                opening += delta
                balance += delta
                continue
            if tx["business_date"] > end:
                continue
            balance += delta
            rows.append({**tx, "delta": money(delta), "balance": money(balance),
                         "method_label": METHOD_LABELS.get(tx.get("method"), "")})
        return {"employee": {"id": emp["id"], "name": emp["name"]},
                "start": start, "end": end,
                "opening_balance": money(opening), "closing_balance": money(balance),
                "status": _employee_view(emp, accounts, today, settings),
                "totals": _period_totals(accounts, start, end, start_hour),
                "transactions": rows}

    # ----- relatório (só admin; employee_credit_report.py) -----

    async def _report(start, end, employee_id):
        today = await _today()
        start = valid_day(start) if start else f"{today[:7]}-01"
        end = valid_day(end) if end else today
        if start > end:
            raise HTTPException(status_code=422, detail="A data inicial é depois da final")
        if employee_id:
            await _employee(employee_id)
        employees = await db.employee_credit_employees.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(length=None)
        accounts = await db.employee_credit_accounts.find(
            {"employee_id": employee_id} if employee_id else {}, {"_id": 0}).to_list(length=None)
        report = employee_credit_report.build(
            employees, accounts, start, end, await order_numbers.start_hour(db), employee_id or None)
        return {**report, "today": today}

    @api_router.get("/employee-credit/report")
    async def consumption_report(start: Optional[str] = Query(default=None), end: Optional[str] = Query(default=None),
                                 employee_id: Optional[str] = Query(default=None, max_length=100),
                                 current_user: dict = Depends(admin_only)):
        return await _report(start, end, employee_id)

    @api_router.get("/employee-credit/report.xlsx")
    async def consumption_report_xlsx(start: Optional[str] = Query(default=None), end: Optional[str] = Query(default=None),
                                      employee_id: Optional[str] = Query(default=None, max_length=100),
                                      current_user: dict = Depends(admin_only)):
        report = await _report(start, end, employee_id)
        return Response(
            content=employee_credit_report.xlsx(report, report["today"]),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="consumo-funcionarios-{report["start"]}-a-{report["end"]}.xlsx"',
                     "Cache-Control": "no-store"})

    # ----- configuração (admin) -----

    @api_router.get("/employee-credit/settings")
    async def get_settings(current_user: dict = Depends(cashier_or_admin)):
        s = await _settings()
        return {"settle_day": s["settle_day"], "exception_cap": money(s["exception_cap_cents"])}

    @api_router.put("/employee-credit/settings")
    async def save_settings(data: CreditSettings, current_user: dict = Depends(admin_only)):
        await db.settings.update_one(
            {"_id": SETTINGS_ID},
            {"$set": {"settle_day": data.settle_day,
                      "exception_cap_cents": cents(data.exception_cap, max_value=10000),
                      "updated_at": utc_iso(), "updated_by": current_user.get("name")}},
            upsert=True)
        return {"message": "Configuração do consumo de funcionários salva"}

    # ----- cadastro (admin) -----

    @api_router.post("/employee-credit/employees")
    async def create_employee(data: EmployeeCreate, current_user: dict = Depends(admin_only)):
        name = data.name.strip()
        if len(name) < 2:
            raise HTTPException(status_code=422, detail="Informe o nome completo")
        emp = {"id": str(uuid.uuid4()), "name": name, "active": True,
               "monthly_limit_cents": cents(data.monthly_limit), "discount_pct": data.discount_pct,
               "created_at": utc_iso(), "created_by": current_user["id"]}
        await db.employee_credit_employees.insert_one(emp)
        return {"id": emp["id"], "name": emp["name"]}

    @api_router.put("/employee-credit/employees/{employee_id}")
    async def update_employee(employee_id: str, data: EmployeeUpdate, current_user: dict = Depends(admin_only)):
        emp = await _employee(employee_id)
        month = (await _today())[:7]
        target_limit = cents(data.monthly_limit)
        account = await _monthly_account(emp, month)
        if target_limit < account["charged_cents"]:
            raise HTTPException(status_code=409, detail="Novo limite menor que o consumo já registrado neste mês")
        update = await db.employee_credit_accounts.update_one(
            {"employee_id": employee_id, "month": month, "charged_cents": account["charged_cents"]},
            {"$set": {"limit_cents": target_limit}})
        if update.matched_count == 0:
            raise HTTPException(status_code=409, detail="Conta mudou durante a edição; tente novamente")
        await db.employee_credit_employees.update_one(
            {"id": employee_id},
            {"$set": {"monthly_limit_cents": target_limit,
                      "discount_pct": data.discount_pct, "active": data.active}})
        return {"message": "Cadastro atualizado"}

    # ----- consumo (caixa e admin) -----

    @api_router.post("/employee-credit/purchases")
    async def employee_purchase(data: EmployeePurchase, current_user: dict = Depends(cashier_or_admin)):
        employee = await _employee(data.employee_id)
        if not employee.get("active", True):
            raise HTTPException(status_code=409, detail={
                "code": "inactive", "message": "Crédito deste funcionário está desativado no cadastro",
                "can_exception": False})
        today = await _today()
        month = today[:7]
        account = await _monthly_account(employee, month)
        for tx in account.get("transactions", []):
            if tx.get("id") == data.request_id:
                return {"message": "Consumo já registrado", "transaction": tx, "already_recorded": True}

        aggregated = {}
        for item in data.items:
            aggregated[item.product_id] = aggregated.get(item.product_id, 0) + item.quantity
        if any(qty > 30 for qty in aggregated.values()):
            raise HTTPException(status_code=422, detail="Quantidade máxima por produto: 30")
        products = await db.products.find({"id": {"$in": list(aggregated)}}, {"_id": 0}).to_list(length=None)
        by_id = {p["id"]: p for p in products}
        details, total_cents = [], 0
        discount = Decimal(str(employee.get("discount_pct", 0)))
        for pid, qty in aggregated.items():
            product = by_id.get(pid)
            if not product or product.get("is_available") is False or product.get("deleted"):
                raise HTTPException(status_code=422, detail="Produto não encontrado ou indisponível")
            unit_cents = cents(product["price"])
            line_cents = int((Decimal(unit_cents * qty) * (Decimal("100") - discount) / Decimal("100"))
                             .quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            details.append({"product_id": pid, "product_name": product["name"], "quantity": qty,
                            "unit_price": money(unit_cents), "line_total": money(line_cents)})
            total_cents += line_cents
        if total_cents <= 0:
            raise HTTPException(status_code=422, detail="Consumo precisa ter valor positivo")

        settings = await _settings()
        status = credit_status(await _accounts_of(employee["id"]), today, settings["settle_day"])
        limit_cents, used = account["limit_cents"], account["charged_cents"]
        cap = settings["exception_cap_cents"]
        over_limit = used + total_cents > limit_cents
        overdue = status["blocking_cents"] > 0
        within_cap = used + total_cents <= limit_cents + cap

        tx = {"id": data.request_id, "type": "purchase", "at": utc_iso(), "business_date": today,
              "items": details, "amount": money(total_cents),
              "discount_pct": employee.get("discount_pct", 0),
              "created_by": current_user.get("name", "Operador"),
              "stock_sync": "not_integrated"}
        max_charged = limit_cents
        if over_limit or overdue:
            reasons = []
            if overdue:
                reasons.append(blocking_message(status, settings["settle_day"]))
            if over_limit:
                reasons.append(limit_message(limit_cents, used, total_cents))
            info = {"limit": money(limit_cents), "used": money(used),
                    "available": money(max(0, limit_cents - used)), "attempt": money(total_cents),
                    "overdue": money(status["blocking_cents"]),
                    "exception_cap": money(cap),
                    "exception_room": money(max(0, limit_cents + cap - used)),
                    "can_exception": within_cap}
            if not within_cap:
                raise HTTPException(status_code=409, detail={
                    "code": "exception_cap", **info,
                    "message": ". ".join(reasons) + f". Passa do teto de exceção ({brl(cap)} acima do "
                               "limite no mês): só aumentando o limite no cadastro"})
            if data.exception is None:
                raise HTTPException(status_code=409, detail={
                    "code": "overdue" if overdue else "limit", **info,
                    "message": ". ".join(reasons)})
            reason = data.exception.reason.strip()
            if len(reason) < 4:
                raise HTTPException(status_code=422, detail="Exceção: informe o motivo")
            approver = await authorize_admin(current_user, data.exception.model_dump(), "Exceção de limite")
            tx["exception"] = {
                "reason": reason, "authorized_by": approver.get("name"),
                "authorized_by_id": approver.get("id"),
                "over_limit": money(max(0, used + total_cents - limit_cents)),
                "overdue_bypassed": money(status["blocking_cents"]),
            }
            max_charged = limit_cents + cap

        updated = await db.employee_credit_accounts.update_one(
            {"employee_id": employee["id"], "month": month,
             "limit_cents": limit_cents,
             "charged_cents": {"$lte": max_charged - total_cents},
             "transactions.id": {"$ne": data.request_id}},
            {"$inc": {"charged_cents": total_cents}, "$push": {"transactions": tx}})
        if updated.modified_count != 1:
            fresh = await db.employee_credit_accounts.find_one(
                {"employee_id": employee["id"], "month": month}, {"_id": 0})
            prev = next((t for t in (fresh or {}).get("transactions", []) if t.get("id") == data.request_id), None)
            if prev:
                return {"message": "Consumo já registrado", "transaction": prev, "already_recorded": True}
            raise HTTPException(status_code=409, detail="Limite insuficiente ou conta alterada. Atualize e tente novamente")
        return {"message": "Consumo lançado a prazo (fora da gaveta)", "transaction": tx,
                "available": money(max(0, limit_cents - used - total_cents)),
                "grace": grace_message(status["grace"]) if status["grace"] else None}

    # ----- quitação -----

    async def _undo_allocations(employee_id, applied, settlement_id):
        for month, part in applied:
            await db.employee_credit_accounts.update_one(
                {"employee_id": employee_id, "month": month},
                {"$inc": {"paid_cents": -part},
                 "$pull": {"transactions": {"id": f"{settlement_id}:{month}"}}})

    @api_router.post("/employee-credit/employees/{employee_id}/settlements")
    async def settle_employee(employee_id: str, data: EmployeeSettlement,
                              current_user: dict = Depends(cashier_or_admin)):
        emp = await _employee(employee_id)
        if data.method == "payroll" and not permissoes.tem(current_user, "consumo_cadastro"):
            raise HTTPException(status_code=403, detail="Desconto em folha: só o administrador registra")
        amount_cents = cents(data.amount)
        if amount_cents <= 0:
            raise HTTPException(status_code=422, detail="Quitação deve ser maior que zero")
        previous = await db.employee_credit_settlements.find_one({"id": data.request_id}, {"_id": 0})
        if previous:
            return {"message": "Quitação já registrada", "already_recorded": True, "settlement": previous}

        register = None
        if data.method in RECEIPT_METHODS:
            register = await db.cash_registers.find_one({"is_open": True}, {"_id": 0})
            if not register:
                raise HTTPException(status_code=409, detail="Abra o caixa para receber em dinheiro, Pix ou cartão")

        accounts = sorted(await _accounts_of(employee_id), key=lambda a: a["month"])
        total_due = sum(outstanding(a) for a in accounts)
        if amount_cents > total_due:
            raise HTTPException(status_code=409, detail=f"Valor maior que o saldo em aberto ({brl(total_due)})")

        today = await _today()
        at = utc_iso()
        record = {"id": data.request_id, "employee_id": employee_id, "employee_name": emp["name"],
                  "amount": money(amount_cents), "method": data.method,
                  "method_label": METHOD_LABELS[data.method], "note": data.note.strip(),
                  "register_id": register["id"] if register else None,
                  "at": at, "business_date": today,
                  "created_by": current_user.get("name"), "created_by_id": current_user.get("id"),
                  "status": "applying", "allocations": []}
        try:
            await db.employee_credit_settlements.insert_one(record)
        except DuplicateKeyError:
            return {"message": "Quitação já registrada", "already_recorded": True}
        record.pop("_id", None)

        remaining, applied = amount_cents, []
        for acc in accounts:  # mais antigo primeiro
            due = outstanding(acc)
            if not remaining:
                break
            if not due:
                continue
            part = min(due, remaining)
            tx = {"id": f"{data.request_id}:{acc['month']}", "type": "settlement",
                  "settlement_id": data.request_id, "method": data.method,
                  "amount": money(part), "note": data.note.strip(), "at": at, "business_date": today,
                  "created_by": current_user.get("name", "Operador")}
            result = await db.employee_credit_accounts.update_one(
                {"employee_id": employee_id, "month": acc["month"],
                 "charged_cents": acc["charged_cents"], "paid_cents": acc["paid_cents"]},
                {"$inc": {"paid_cents": part}, "$push": {"transactions": tx}})
            if result.modified_count != 1:
                await _undo_allocations(employee_id, applied, data.request_id)
                await db.employee_credit_settlements.delete_one({"id": data.request_id})
                raise HTTPException(status_code=409, detail="A conta mudou durante a quitação. Atualize e tente novamente")
            applied.append((acc["month"], part))
            remaining -= part

        if register:
            field = f"employee_receipts_{data.method}_cents"
            moved = await db.cash_registers.update_one(
                {"id": register["id"], "is_open": True}, {"$inc": {field: amount_cents}})
            if moved.matched_count != 1:
                await _undo_allocations(employee_id, applied, data.request_id)
                await db.employee_credit_settlements.delete_one({"id": data.request_id})
                raise HTTPException(status_code=409, detail="O caixa foi fechado. Abra o caixa e tente de novo")
            await db.cash_movements.insert_one({
                "id": str(uuid.uuid4()), "register_id": register["id"], "type": "employee_receipt",
                "method": data.method, "amount": money(amount_cents),
                "reason": f"Quitação de consumo: {emp['name']}",
                "employee_id": employee_id, "settlement_id": data.request_id,
                "created_by": current_user.get("id"), "created_at": at})

        allocations = [{"month": m, "label": month_label(m), "amount": money(p)} for m, p in applied]
        await db.employee_credit_settlements.update_one(
            {"id": data.request_id}, {"$set": {"status": "applied", "allocations": allocations}})
        where = ("Entrou no caixa como recebimento de funcionário (fora das vendas)."
                 if register else "Desconto em folha: não entra no caixa.")
        return {"message": f"Quitação de {brl(amount_cents)} registrada. {where}",
                "settlement": {**record, "status": "applied", "allocations": allocations}}

    # ----- estorno (admin, ou caixa com o PIN) -----

    @api_router.post("/employee-credit/employees/{employee_id}/void-purchase")
    async def void_employee_purchase(employee_id: str, data: EmployeeVoid,
                                     current_user: dict = Depends(cashier_or_admin)):
        await _employee(employee_id)
        account_list = await db.employee_credit_accounts.find(
            {"employee_id": employee_id, "transactions.id": data.purchase_id}, {"_id": 0}).to_list(length=2)
        if not account_list:
            raise HTTPException(status_code=404, detail="Consumo não encontrado")
        account = account_list[0]
        original = next((t for t in account.get("transactions", [])
                         if t.get("id") == data.purchase_id and t.get("type") == "purchase"), None)
        if not original:
            raise HTTPException(status_code=422, detail="Lançamento não é um consumo")
        if data.purchase_id in account.get("voided_purchase_ids", []):
            return {"message": "Consumo já estornado", "already_recorded": True}
        amount_cents = cents(original["amount"])
        if outstanding(account) < amount_cents:
            raise HTTPException(status_code=409, detail="Este mês já foi quitado; o estorno passaria do saldo em aberto")
        approver = await authorize_admin(current_user, data.model_dump(), "Estorno de consumo")
        tx = {"id": data.request_id, "type": "void", "purchase_id": data.purchase_id,
              "amount": money(amount_cents), "note": data.note.strip(), "at": utc_iso(),
              "business_date": await _today(),
              "created_by": current_user.get("name", "Administrador"),
              "authorized_by": approver.get("name"), "authorized_by_id": approver.get("id")}
        result = await db.employee_credit_accounts.update_one(
            {"employee_id": employee_id, "month": account["month"],
             "charged_cents": account["charged_cents"], "paid_cents": account["paid_cents"],
             "transactions.id": {"$ne": data.request_id},
             "voided_purchase_ids": {"$ne": data.purchase_id}},
            {"$inc": {"charged_cents": -amount_cents},
             "$push": {"transactions": tx, "voided_purchase_ids": data.purchase_id}})
        if result.modified_count != 1:
            raise HTTPException(status_code=409, detail="Consumo já estornado ou conta alterada. Confira o extrato")
        return {"message": "Consumo estornado no crédito, com histórico preservado."}
