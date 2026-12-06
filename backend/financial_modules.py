"""EMAÚS: relatório de gorjetas (10%) e registro do consumo de funcionários.

O consumo de funcionários (crédito interno, extrato e quitação) fica em
employee_credit.py; aqui só é registrado junto com o relatório dos 10%.
"""
from datetime import datetime, timedelta, timezone, date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Query

import employee_credit

LOCAL_TZ = ZoneInfo("America/Sao_Paulo")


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


class _LazyDB:
    """Lê o banco a cada uso: os testes trocam `server.db` depois do import."""

    def __init__(self, getter):
        self._getter = getter

    def __getattr__(self, name):
        return getattr(self._getter(), name)

    def __getitem__(self, name):
        return self._getter()[name]


def register_finance_routes(api_router, db, require_role, UserRole, authorize_admin=None):
    if callable(db) and not hasattr(db, "list_collection_names"):
        db = _LazyDB(db)
    admin_only = require_role([UserRole.ADMIN])
    if authorize_admin is not None:
        employee_credit.register_employee_credit_routes(
            api_router, db, require_role, UserRole, authorize_admin)

    @api_router.get("/reports/service-fees/weekly")
    async def weekly_service_fees(
        week: str | None = Query(default=None),
        current_user: dict = Depends(admin_only),
    ):
        """Somente pedidos presenciais fechados e com pagamento conciliado.

        Semana local de São Paulo de segunda 00:00 a segunda seguinte 00:00.
        Não equivale a lucro líquido nem define distribuição das gorjetas.
        """
        try:
            chosen = date.fromisoformat(week) if week else datetime.now(LOCAL_TZ).date()
        except ValueError:
            raise HTTPException(status_code=422, detail="Data da semana inválida (AAAA-MM-DD)")
        monday = chosen - timedelta(days=chosen.weekday())
        next_monday = monday + timedelta(days=7)
        start_utc = datetime.combine(monday, datetime.min.time(), LOCAL_TZ).astimezone(timezone.utc).isoformat()
        end_utc = datetime.combine(next_monday, datetime.min.time(), LOCAL_TZ).astimezone(timezone.utc).isoformat()
        orders = await db.orders.find({
            "is_closed": True,
            "closed_at": {"$gte": start_utc, "$lt": end_utc},
            "source": {"$ne": "online"},
            "is_comp": {"$ne": True},
            "status": {"$ne": "cancelled"},
        }, {"_id": 0}).to_list(length=None)
        ids = [o["id"] for o in orders]
        all_payments = await db.payments.find(
            {"order_id": {"$in": ids}}, {"_id": 0}
        ).to_list(length=None) if ids else []
        by_order = {}
        for p in all_payments:
            by_order.setdefault(p.get("order_id"), []).append(p)
        days = {str(monday + timedelta(days=i)): {"products_cents": 0, "fee_cents": 0, "count": 0} for i in range(7)}
        skipped = []
        for order in orders:
            paid_rows = by_order.get(order["id"], [])
            total = cents(order.get("total", 0))
            received = sum(cents(p.get("amount")) for p in paid_rows)
            cash_received = sum(cents(p.get("amount")) for p in paid_rows if p.get("method") == "cash")
            change = received - total
            if total > 0 and (not paid_rows or received < total or change > cash_received or
                                  any(p.get("method") not in {"cash", "pix", "credit", "debit", "card", "voucher"} for p in paid_rows)):
                skipped.append(order.get("tab_number") or order["id"])
                continue
            try:
                day = datetime.fromisoformat(order["closed_at"].replace("Z", "+00:00")).astimezone(LOCAL_TZ).date().isoformat()
            except (ValueError, TypeError):
                skipped.append(order.get("tab_number") or order["id"])
                continue
            if day not in days:
                continue
            fee = min(cents(order.get("service_fee", 0)), total)
            days[day]["fee_cents"] += fee
            days[day]["products_cents"] += total - fee
            days[day]["count"] += 1
        rows = [
            {"date": day, "orders": data["count"], "product_sales": money(data["products_cents"]),
             "service_fee": money(data["fee_cents"]), "gross_total": money(data["products_cents"] + data["fee_cents"])}
            for day, data in days.items()
        ]
        return {
            "week_start": monday.isoformat(), "week_end_inclusive": (next_monday-timedelta(days=1)).isoformat(),
            "timezone": "America/Sao_Paulo", "rows": rows,
            "summary": {
                "orders": sum(x["orders"] for x in rows),
                "product_sales": money(sum(x["products_cents"] for x in days.values())),
                "service_fee": money(sum(x["fee_cents"] for x in days.values())),
                "gross_total": money(sum(x["products_cents"] + x["fee_cents"] for x in days.values())),
            },
            "excluded_unreconciled": skipped,
            "note": "Taxa de serviço destacada, não constitui cálculo de lucro líquido."
        }
