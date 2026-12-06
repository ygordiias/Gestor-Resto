"""Financeiro: despesas, folha, recebíveis, saldo informado e relatórios.

Rotas em /api/finance/*, só admin (o superadmin passa pelo require_role). O papel
vem do usuário do JWT lido no banco, nunca de campo enviado pelo cliente.

Coleções novas: expenses, payroll_profiles, receivables, cash_balance_snapshots,
finance_settings; comprovantes no GridFS (bucket "expense_receipts").
Não altera pedidos, pagamentos, caixa nem estoque: os pedidos só são lidos.
Valores gravados em centavos (*_cents); as respostas devolvem reais.
"""
from datetime import date, datetime, timedelta, timezone
import re
import uuid
from typing import Literal, Optional

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from gridfs.errors import NoFile
from motor.motor_asyncio import AsyncIOMotorGridFSBucket
from pydantic import BaseModel, Field, field_validator
from pymongo.errors import DuplicateKeyError

import finance_calc as fc
from operational_modules import detect_photo_type

MAX_RECEIPT_BYTES = 6 * 1024 * 1024
MAX_RANGE_DAYS = 366
MAX_PROJECTION_DAYS = 180
PAGE_MAX = 200
DEFAULT_SETTINGS = {
    "taxa_plataforma_pct": {"ifood": 0.0, "99food": 0.0},
    "prazo_repasse_dias": {"ifood": 30, "99food": 7, "mercado_pago": 1, "outros": 7},
    # Dia da semana (0=segunda .. 6=domingo) em que o 10% da semana anterior é repassado à equipe.
    "repasse_10_dia_semana": 0,
}
# Campos lidos dos pedidos nos relatórios (nada de cliente, endereço ou CPF).
ORDER_FIELDS = {
    "_id": 0, "id": 1, "is_closed": 1, "closed_at": 1, "status": 1, "is_test": 1, "payment_status": 1,
    "is_comp": 1, "total": 1, "service_fee": 1, "delivery_fee": 1, "platform_service_fee": 1,
    "discount": 1, "items": 1, "source": 1, "origin": 1, "platform": 1, "external_source": 1,
    "external_origin_platform": 1, "delivery_type": 1, "payment_method": 1,
}

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _iso_day(v):
    if v is None or v == "":
        return None
    if not isinstance(v, str) or not _DATE_RE.fullmatch(v):
        raise ValueError("Data deve ser AAAA-MM-DD")
    date.fromisoformat(v)
    return v


def _money_cents(v, *, allow_zero=False) -> int:
    c = fc.cents(v)
    if c < 0 or (c == 0 and not allow_zero) or c > 100_000_000:
        raise HTTPException(status_code=422, detail="Valor inválido")
    return c


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _month(value: str | None) -> str:
    value = value or fc.today_local().strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", value):
        raise HTTPException(status_code=422, detail="Mês deve ser AAAA-MM")
    return value


def _range(inicio: str, fim: str) -> tuple[date, date]:
    try:
        a, b = date.fromisoformat(inicio), date.fromisoformat(fim)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Datas devem ser AAAA-MM-DD")
    if b < a:
        raise HTTPException(status_code=422, detail="Fim antes do início")
    if (b - a).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(status_code=422, detail=f"Período máximo de {MAX_RANGE_DAYS} dias")
    return a, b


# ------------------------------------------------------------------ modelos
class Recorrencia(BaseModel):
    frequencia: Literal["mensal", "semanal"]
    dia: int = Field(ge=0, le=31)  # mensal: 1-31; semanal: 0=segunda .. 6=domingo

    @field_validator("dia")
    @classmethod
    def _dia(cls, v, info):
        freq = info.data.get("frequencia")
        if freq == "mensal" and not 1 <= v <= 31:
            raise ValueError("Dia do mês entre 1 e 31")
        if freq == "semanal" and not 0 <= v <= 6:
            raise ValueError("Dia da semana entre 0 (segunda) e 6 (domingo)")
        return v


class ExpenseIn(BaseModel):
    descricao: str = Field(min_length=2, max_length=200)
    categoria: Literal[fc.EXPENSE_CATEGORIES]  # type: ignore[valid-type]
    fornecedor: Optional[str] = Field(default=None, max_length=120)
    valor: float = Field(gt=0, le=1_000_000)
    data_competencia: Optional[str] = None
    data_vencimento: str
    data_pagamento: Optional[str] = None
    forma_pagamento: Optional[str] = Field(default=None, max_length=40)
    numero_nota: Optional[str] = Field(default=None, max_length=60)
    observacao: Optional[str] = Field(default=None, max_length=500)
    recorrente: Optional[Recorrencia] = None

    @field_validator("data_competencia", "data_vencimento", "data_pagamento")
    @classmethod
    def check_dates(cls, v):
        return _iso_day(v)


class ExpensePay(BaseModel):
    data_pagamento: str
    forma_pagamento: Optional[str] = Field(default=None, max_length=40)
    valor: Optional[float] = Field(default=None, gt=0, le=1_000_000)

    @field_validator("data_pagamento")
    @classmethod
    def check_dates(cls, v):
        return _iso_day(v)


class PayrollIn(BaseModel):
    nome: str = Field(min_length=2, max_length=100)
    user_id: Optional[str] = Field(default=None, max_length=64)
    employee_credit_id: Optional[str] = Field(default=None, max_length=64)
    tipo: Literal["mensal", "quinzenal", "diaria"]
    valor: float = Field(gt=0, le=1_000_000)
    dias_pagamento: list[int] = Field(default_factory=lambda: [5], max_length=4)
    dias_semana: list[int] = Field(default_factory=list, max_length=7)
    vale: float = Field(default=0, ge=0, le=1_000_000)
    dia_vale: Optional[int] = Field(default=None, ge=1, le=31)
    ativo: bool = True

    @field_validator("dias_pagamento")
    @classmethod
    def _dp(cls, v):
        if any(not 1 <= d <= 31 for d in v):
            raise ValueError("Dias de pagamento entre 1 e 31")
        return sorted(set(v))

    @field_validator("dias_semana")
    @classmethod
    def _ds(cls, v):
        if any(not 0 <= d <= 6 for d in v):
            raise ValueError("Dias da semana entre 0 (segunda) e 6 (domingo)")
        return sorted(set(v))


class ReceivableIn(BaseModel):
    origem: Literal[fc.RECEIVABLE_ORIGINS]  # type: ignore[valid-type]
    valor: float = Field(gt=0, le=1_000_000)
    data_prevista: str
    referencia: Optional[str] = Field(default=None, max_length=120)

    @field_validator("data_prevista")
    @classmethod
    def check_dates(cls, v):
        return _iso_day(v)


class ReceivableReceive(BaseModel):
    valor_recebido: float = Field(ge=0, le=1_000_000)
    data_recebida: str

    @field_validator("data_recebida")
    @classmethod
    def check_dates(cls, v):
        return _iso_day(v)


class SnapshotIn(BaseModel):
    saldo: float = Field(ge=-10_000_000, le=10_000_000)
    observacao: Optional[str] = Field(default=None, max_length=300)


class SettingsIn(BaseModel):
    taxa_plataforma_pct: dict[Literal["ifood", "99food"], float]
    prazo_repasse_dias: dict[Literal[fc.RECEIVABLE_ORIGINS], int]  # type: ignore[valid-type]
    repasse_10_dia_semana: int = Field(default=0, ge=0, le=6)

    @field_validator("taxa_plataforma_pct")
    @classmethod
    def _pct(cls, v):
        if any(not 0 <= x <= 100 for x in v.values()):
            raise ValueError("Percentual entre 0 e 100")
        return v

    @field_validator("prazo_repasse_dias")
    @classmethod
    def _prazo(cls, v):
        if any(not 0 <= x <= 120 for x in v.values()):
            raise ValueError("Prazo entre 0 e 120 dias")
        return v


# ------------------------------------------------------------------ saída
def _expense_out(e: dict) -> dict:
    out = {k: v for k, v in e.items() if k not in ("_id", "valor_cents", "comprovantes")}
    out["valor"] = fc.money(e.get("valor_cents", 0))
    out["status"] = ("cancelada" if e.get("cancelada") else "paga" if e.get("data_pagamento") else "em_aberto")
    out["comprovantes"] = [{k: c.get(k) for k in ("id", "content_type", "nome", "enviado_por", "enviado_em")}
                           for c in e.get("comprovantes") or []]
    return out


def _payroll_out(p: dict) -> dict:
    out = {k: v for k, v in p.items() if k not in ("_id", "valor_cents", "vale_cents")}
    out["valor"] = fc.money(p.get("valor_cents", 0))
    out["vale"] = fc.money(p.get("vale_cents", 0))
    return out


def _receivable_out(r: dict) -> dict:
    out = {k: v for k, v in r.items() if k not in ("_id", "valor_cents", "valor_liquido_estimado_cents",
                                                    "valor_recebido_cents")}
    out["valor"] = fc.money(r.get("valor_cents", 0))
    est = r.get("valor_liquido_estimado_cents")
    out["valor_liquido_estimado"] = fc.money(est) if est is not None else None
    rec = r.get("valor_recebido_cents")
    out["valor_recebido"] = fc.money(rec) if rec is not None else None
    out["status"] = "recebido" if r.get("data_recebida") else "previsto"
    return out


class _LiveDB:
    """Lê server.db na hora de cada uso (os testes trocam o banco depois do import)."""

    def __init__(self, server_module):
        self._s = server_module

    def __getattr__(self, name):
        return getattr(self._s.db, name)


def register_finance_module(api_router, server_module):
    S = server_module
    db = _LiveDB(S)
    admin_only = S.require_role([S.UserRole.ADMIN])

    def receipts():
        return AsyncIOMotorGridFSBucket(S.db, bucket_name="expense_receipts")

    async def compute_recipe_cost(recipe):
        return await S._compute_recipe_cost(recipe)

    async def settings() -> dict:
        doc = await db.finance_settings.find_one({"_id": "config"}) or {}
        return {
            "taxa_plataforma_pct": {**DEFAULT_SETTINGS["taxa_plataforma_pct"], **(doc.get("taxa_plataforma_pct") or {})},
            "prazo_repasse_dias": {**DEFAULT_SETTINGS["prazo_repasse_dias"], **(doc.get("prazo_repasse_dias") or {})},
            "repasse_10_dia_semana": int(doc.get("repasse_10_dia_semana", DEFAULT_SETTINGS["repasse_10_dia_semana"])),
        }

    def who(user: dict) -> dict:
        return {"id": user.get("id"), "nome": user.get("name")}

    async def get_expense(expense_id: str) -> dict:
        e = await db.expenses.find_one({"id": expense_id}, {"_id": 0})
        if not e:
            raise HTTPException(status_code=404, detail="Despesa não encontrada")
        return e

    async def page(coll, query, sort, skip, limit, out):
        total = await coll.count_documents(query)
        # Uma só chamada de sort com todas as chaves (chamar sort de novo substitui a anterior).
        cursor = coll.find(query, {"_id": 0}).sort(list(sort)).skip(skip).limit(limit)
        rows = await cursor.to_list(length=limit)
        return {"items": [out(r) for r in rows], "total": total, "skip": skip, "limit": limit}

    async def iter_orders(a: date, b: date):
        start, end = fc.utc_bounds(a, b)
        async for o in db.orders.find({"is_closed": True, "closed_at": {"$gte": start, "$lt": end}}, ORDER_FIELDS):
            yield o

    async def receivables_for(order_ids) -> dict:
        out = {}
        ids = list(order_ids)
        for i in range(0, len(ids), 1000):  # $in em lotes
            async for r in db.receivables.find({"order_id": {"$in": ids[i:i + 1000]}}, {"_id": 0}):
                out[r["order_id"]] = r
        return out

    async def load_orders(a: date, b: date):
        orders = [o async for o in iter_orders(a, b)]
        return orders, await receivables_for(o["id"] for o in orders if o.get("id"))

    # ================================================================ configurações
    @api_router.get("/finance/settings")
    async def get_settings(current_user: dict = Depends(admin_only)):
        return await settings()

    @api_router.put("/finance/settings")
    async def put_settings(data: SettingsIn, current_user: dict = Depends(admin_only)):
        await db.finance_settings.update_one(
            {"_id": "config"},
            {"$set": {"taxa_plataforma_pct": data.taxa_plataforma_pct, "prazo_repasse_dias": data.prazo_repasse_dias,
                      "repasse_10_dia_semana": data.repasse_10_dia_semana,
                      "atualizado_por": who(current_user), "atualizado_em": utc_now()}},
            upsert=True)
        return await settings()

    # ================================================================ despesas
    @api_router.post("/finance/expenses")
    async def create_expense(data: ExpenseIn, current_user: dict = Depends(admin_only)):
        doc = data.model_dump()
        doc.pop("valor")
        doc.update({
            "id": str(uuid.uuid4()), "valor_cents": _money_cents(data.valor),
            "data_competencia": data.data_competencia or data.data_vencimento,
            "recorrente": data.recorrente.model_dump() if data.recorrente else None,
            # Despesa recorrente é o modelo: os lançamentos saem em generate-month.
            "is_modelo": bool(data.recorrente), "cancelada": False, "comprovantes": [],
            "criado_por": who(current_user), "criado_em": utc_now(),
        })
        if doc["is_modelo"]:
            doc["data_pagamento"] = None
        await db.expenses.insert_one(dict(doc))
        return _expense_out(doc)

    @api_router.get("/finance/expenses")
    async def list_expenses(
        status: Optional[Literal["em_aberto", "paga", "cancelada", "modelos"]] = None,
        categoria: Optional[str] = None,
        vencimento_ate: Optional[str] = None,
        inicio: Optional[str] = None, fim: Optional[str] = None,
        skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=PAGE_MAX),
        current_user: dict = Depends(admin_only),
    ):
        q: dict = {"is_modelo": True} if status == "modelos" else {"is_modelo": {"$ne": True}}
        if status == "em_aberto":
            q.update({"data_pagamento": None, "cancelada": {"$ne": True}})
        elif status == "paga":
            q.update({"data_pagamento": {"$ne": None}, "cancelada": {"$ne": True}})
        elif status == "cancelada":
            q["cancelada"] = True
        if categoria:
            if categoria not in fc.EXPENSE_CATEGORIES:
                raise HTTPException(status_code=422, detail="Categoria inválida")
            q["categoria"] = categoria
        try:
            if vencimento_ate:
                q["data_vencimento"] = {"$lte": _iso_day(vencimento_ate)}
            if inicio or fim:
                a, b = _range(inicio or fim, fim or inicio)
                q["data_competencia"] = {"$gte": a.isoformat(), "$lte": b.isoformat()}
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        return await page(db.expenses, q, [("data_vencimento", 1), ("id", 1)], skip, limit, _expense_out)

    @api_router.put("/finance/expenses/{expense_id}")
    async def update_expense(expense_id: str, data: ExpenseIn, current_user: dict = Depends(admin_only)):
        e = await get_expense(expense_id)
        if e.get("cancelada"):
            raise HTTPException(status_code=409, detail="Despesa cancelada não pode ser editada")
        if bool(data.recorrente) != bool(e.get("is_modelo")):
            raise HTTPException(status_code=422, detail="Não é possível transformar lançamento em recorrente (ou o contrário)")
        upd = data.model_dump()
        upd.pop("valor")
        upd.update({"valor_cents": _money_cents(data.valor),
                    "data_competencia": data.data_competencia or data.data_vencimento,
                    "recorrente": data.recorrente.model_dump() if data.recorrente else None,
                    "atualizado_por": who(current_user), "atualizado_em": utc_now()})
        await db.expenses.update_one({"id": expense_id}, {"$set": upd})
        return _expense_out(await get_expense(expense_id))

    @api_router.post("/finance/expenses/{expense_id}/pay")
    async def pay_expense(expense_id: str, data: ExpensePay, current_user: dict = Depends(admin_only)):
        e = await get_expense(expense_id)
        if e.get("is_modelo") or e.get("cancelada"):
            raise HTTPException(status_code=409, detail="Modelo recorrente ou despesa cancelada não é paga")
        upd = {"data_pagamento": data.data_pagamento, "pago_por": who(current_user), "pago_em": utc_now()}
        if data.forma_pagamento:
            upd["forma_pagamento"] = data.forma_pagamento
        if data.valor is not None:
            upd["valor_cents"] = _money_cents(data.valor)
        res = await db.expenses.update_one({"id": expense_id, "data_pagamento": None}, {"$set": upd})
        if res.modified_count != 1:
            raise HTTPException(status_code=409, detail="Despesa já está paga")
        return _expense_out(await get_expense(expense_id))

    @api_router.post("/finance/expenses/{expense_id}/cancel")
    async def cancel_expense(expense_id: str, current_user: dict = Depends(admin_only)):
        await get_expense(expense_id)
        await db.expenses.update_one({"id": expense_id}, {"$set": {
            "cancelada": True, "cancelado_por": who(current_user), "cancelado_em": utc_now()}})
        return _expense_out(await get_expense(expense_id))

    @api_router.post("/finance/expenses/{expense_id}/receipts")
    async def upload_receipt(expense_id: str, arquivo: UploadFile = File(...),
                             current_user: dict = Depends(admin_only)):
        """Cada envio cria um comprovante novo; nenhum existente é sobrescrito."""
        await get_expense(expense_id)
        raw = await arquivo.read(MAX_RECEIPT_BYTES + 1)
        await arquivo.close()
        if not raw or len(raw) > MAX_RECEIPT_BYTES:
            raise HTTPException(status_code=413, detail="Arquivo vazio ou maior que 6 MB")
        content_type = "application/pdf" if raw.startswith(b"%PDF-") else detect_photo_type(raw)
        if not content_type:
            raise HTTPException(status_code=422, detail="Comprovante inválido. Use JPG, PNG, WebP ou PDF")
        rid = str(uuid.uuid4())
        now = utc_now()
        file_id = await receipts().upload_from_stream(
            f"expense-{expense_id}-{rid}", raw,
            metadata={"expense_id": expense_id, "receipt_id": rid, "content_type": content_type,
                      "uploaded_by": current_user.get("id"), "uploaded_at": now})
        entry = {"id": rid, "file_id": str(file_id), "content_type": content_type,
                 "nome": (arquivo.filename or "")[:120], "enviado_por": who(current_user), "enviado_em": now}
        await db.expenses.update_one({"id": expense_id}, {"$push": {"comprovantes": entry}})
        return _expense_out(await get_expense(expense_id))

    @api_router.get("/finance/expenses/{expense_id}/receipts/{receipt_id}")
    async def download_receipt(expense_id: str, receipt_id: str, current_user: dict = Depends(admin_only)):
        e = await get_expense(expense_id)
        entry = next((c for c in e.get("comprovantes") or [] if c.get("id") == receipt_id), None)
        if not entry:
            raise HTTPException(status_code=404, detail="Comprovante não encontrado")
        try:
            stream = await receipts().open_download_stream(ObjectId(entry["file_id"]))
            data = await stream.read()
        except (InvalidId, NoFile):
            raise HTTPException(status_code=404, detail="Arquivo do comprovante não encontrado")
        return Response(content=data, media_type=entry["content_type"],
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    # ================================================================ folha
    async def check_links(data: PayrollIn):
        if data.user_id and not await db.users.find_one({"id": data.user_id}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=422, detail="Usuário não encontrado")
        if data.employee_credit_id and not await db.employee_credit_employees.find_one(
                {"id": data.employee_credit_id}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=422, detail="Funcionário do crédito não encontrado")
        if data.tipo == "diaria" and not data.dias_semana:
            raise HTTPException(status_code=422, detail="Informe os dias da semana trabalhados")

    def payroll_doc(data: PayrollIn) -> dict:
        doc = data.model_dump()
        doc["valor_cents"] = _money_cents(doc.pop("valor"))
        doc["vale_cents"] = _money_cents(doc.pop("vale"), allow_zero=True)
        return doc

    @api_router.get("/finance/payroll/profiles")
    async def list_profiles(skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=PAGE_MAX),
                            current_user: dict = Depends(admin_only)):
        return await page(db.payroll_profiles, {}, [("nome", 1), ("id", 1)], skip, limit, _payroll_out)

    @api_router.post("/finance/payroll/profiles")
    async def create_profile(data: PayrollIn, current_user: dict = Depends(admin_only)):
        await check_links(data)
        doc = {**payroll_doc(data), "id": str(uuid.uuid4()), "criado_por": who(current_user), "criado_em": utc_now()}
        await db.payroll_profiles.insert_one(dict(doc))
        return _payroll_out(doc)

    @api_router.put("/finance/payroll/profiles/{profile_id}")
    async def update_profile(profile_id: str, data: PayrollIn, current_user: dict = Depends(admin_only)):
        await check_links(data)
        res = await db.payroll_profiles.update_one({"id": profile_id}, {"$set": {
            **payroll_doc(data), "atualizado_por": who(current_user), "atualizado_em": utc_now()}})
        if res.matched_count != 1:
            raise HTTPException(status_code=404, detail="Perfil não encontrado")
        return _payroll_out(await db.payroll_profiles.find_one({"id": profile_id}, {"_id": 0}))

    async def credit_outstanding(employee_credit_id: str, month: str) -> int:
        """Saldo em aberto do crédito de funcionário até o mês (só leitura, sem baixa)."""
        total = 0
        async for acc in db.employee_credit_accounts.find(
                {"employee_id": employee_credit_id, "month": {"$lte": month}},
                {"_id": 0, "charged_cents": 1, "paid_cents": 1}):
            total += max(0, int(acc.get("charged_cents", 0)) - int(acc.get("paid_cents", 0)))
        return total

    @api_router.get("/finance/payroll")
    async def payroll_month(mes: Optional[str] = None, current_user: dict = Depends(admin_only)):
        """Folha do mês: lançamentos gerados e abatimento sugerido do crédito (sem baixa automática)."""
        month = _month(mes)
        first, last = fc.month_days(month)[0].isoformat(), fc.month_days(month)[-1].isoformat()
        rows = []
        async for p in db.payroll_profiles.find({}, {"_id": 0}).sort("nome", 1):
            entries = [_expense_out(e) async for e in db.expenses.find(
                {"payroll_profile_id": p["id"], "data_vencimento": {"$gte": first, "$lte": last}},
                {"_id": 0}).sort("data_vencimento", 1)]
            credit = await credit_outstanding(p["employee_credit_id"], month) if p.get("employee_credit_id") else 0
            active = [e for e in entries if e["status"] != "cancelada"]
            rows.append({
                "perfil": _payroll_out(p), "lancamentos": entries,
                "total_mes": round(sum(e["valor"] for e in active), 2),
                "em_aberto": round(sum(e["valor"] for e in active if e["status"] == "em_aberto"), 2),
                "abatimento_credito_sugerido": fc.money(credit),
            })
        return {"mes": month, "funcionarios": rows,
                "total_mes": round(sum(r["total_mes"] for r in rows), 2),
                "total_abatimento_sugerido": round(sum(r["abatimento_credito_sugerido"] for r in rows), 2),
                "aviso": "O abatimento do crédito é só sugestão: nada é descontado nem baixado automaticamente."}

    # ================================================================ geração do mês
    async def upsert_generated(key: str, doc: dict) -> bool:
        try:
            res = await db.expenses.update_one({"origem_chave": key}, {"$setOnInsert": {**doc, "origem_chave": key}},
                                               upsert=True)
        except DuplicateKeyError:
            return False
        return bool(getattr(res, "upserted_id", None))

    @api_router.post("/finance/generate-month")
    async def generate_month(mes: Optional[str] = None, current_user: dict = Depends(admin_only)):
        """Cria despesas recorrentes e folha do mês. Rodar de novo não duplica (origem_chave única)."""
        month = _month(mes)
        now, author = utc_now(), who(current_user)
        created = {"recorrentes": 0, "folha": 0}
        async for m in db.expenses.find({"is_modelo": True, "cancelada": {"$ne": True}}, {"_id": 0}):
            for d in fc.recurring_dates(m.get("recorrente") or {}, month):
                doc = {k: m.get(k) for k in ("descricao", "categoria", "fornecedor", "forma_pagamento", "observacao")}
                doc.update({"id": str(uuid.uuid4()), "valor_cents": m["valor_cents"],
                            "data_competencia": d.isoformat(), "data_vencimento": d.isoformat(),
                            "data_pagamento": None, "numero_nota": None, "recorrente": None, "is_modelo": False,
                            "cancelada": False, "comprovantes": [], "modelo_id": m["id"],
                            "criado_por": author, "criado_em": now, "gerado_automaticamente": True})
                if await upsert_generated(f"rec:{m['id']}:{d.isoformat()}", doc):
                    created["recorrentes"] += 1
        async for p in db.payroll_profiles.find({"ativo": True}, {"_id": 0}):
            for e in fc.payroll_entries(p, month):
                label = {"salario": "Salário", "vale": "Vale", "diaria": "Diária"}[e["tipo"]]
                doc = {"id": str(uuid.uuid4()), "descricao": f"{label} - {p['nome']}",
                       "categoria": "extras_freelancer" if p["tipo"] == "diaria" else "folha",
                       "fornecedor": p["nome"], "valor_cents": e["valor_cents"],
                       "data_competencia": e["data"].isoformat(), "data_vencimento": e["data"].isoformat(),
                       "data_pagamento": None, "forma_pagamento": None, "numero_nota": None, "observacao": None,
                       "recorrente": None, "is_modelo": False, "cancelada": False, "comprovantes": [],
                       "payroll_profile_id": p["id"], "folha_tipo": e["tipo"],
                       "criado_por": author, "criado_em": now, "gerado_automaticamente": True}
                if await upsert_generated(e["chave"], doc):
                    created["folha"] += 1
        sync = await sync_receivables_impl(current_user)
        return {"mes": month, "criados": created, "recebiveis_criados": sync["criados"]}

    # ================================================================ recebíveis
    async def sync_receivables_impl(current_user: dict) -> dict:
        cfg = await settings()
        created = 0
        async for o in db.orders.find({"settlement_status": "pending_platform", "is_closed": True}, ORDER_FIELDS):
            if fc.is_excluded(o) or o.get("is_comp") or not o.get("id"):
                continue
            origin = fc.receivable_origin(o)
            gross = fc.cents(o.get("total"))
            fee = fc.pct_of(gross, cfg["taxa_plataforma_pct"].get(origin, 0)) if origin in fc.PLATFORMS else 0
            day = fc.local_day(o.get("closed_at")) or fc.today_local()
            doc = {"id": str(uuid.uuid4()), "origem": origin, "valor_cents": gross,
                   "valor_liquido_estimado_cents": gross - fee,
                   "data_prevista": (day + timedelta(days=int(cfg["prazo_repasse_dias"].get(origin, 7)))).isoformat(),
                   "data_venda": day.isoformat(), "data_recebida": None, "valor_recebido_cents": None,
                   "order_id": o["id"], "referencia": f"pedido {o['id']}",
                   "criado_por": who(current_user), "criado_em": utc_now(), "gerado_automaticamente": True}
            try:
                res = await db.receivables.update_one({"order_id": o["id"]}, {"$setOnInsert": doc}, upsert=True)
                created += 1 if getattr(res, "upserted_id", None) else 0
            except DuplicateKeyError:
                pass
        return {"criados": created}

    @api_router.post("/finance/receivables/sync")
    async def sync_receivables(current_user: dict = Depends(admin_only)):
        """Cria um recebível por pedido pending_platform (sem duplicar). Não altera o pedido."""
        return await sync_receivables_impl(current_user)

    @api_router.post("/finance/receivables")
    async def create_receivable(data: ReceivableIn, current_user: dict = Depends(admin_only)):
        c = _money_cents(data.valor)
        doc = {"id": str(uuid.uuid4()), "origem": data.origem, "valor_cents": c, "valor_liquido_estimado_cents": c,
               "data_prevista": data.data_prevista, "data_recebida": None, "valor_recebido_cents": None,
               "order_id": None, "referencia": data.referencia,
               "criado_por": who(current_user), "criado_em": utc_now()}
        await db.receivables.insert_one(dict(doc))
        return _receivable_out(doc)

    @api_router.get("/finance/receivables")
    async def list_receivables(
        status: Optional[Literal["previsto", "recebido"]] = None,
        origem: Optional[str] = None,
        skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=PAGE_MAX),
        current_user: dict = Depends(admin_only),
    ):
        q: dict = {}
        if status == "previsto":
            q["data_recebida"] = None
        elif status == "recebido":
            q["data_recebida"] = {"$ne": None}
        if origem:
            if origem not in fc.RECEIVABLE_ORIGINS:
                raise HTTPException(status_code=422, detail="Origem inválida")
            q["origem"] = origem
        return await page(db.receivables, q, [("data_prevista", 1), ("id", 1)], skip, limit, _receivable_out)

    @api_router.post("/finance/receivables/{receivable_id}/receive")
    async def receive(receivable_id: str, data: ReceivableReceive, current_user: dict = Depends(admin_only)):
        """Baixa com o valor real: substitui a taxa estimada nos relatórios."""
        res = await db.receivables.update_one(
            {"id": receivable_id, "data_recebida": None},
            {"$set": {"data_recebida": data.data_recebida, "valor_recebido_cents": _money_cents(data.valor_recebido, allow_zero=True),
                      "recebido_por": who(current_user), "recebido_em": utc_now()}})
        if res.matched_count != 1:
            exists = await db.receivables.find_one({"id": receivable_id}, {"_id": 0, "id": 1})
            raise HTTPException(status_code=409 if exists else 404,
                                detail="Recebível já baixado" if exists else "Recebível não encontrado")
        return _receivable_out(await db.receivables.find_one({"id": receivable_id}, {"_id": 0}))

    # ================================================================ saldo informado
    @api_router.post("/finance/cash-balance")
    async def add_snapshot(data: SnapshotIn, current_user: dict = Depends(admin_only)):
        """Só inclusão: um saldo novo nunca apaga o anterior."""
        doc = {"id": str(uuid.uuid4()), "saldo_cents": fc.cents(data.saldo),
               "observacao": data.observacao, "informado_em": utc_now(), "autor": who(current_user)}
        await db.cash_balance_snapshots.insert_one(dict(doc))
        return {**{k: v for k, v in doc.items() if k != "saldo_cents"}, "saldo": fc.money(doc["saldo_cents"])}

    @api_router.get("/finance/cash-balance")
    async def list_snapshots(skip: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=PAGE_MAX),
                             current_user: dict = Depends(admin_only)):
        def out(s):
            return {**{k: v for k, v in s.items() if k != "saldo_cents"}, "saldo": fc.money(s.get("saldo_cents", 0))}
        return await page(db.cash_balance_snapshots, {}, [("informado_em", -1)], skip, limit, out)

    # ================================================================ relatórios
    @api_router.get("/finance/reports/sales_summary")
    async def report_sales_summary(inicio: str, fim: str, current_user: dict = Depends(admin_only)):
        a, b = _range(inicio, fim)
        orders, recs = await load_orders(a, b)
        cfg = await settings()
        return {"inicio": a.isoformat(), "fim": b.isoformat(), "fuso": "America/Sao_Paulo",
                **fc.sales_summary(orders, cfg["taxa_plataforma_pct"], recs),
                "taxas_plataforma_pct": cfg["taxa_plataforma_pct"],
                "nota": ("Receita líquida = venda de produtos - taxa de plataforma (sem 10% e sem entrega). "
                         "Taxa de entrega é receita de entrega, sem custo de motoboy. Cortesia, desconto e "
                         "promoção não entram no faturamento.")}

    async def product_rows(a: date, b: date) -> dict:
        rows = {}
        async for o in iter_orders(a, b):
            if fc.is_excluded(o):
                continue
            for it in o.get("items") or []:
                if it.get("status") == "cancelled":
                    continue
                key = it.get("product_id") or it.get("product_name") or "?"
                r = rows.setdefault(key, {"product_id": it.get("product_id"), "produto": it.get("product_name"),
                                          "quantidade": 0, "quantidade_cortesia": 0, "receita_cents": 0})
                q = int(it.get("quantity") or 0)
                if o.get("is_comp") or it.get("is_courtesy"):
                    r["quantidade_cortesia"] += q
                else:
                    r["quantidade"] += q
                    r["receita_cents"] += fc.cents(it.get("unit_price")) * q
        return rows

    @api_router.get("/finance/reports/sales_by_product")
    async def report_sales_by_product(inicio: str, fim: str, skip: int = Query(0, ge=0),
                                      limit: int = Query(50, ge=1, le=PAGE_MAX),
                                      current_user: dict = Depends(admin_only)):
        a, b = _range(inicio, fim)
        rows = sorted((await product_rows(a, b)).values(), key=lambda r: (-r["receita_cents"], r["produto"] or ""))
        items = [{**{k: v for k, v in r.items() if k != "receita_cents"}, "receita": fc.money(r["receita_cents"])}
                 for r in rows[skip:skip + limit]]
        return {"inicio": a.isoformat(), "fim": b.isoformat(), "items": items, "total": len(rows),
                "skip": skip, "limit": limit, "receita_total": fc.money(sum(r["receita_cents"] for r in rows))}

    @api_router.get("/finance/reports/purchases")
    async def report_purchases(inicio: str, fim: str, skip: int = Query(0, ge=0),
                               limit: int = Query(50, ge=1, le=PAGE_MAX), current_user: dict = Depends(admin_only)):
        """Compras de insumos = despesas da categoria insumos (por data de competência)."""
        a, b = _range(inicio, fim)
        q = {"categoria": "insumos", "is_modelo": {"$ne": True}, "cancelada": {"$ne": True},
             "data_competencia": {"$gte": a.isoformat(), "$lte": b.isoformat()}}
        by_supplier, total = {}, 0
        async for e in db.expenses.find(q, {"_id": 0, "fornecedor": 1, "valor_cents": 1}):
            name = e.get("fornecedor") or "(sem fornecedor)"
            by_supplier[name] = by_supplier.get(name, 0) + int(e.get("valor_cents", 0))
            total += int(e.get("valor_cents", 0))
        listing = await page(db.expenses, q, [("data_competencia", 1), ("id", 1)], skip, limit, _expense_out)
        return {"inicio": a.isoformat(), "fim": b.isoformat(), **listing, "valor_total": fc.money(total),
                "por_fornecedor": [{"fornecedor": k, "valor": fc.money(v)}
                                   for k, v in sorted(by_supplier.items(), key=lambda x: -x[1])]}

    @api_router.get("/finance/reports/cmv")
    async def report_cmv(inicio: str, fim: str, skip: int = Query(0, ge=0),
                         limit: int = Query(50, ge=1, le=PAGE_MAX), current_user: dict = Depends(admin_only)):
        """CMV teórico do período: quantidade vendida (inclusive cortesia) x custo atual da ficha (receita)."""
        a, b = _range(inicio, fim)
        rows = await product_rows(a, b)
        ids = [r["product_id"] for r in rows.values() if r["product_id"]]
        recipes = {}
        for i in range(0, len(ids), 1000):
            async for rc in db.recipes.find({"product_id": {"$in": ids[i:i + 1000]}}, {"_id": 0}):
                recipes[rc["product_id"]] = rc
        out, cmv_total, sales_total, missing = [], 0, 0, []
        for r in rows.values():
            recipe = recipes.get(r["product_id"])
            unit_cost = fc.cents((await compute_recipe_cost(recipe))["total_cost"]) if recipe else None
            q_all = r["quantidade"] + r["quantidade_cortesia"]
            cost = unit_cost * q_all if unit_cost is not None else None
            sales_total += r["receita_cents"]
            if cost is None:
                missing.append(r["produto"])
            else:
                cmv_total += cost
            out.append({"product_id": r["product_id"], "produto": r["produto"], "quantidade": r["quantidade"],
                        "quantidade_cortesia": r["quantidade_cortesia"], "receita": fc.money(r["receita_cents"]),
                        "custo_unitario": fc.money(unit_cost) if unit_cost is not None else None,
                        "cmv": fc.money(cost) if cost is not None else None, "tem_ficha": recipe is not None})
        out.sort(key=lambda r: (r["tem_ficha"], -(r["cmv"] or 0)))
        return {"inicio": a.isoformat(), "fim": b.isoformat(), "items": out[skip:skip + limit], "total": len(out),
                "skip": skip, "limit": limit, "cmv_total": fc.money(cmv_total), "receita_produtos": fc.money(sales_total),
                "cmv_pct": round(cmv_total / sales_total * 100, 1) if sales_total else None,
                "cmv_parcial": bool(missing), "produtos_sem_ficha": sorted(p or "?" for p in missing),
                "nota": "Custo pelo valor atual do estoque; produtos sem ficha técnica ficam fora (CMV parcial)."}

    @api_router.get("/finance/reports/expenses_by_category")
    async def report_expenses_by_category(inicio: str, fim: str, current_user: dict = Depends(admin_only)):
        a, b = _range(inicio, fim)
        cats = {c: {"total": 0, "pago": 0, "em_aberto": 0, "lancamentos": 0} for c in fc.EXPENSE_CATEGORIES}
        async for e in db.expenses.find(
                {"is_modelo": {"$ne": True}, "cancelada": {"$ne": True},
                 "data_competencia": {"$gte": a.isoformat(), "$lte": b.isoformat()}},
                {"_id": 0, "categoria": 1, "valor_cents": 1, "data_pagamento": 1}):
            c = cats.setdefault(e.get("categoria") or "outros", {"total": 0, "pago": 0, "em_aberto": 0, "lancamentos": 0})
            v = int(e.get("valor_cents", 0))
            c["total"] += v
            c["lancamentos"] += 1
            c["pago" if e.get("data_pagamento") else "em_aberto"] += v
        rows = [{"categoria": k, "lancamentos": v["lancamentos"], "total": fc.money(v["total"]),
                 "pago": fc.money(v["pago"]), "em_aberto": fc.money(v["em_aberto"])} for k, v in cats.items()]
        return {"inicio": a.isoformat(), "fim": b.isoformat(), "categorias": rows,
                "total": fc.money(sum(v["total"] for v in cats.values()))}

    @api_router.get("/finance/reports/growth")
    async def report_growth(granularidade: Literal["mensal", "semanal"] = "mensal",
                            periodos: int = Query(6, ge=2, le=24), ate: Optional[str] = None,
                            current_user: dict = Depends(admin_only)):
        try:
            ref = date.fromisoformat(ate) if ate else fc.today_local()
        except ValueError:
            raise HTTPException(status_code=422, detail="Data deve ser AAAA-MM-DD")
        periods = fc.periods_back(ref, granularidade, periodos)
        orders, recs = await load_orders(periods[0][1], periods[-1][2])
        cfg = await settings()
        gross, net = fc.daily_totals(orders, cfg["taxa_plataforma_pct"], recs)
        return {"granularidade": granularidade, "periodos": fc.growth(gross, net, periods),
                "nota": "Entrada líquida = receita líquida + taxa de entrega. Variação contra o período anterior."}

    @api_router.get("/finance/reports/cash_projection")
    async def report_cash_projection(ate: str, current_user: dict = Depends(admin_only)):
        snap = await db.cash_balance_snapshots.find({}, {"_id": 0}).sort("informado_em", -1).limit(1).to_list(1)
        if not snap:
            raise HTTPException(status_code=409, detail="Informe o saldo atual antes de projetar o caixa")
        snap = snap[0]
        snap_day = fc.local_day(snap["informado_em"])
        try:
            until = date.fromisoformat(ate)
        except ValueError:
            raise HTTPException(status_code=422, detail="Data deve ser AAAA-MM-DD")
        if until <= snap_day or (until - snap_day).days > MAX_PROJECTION_DAYS:
            raise HTTPException(status_code=422,
                                detail=f"A data deve ser depois do saldo informado e até {MAX_PROJECTION_DAYS} dias")
        cfg = await settings()
        # 8 semanas antes do saldo informado (médias) + o próprio dia (10% real ainda não repassado).
        orders, recs = await load_orders(snap_day - timedelta(days=56), snap_day)
        daily = fc.daily_components(orders, cfg["taxa_plataforma_pct"], recs)
        avg = fc.weekday_average(fc.component(daily, "liquida"), snap_day, 8)
        delivery_avg = fc.weekday_average(fc.component(daily, "entrega"), snap_day, 8)
        service_avg = fc.weekday_average(fc.component(daily, "servico"), snap_day, 8)
        # O módulo do 10% (financial_modules) não grava repasses: o valor de cada semana
        # (segunda a domingo) é calculado aqui, com 10% real até o saldo e previsto depois.
        payouts = fc.service_fee_payouts(fc.component(daily, "servico"), service_avg, snap_day, until,
                                         cfg["repasse_10_dia_semana"])
        receivables = [{"data_prevista": r["data_prevista"],
                        "valor_cents": r.get("valor_liquido_estimado_cents", r.get("valor_cents", 0))}
                       async for r in db.receivables.find(
                           {"data_recebida": None, "data_prevista": {"$lte": until.isoformat()}},
                           {"_id": 0, "data_prevista": 1, "valor_cents": 1, "valor_liquido_estimado_cents": 1})]
        expenses = [e async for e in db.expenses.find(
            {"is_modelo": {"$ne": True}, "cancelada": {"$ne": True}, "data_pagamento": None,
             "data_vencimento": {"$lte": until.isoformat()}},
            {"_id": 0, "data_vencimento": 1, "valor_cents": 1})]
        result = fc.cash_projection(snap["saldo_cents"], snap_day, until, avg, receivables, expenses,
                                    delivery_avg=delivery_avg, service_avg=service_avg, service_payouts=payouts)
        days_old = (fc.today_local() - snap_day).days
        return {**result, "snapshot": {"informado_em": snap["informado_em"], "autor": snap.get("autor"),
                                       "saldo": fc.money(snap["saldo_cents"])},
                "media_vendas_dia_semana": {str(k): fc.money(v) for k, v in avg.items()},
                "media_entrega_dia_semana": {str(k): fc.money(v) for k, v in delivery_avg.items()},
                "media_taxa_servico_dia_semana": {str(k): fc.money(v) for k, v in service_avg.items()},
                "repasses_10": [{"data": p["data"], "semana_inicio": p["semana_inicio"], "valor": fc.money(p["valor_cents"])}
                                for p in payouts],
                "repasse_10_dia_semana": cfg["repasse_10_dia_semana"],
                "aviso_snapshot_antigo": days_old > 3,
                "nota": ("Entradas previstas = médias por dia da semana nas 8 semanas antes do saldo informado: "
                         "receita líquida, taxa de entrega e 10%. O 10% sai no repasse semanal (semana de segunda "
                         "a domingo, paga no dia configurado da semana seguinte). Recebíveis e despesas atrasados "
                         "entram no primeiro dia.")}
