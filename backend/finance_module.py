"""Financeiro: despesas, folha, recebíveis, saldo informado e relatórios.

Rotas em /api/finance/*, só admin (o superadmin passa pelo require_role). O papel
vem do usuário do JWT lido no banco, nunca de campo enviado pelo cliente.

Coleções novas: expenses, payroll_profiles, receivables, cash_balance_snapshots,
finance_settings, finance_audit; comprovantes no GridFS (bucket "expense_receipts").
Nada é apagado: exclusão é lógica (cancelada + motivo) e toda edição vira um
registro em finance_audit (quem, quando, valor antigo e novo).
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
import nota_compra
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


class CodigoNota(BaseModel):
    codigo: str = Field(min_length=10, max_length=3000)


class ItemNota(BaseModel):
    nome: str = Field(min_length=1, max_length=120)
    quantidade: float = Field(ge=0, le=1_000_000)
    unidade: str = Field(default="", max_length=10)
    valor_unitario: float = Field(ge=0, le=1_000_000)
    valor_total: float = Field(ge=0, le=1_000_000)


class CompraIn(BaseModel):
    """Compra com nota. `descricao` diz do que é o gasto; `tipo` é a categoria simples."""
    tipo: Literal[tuple(nota_compra.TIPOS)]  # type: ignore[valid-type]
    descricao: str = Field(min_length=2, max_length=200)
    valor: float = Field(gt=0, le=1_000_000)
    data_compra: str
    fornecedor: Optional[str] = Field(default=None, max_length=120)
    chave: Optional[str] = Field(default=None, max_length=60)
    itens: list[ItemNota] = Field(default_factory=list, max_length=nota_compra.MAX_ITENS)
    pago: bool = True
    data_vencimento: Optional[str] = None  # só quando ainda não foi pago
    forma_pagamento: Optional[str] = Field(default=None, max_length=40)

    @field_validator("data_compra", "data_vencimento")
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


class MotivoIn(BaseModel):
    motivo: str = Field(min_length=4, max_length=300)


class ExpenseEdit(BaseModel):
    """Edição parcial de lançamento não pago: só os campos enviados mudam."""
    descricao: Optional[str] = Field(default=None, min_length=2, max_length=200)
    categoria: Optional[Literal[fc.EXPENSE_CATEGORIES]] = None  # type: ignore[valid-type]
    fornecedor: Optional[str] = Field(default=None, max_length=120)
    valor: Optional[float] = Field(default=None, gt=0, le=1_000_000)
    data_competencia: Optional[str] = None
    data_vencimento: Optional[str] = None
    forma_pagamento: Optional[str] = Field(default=None, max_length=40)
    numero_nota: Optional[str] = Field(default=None, max_length=60)
    observacao: Optional[str] = Field(default=None, max_length=500)
    recorrente: Optional[Recorrencia] = None  # só em modelo recorrente

    @field_validator("data_competencia", "data_vencimento")
    @classmethod
    def check_dates(cls, v):
        return _iso_day(v)


class PayrollUpdate(PayrollIn):
    # True: recalcula as contas de folha EM ABERTO do mês atual em diante. Pagas nunca mudam.
    atualizar_contas_em_aberto: bool = False


class DeactivateIn(BaseModel):
    motivo: str = Field(min_length=4, max_length=300)
    cancelar_contas_em_aberto: bool = False


class ReceivableEdit(BaseModel):
    valor: Optional[float] = Field(default=None, gt=0, le=1_000_000)
    data_prevista: Optional[str] = None
    taxa_pct: Optional[float] = Field(default=None, ge=0, le=100)

    @field_validator("data_prevista")
    @classmethod
    def check_dates(cls, v):
        return _iso_day(v)


# Campos acompanhados na auditoria; *_cents aparecem em reais com o nome sem o sufixo.
EXPENSE_AUDIT_FIELDS = ("descricao", "categoria", "categoria_compra", "fornecedor", "valor_cents", "data_competencia",
                        "data_vencimento", "data_pagamento", "forma_pagamento", "numero_nota", "observacao",
                        "recorrente", "cancelada")
PAYROLL_AUDIT_FIELDS = ("nome", "user_id", "employee_credit_id", "tipo", "valor_cents", "dias_pagamento",
                        "dias_semana", "vale_cents", "dia_vale", "ativo")
RECEIVABLE_AUDIT_FIELDS = ("valor_cents", "valor_liquido_estimado_cents", "data_prevista", "taxa_pct")


def _audit_value(field, value):
    return fc.money(value) if field.endswith("_cents") and value is not None else value


def audit_changes(before: dict, after: dict, fields) -> list[dict]:
    """[{campo, antes, depois}] só dos campos que mudaram."""
    out = []
    for f in fields:
        a, b = before.get(f), after.get(f, before.get(f))
        if a != b:
            name = f[:-6] if f.endswith("_cents") else f
            out.append({"campo": name, "antes": _audit_value(f, a), "depois": _audit_value(f, b)})
    return out


# ------------------------------------------------------------------ saída
def _expense_out(e: dict) -> dict:
    out = {k: v for k, v in e.items() if k not in ("_id", "valor_cents", "comprovantes", "itens_nota")}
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

    async def audit(entidade: str, entidade_id: str, acao: str, user: dict, mudancas=None, motivo=None, extra=None):
        """Registro de auditoria: só inclusão, nunca alterado nem apagado."""
        await db.finance_audit.insert_one({
            "id": str(uuid.uuid4()), "entidade": entidade, "entidade_id": entidade_id, "acao": acao,
            "mudancas": mudancas or [], "motivo": motivo, "por": who(user), "em": utc_now(), **(extra or {})})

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

    async def apply_expense_edit(e: dict, upd: dict, current_user: dict) -> dict:
        """Edita lançamento NÃO pago e não cancelado, registrando antes/depois na auditoria."""
        if e.get("cancelada"):
            raise HTTPException(status_code=409, detail="Lançamento cancelado não pode ser editado")
        if e.get("data_pagamento"):
            raise HTTPException(status_code=409, detail="Lançamento pago não pode ser editado: reabra com motivo antes")
        if "recorrente" in upd and bool(upd["recorrente"]) != bool(e.get("is_modelo")):
            raise HTTPException(status_code=422, detail="Não é possível transformar lançamento em recorrente (ou o contrário)")
        if e.get("categoria_compra") and upd.get("categoria", e["categoria"]) != e["categoria"]:
            upd["categoria_compra"] = None  # a categoria simples (carne, pão...) deixou de valer
        mudancas = audit_changes(e, upd, EXPENSE_AUDIT_FIELDS)
        if not mudancas:
            return _expense_out(e)
        res = await db.expenses.update_one(
            {"id": e["id"], "data_pagamento": None, "cancelada": {"$ne": True}},
            {"$set": {**upd, "atualizado_por": who(current_user), "atualizado_em": utc_now()}})
        if res.matched_count != 1:  # pago ou cancelado entre a leitura e a gravação
            raise HTTPException(status_code=409, detail="O lançamento mudou (pago ou cancelado). Confira e tente de novo")
        await audit("expense", e["id"], "editar", current_user, mudancas)
        return _expense_out(await get_expense(e["id"]))

    @api_router.put("/finance/expenses/{expense_id}")
    async def update_expense(expense_id: str, data: ExpenseIn, current_user: dict = Depends(admin_only)):
        e = await get_expense(expense_id)
        upd = data.model_dump()
        upd.pop("valor")
        upd.pop("data_pagamento", None)  # pagamento só pela rota /pay
        upd.update({"valor_cents": _money_cents(data.valor),
                    "data_competencia": data.data_competencia or data.data_vencimento,
                    "recorrente": data.recorrente.model_dump() if data.recorrente else None})
        return await apply_expense_edit(e, upd, current_user)

    @api_router.patch("/finance/expenses/{expense_id}")
    async def patch_expense(expense_id: str, data: ExpenseEdit, current_user: dict = Depends(admin_only)):
        """Edita só os campos enviados (valor, vencimento, categoria, descrição, fornecedor, nota...)."""
        e = await get_expense(expense_id)
        upd = data.model_dump(exclude_unset=True)
        for required in ("descricao", "categoria", "valor", "data_vencimento"):
            if required in upd and upd[required] is None:
                raise HTTPException(status_code=422, detail=f"{required} não pode ficar vazio")
        if "valor" in upd:
            upd["valor_cents"] = _money_cents(upd.pop("valor"))
        if "data_competencia" in upd and not upd["data_competencia"]:
            upd["data_competencia"] = upd.get("data_vencimento") or e.get("data_vencimento")
        if "recorrente" in upd and upd["recorrente"] is not None:
            upd["recorrente"] = data.recorrente.model_dump()
        return await apply_expense_edit(e, upd, current_user)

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
    async def cancel_expense(expense_id: str, data: MotivoIn, current_user: dict = Depends(admin_only)):
        """Exclusão lógica de lançamento NÃO pago: fica no banco como cancelado, com motivo.

        Cancelado sai das contas a vencer, dos relatórios e da projeção.
        """
        e = await get_expense(expense_id)
        if e.get("cancelada"):
            raise HTTPException(status_code=409, detail="Lançamento já está cancelado")
        if e.get("data_pagamento"):
            raise HTTPException(status_code=409, detail="Lançamento pago não pode ser excluído: reabra com motivo antes")
        res = await db.expenses.update_one(
            {"id": expense_id, "data_pagamento": None, "cancelada": {"$ne": True}},
            {"$set": {"cancelada": True, "cancelamento_motivo": data.motivo,
                      "cancelado_por": who(current_user), "cancelado_em": utc_now()}})
        if res.matched_count != 1:
            raise HTTPException(status_code=409, detail="O lançamento mudou (pago ou cancelado). Confira e tente de novo")
        await audit("expense", expense_id, "cancelar", current_user,
                    [{"campo": "cancelada", "antes": False, "depois": True}], data.motivo)
        return _expense_out(await get_expense(expense_id))

    @api_router.post("/finance/expenses/{expense_id}/reopen")
    async def reopen_expense(expense_id: str, data: MotivoIn, current_user: dict = Depends(admin_only)):
        """Estorna o pagamento (volta a "em aberto") com motivo. O pagamento anterior fica no histórico."""
        e = await get_expense(expense_id)
        if e.get("cancelada"):
            raise HTTPException(status_code=409, detail="Lançamento cancelado não pode ser reaberto")
        if not e.get("data_pagamento"):
            raise HTTPException(status_code=409, detail="Lançamento não está pago")
        estorno = {"data_pagamento": e["data_pagamento"], "forma_pagamento": e.get("forma_pagamento"),
                   "valor": fc.money(e.get("valor_cents", 0)), "pago_por": e.get("pago_por"),
                   "pago_em": e.get("pago_em"), "motivo": data.motivo,
                   "estornado_por": who(current_user), "estornado_em": utc_now()}
        res = await db.expenses.update_one(
            {"id": expense_id, "data_pagamento": e["data_pagamento"], "cancelada": {"$ne": True}},
            {"$set": {"data_pagamento": None, "pago_por": None, "pago_em": None},
             "$push": {"estornos": estorno}})
        if res.matched_count != 1:
            raise HTTPException(status_code=409, detail="O lançamento mudou. Confira e tente de novo")
        await audit("expense", expense_id, "reabrir", current_user,
                    [{"campo": "data_pagamento", "antes": e["data_pagamento"], "depois": None}], data.motivo)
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

    # ================================================================ notas de compra
    async def nota_ja_lancada(chave: str) -> dict | None:
        return await db.expenses.find_one({"chave_nota": chave, "cancelada": False}, {"_id": 0})

    def ler_ou_422(codigo: str) -> dict:
        try:
            return nota_compra.ler_codigo(codigo)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    @api_router.post("/finance/purchases/scan")
    async def scan_purchase(data: CodigoNota, current_user: dict = Depends(admin_only)):
        """Lê o QR ou a chave e devolve o que deu para preencher. Não grava nada."""
        lido = ler_ou_422(data.codigo)
        out = {k: lido[k] for k in ("chave", "modelo", "cnpj", "numero_nota", "valor", "data")}
        out.update({"fornecedor": None, "tipo_sugerido": None, "itens": [], "ja_lancada": None, "consultada": False})
        repetida = await nota_ja_lancada(lido["chave"])
        if repetida:
            out["ja_lancada"] = {"descricao": repetida["descricao"], "valor": fc.money(repetida["valor_cents"]),
                                 "data": repetida["data_competencia"], "por": (repetida.get("criado_por") or {}).get("nome")}
            return out
        anterior = await db.expenses.find({"cnpj_fornecedor": lido["cnpj"], "cancelada": False}, {"_id": 0}) \
            .sort("criado_em", -1).limit(1).to_list(1)
        if anterior:  # loja conhecida: nome e categoria da última compra
            out["fornecedor"] = anterior[0].get("fornecedor")
            out["tipo_sugerido"] = anterior[0].get("categoria_compra")
        pagina = await nota_compra.consultar_sefaz(lido)
        if pagina:
            out.update({"consultada": True, "valor": pagina["valor"], "data": pagina["data"] or out["data"],
                        "fornecedor": out["fornecedor"] or pagina["fornecedor"], "itens": pagina["itens"]})
        return out

    @api_router.post("/finance/purchases")
    async def create_purchase(data: CompraIn, current_user: dict = Depends(admin_only)):
        """Grava a compra como despesa. A mesma nota não entra duas vezes (409)."""
        if not data.pago and not data.data_vencimento:
            raise HTTPException(status_code=422, detail="Informe o vencimento da nota que ainda não foi paga")
        if data.data_compra > fc.today_local().isoformat():
            raise HTTPException(status_code=422, detail="A data da compra não pode ser no futuro")
        lido = ler_ou_422(data.chave) if data.chave else None
        if lido and await nota_ja_lancada(lido["chave"]):
            raise HTTPException(status_code=409, detail="Essa nota já foi lançada")
        now = utc_now()
        doc = {
            "id": str(uuid.uuid4()), "origem": "compra", "descricao": data.descricao.strip(),
            "categoria": nota_compra.TIPOS[data.tipo][1], "categoria_compra": data.tipo,
            "fornecedor": (data.fornecedor or "").strip() or None, "valor_cents": _money_cents(data.valor),
            "data_competencia": data.data_compra,
            "data_vencimento": data.data_compra if data.pago else data.data_vencimento,
            "data_pagamento": data.data_compra if data.pago else None,
            "forma_pagamento": data.forma_pagamento, "numero_nota": lido["numero_nota"] if lido else None,
            "observacao": None, "recorrente": None, "is_modelo": False, "cancelada": False, "comprovantes": [],
            "itens_nota": [i.model_dump() for i in data.itens],
            "criado_por": who(current_user), "criado_em": now,
        }
        if data.pago:
            doc.update({"pago_por": who(current_user), "pago_em": now})
        if lido:
            doc.update({"chave_nota": lido["chave"], "cnpj_fornecedor": lido["cnpj"]})
        try:
            await db.expenses.insert_one(dict(doc))
        except DuplicateKeyError:  # dois aparelhos salvando a mesma nota
            raise HTTPException(status_code=409, detail="Essa nota já foi lançada")
        return _expense_out(doc)

    @api_router.get("/finance/purchases")
    async def list_purchases(mes: Optional[str] = None, skip: int = Query(0, ge=0),
                             limit: int = Query(50, ge=1, le=PAGE_MAX), current_user: dict = Depends(admin_only)):
        """Compras do mês: total por categoria simples e as notas, da mais nova para a mais antiga."""
        month = _month(mes)
        days = fc.month_days(month)
        q = {"origem": "compra", "cancelada": False,
             "data_competencia": {"$gte": days[0].isoformat(), "$lte": days[-1].isoformat()}}
        por_tipo = {}
        async for e in db.expenses.find(q, {"_id": 0, "categoria_compra": 1, "valor_cents": 1}):
            t = por_tipo.setdefault(e.get("categoria_compra") or "outros", {"total": 0, "notas": 0})
            t["total"] += int(e.get("valor_cents", 0))
            t["notas"] += 1
        listing = await page(db.expenses, q, [("data_competencia", -1), ("criado_em", -1)], skip, limit,
                             lambda e: {**_expense_out(e), "itens": e.get("itens_nota") or []})
        return {"mes": month, **listing, "valor_total": fc.money(sum(t["total"] for t in por_tipo.values())),
                "por_tipo": [{"tipo": k, "nome": nota_compra.TIPOS.get(k, ("Outros",))[0], "notas": v["notas"],
                              "total": fc.money(v["total"])}
                             for k, v in sorted(por_tipo.items(), key=lambda x: -x[1]["total"])]}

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
    async def update_profile(profile_id: str, data: PayrollUpdate, current_user: dict = Depends(admin_only)):
        """Edita o cadastro. Com atualizar_contas_em_aberto, recalcula as contas EM ABERTO do mês atual
        em diante (pagas nunca mudam). Desativar/reativar: rotas próprias (com motivo)."""
        before = await get_profile(profile_id)
        await check_links(data)
        upd = payroll_doc(data)
        upd.pop("atualizar_contas_em_aberto", None)
        upd["ativo"] = before.get("ativo", True)  # ativo só muda pelas rotas de desativar/reativar
        mudancas = audit_changes(before, upd, PAYROLL_AUDIT_FIELDS)
        if mudancas:
            await db.payroll_profiles.update_one({"id": profile_id}, {"$set": {
                **upd, "atualizado_por": who(current_user), "atualizado_em": utc_now()}})
            await audit("payroll_profile", profile_id, "editar", current_user, mudancas)
        after = await get_profile(profile_id)
        recalc = None
        if data.atualizar_contas_em_aberto:
            recalc = await recalc_payroll(after, current_user, "Cadastro da folha alterado")
        return {**_payroll_out(after), "recalculo": recalc}

    def payroll_expense_doc(p: dict, e: dict, author: dict, now: str) -> dict:
        label = {"salario": "Salário", "vale": "Vale", "diaria": "Diária"}[e["tipo"]]
        return {"id": str(uuid.uuid4()), "descricao": f"{label} - {p['nome']}",
                "categoria": "extras_freelancer" if p["tipo"] == "diaria" else "folha",
                "fornecedor": p["nome"], "valor_cents": e["valor_cents"],
                "data_competencia": e["data"].isoformat(), "data_vencimento": e["data"].isoformat(),
                "data_pagamento": None, "forma_pagamento": None, "numero_nota": None, "observacao": None,
                "recorrente": None, "is_modelo": False, "cancelada": False, "comprovantes": [],
                "payroll_profile_id": p["id"], "folha_tipo": e["tipo"],
                "criado_por": author, "criado_em": now, "gerado_automaticamente": True}

    def current_month_start() -> str:
        return fc.today_local().replace(day=1).isoformat()

    async def recalc_payroll(p: dict, current_user: dict, motivo: str) -> dict:
        """Recalcula as contas de folha do mês atual em diante para o perfil `p`.

        Só mexe em conta EM ABERTO (ou cancelada automaticamente por recálculo/desativação):
        - mesma chave: atualiza o valor (e a descrição);
        - chave que deixou de existir: cancela com motivo (cancelamento automático);
        - chave nova: cria a conta, mas só se o mês não tiver nenhuma conta paga deste perfil.
        Conta paga nunca muda. Perfil inativo: as contas em aberto são canceladas.
        """
        first = current_month_start()
        months = set()
        async for e in db.expenses.find(
                {"payroll_profile_id": p["id"], "data_vencimento": {"$gte": first}, "data_pagamento": None,
                 "$or": [{"cancelada": {"$ne": True}}, {"cancelamento_automatico": True}]},
                {"_id": 0, "data_vencimento": 1}):
            months.add(e["data_vencimento"][:7])
        result = {"atualizadas": 0, "canceladas": 0, "criadas": 0, "reativadas": 0, "avisos": []}
        now, author = utc_now(), who(current_user)
        for month in sorted(months):
            days = fc.month_days(month)
            docs = [e async for e in db.expenses.find(
                {"payroll_profile_id": p["id"],
                 "data_vencimento": {"$gte": days[0].isoformat(), "$lte": days[-1].isoformat()}}, {"_id": 0})]
            paid = [e for e in docs if e.get("data_pagamento") and not e.get("cancelada")]
            new = {x["chave"]: x for x in fc.payroll_entries(p, month)} if p.get("ativo") else {}
            by_key = {e.get("origem_chave"): e for e in docs if e.get("origem_chave")}
            for e in docs:
                if e.get("data_pagamento"):
                    continue  # paga: nunca muda
                key = e.get("origem_chave")
                manual_cancel = e.get("cancelada") and not e.get("cancelamento_automatico")
                if manual_cancel:
                    continue  # cancelada à mão: decisão do usuário, fica como está
                if key in new:
                    target = payroll_expense_doc(p, new[key], author, now)
                    upd = {"valor_cents": target["valor_cents"], "descricao": target["descricao"],
                           "fornecedor": target["fornecedor"], "categoria": target["categoria"]}
                    action = "reativar" if e.get("cancelada") else "editar"
                    if e.get("cancelada"):
                        upd.update({"cancelada": False, "cancelamento_automatico": False})
                    mudancas = audit_changes(e, upd, EXPENSE_AUDIT_FIELDS)
                    if mudancas:
                        await db.expenses.update_one({"id": e["id"], "data_pagamento": None}, {"$set": upd})
                        await audit("expense", e["id"], action, current_user, mudancas, motivo,
                                    {"origem": "recalculo_folha", "payroll_profile_id": p["id"]})
                        result["reativadas" if action == "reativar" else "atualizadas"] += 1
                elif not e.get("cancelada"):
                    if paid:
                        result["avisos"].append(f"{e['data_vencimento']}: conta em aberto mantida (mês com conta paga)")
                        continue
                    await db.expenses.update_one({"id": e["id"], "data_pagamento": None}, {"$set": {
                        "cancelada": True, "cancelamento_automatico": True, "cancelamento_motivo": motivo,
                        "cancelado_por": author, "cancelado_em": now}})
                    await audit("expense", e["id"], "cancelar", current_user,
                                [{"campo": "cancelada", "antes": False, "depois": True}], motivo,
                                {"origem": "recalculo_folha", "payroll_profile_id": p["id"]})
                    result["canceladas"] += 1
            for key, entry in new.items():
                if key in by_key:
                    continue
                if paid:
                    result["avisos"].append(f"{entry['data'].isoformat()}: conta nova não criada (mês com conta paga)")
                    continue
                doc = payroll_expense_doc(p, entry, author, now)
                if await upsert_generated(key, doc):
                    await audit("expense", doc["id"], "criar", current_user,
                                [{"campo": "valor", "antes": None, "depois": fc.money(doc["valor_cents"])}], motivo,
                                {"origem": "recalculo_folha", "payroll_profile_id": p["id"]})
                    result["criadas"] += 1
        return result

    async def get_profile(profile_id: str) -> dict:
        p = await db.payroll_profiles.find_one({"id": profile_id}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=404, detail="Perfil não encontrado")
        return p

    @api_router.get("/finance/payroll/profiles/{profile_id}/open-entries")
    async def profile_open_entries(profile_id: str, current_user: dict = Depends(admin_only)):
        """Contas de folha em aberto do mês atual em diante (a tela pergunta antes de atualizar)."""
        await get_profile(profile_id)
        rows = [e async for e in db.expenses.find(
            {"payroll_profile_id": profile_id, "data_vencimento": {"$gte": current_month_start()},
             "data_pagamento": None, "cancelada": {"$ne": True}},
            {"_id": 0, "data_vencimento": 1, "valor_cents": 1})]
        return {"quantidade": len(rows), "total": fc.money(sum(r["valor_cents"] for r in rows)),
                "meses": sorted({r["data_vencimento"][:7] for r in rows})}

    @api_router.post("/finance/payroll/profiles/{profile_id}/deactivate")
    async def deactivate_profile(profile_id: str, data: DeactivateIn, current_user: dict = Depends(admin_only)):
        """Desativa sem apagar: não entra mais na geração do mês. Opcional: cancela as contas em aberto."""
        p = await get_profile(profile_id)
        if not p.get("ativo"):
            raise HTTPException(status_code=409, detail="Funcionário já está desativado")
        await db.payroll_profiles.update_one({"id": profile_id}, {"$set": {
            "ativo": False, "desativado_por": who(current_user), "desativado_em": utc_now(),
            "desativacao_motivo": data.motivo}})
        await audit("payroll_profile", profile_id, "desativar", current_user,
                    [{"campo": "ativo", "antes": True, "depois": False}], data.motivo)
        recalc = None
        if data.cancelar_contas_em_aberto:
            recalc = await recalc_payroll({**p, "ativo": False}, current_user, f"Funcionário desativado: {data.motivo}")
        return {**_payroll_out(await get_profile(profile_id)), "recalculo": recalc}

    @api_router.post("/finance/payroll/profiles/{profile_id}/activate")
    async def activate_profile(profile_id: str, current_user: dict = Depends(admin_only)):
        """Reativa e devolve as contas canceladas automaticamente na desativação (só as em aberto)."""
        p = await get_profile(profile_id)
        if p.get("ativo"):
            raise HTTPException(status_code=409, detail="Funcionário já está ativo")
        await db.payroll_profiles.update_one({"id": profile_id}, {"$set": {
            "ativo": True, "reativado_por": who(current_user), "reativado_em": utc_now()}})
        await audit("payroll_profile", profile_id, "reativar", current_user,
                    [{"campo": "ativo", "antes": False, "depois": True}])
        recalc = await recalc_payroll({**p, "ativo": True}, current_user, "Funcionário reativado")
        return {**_payroll_out(await get_profile(profile_id)), "recalculo": recalc}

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
                doc = payroll_expense_doc(p, e, author, now)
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
                   "taxa_pct": float(cfg["taxa_plataforma_pct"].get(origin, 0)) if origin in fc.PLATFORMS else 0.0,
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
               "taxa_pct": 0.0, "order_id": None, "referencia": data.referencia,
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

    @api_router.patch("/finance/receivables/{receivable_id}")
    async def edit_receivable(receivable_id: str, data: ReceivableEdit, current_user: dict = Depends(admin_only)):
        """Edita valor, data prevista e taxa (%) enquanto não houver baixa. A taxa editada vale no
        relatório de vendas até a baixa com o valor real."""
        r = await db.receivables.find_one({"id": receivable_id}, {"_id": 0})
        if not r:
            raise HTTPException(status_code=404, detail="Recebível não encontrado")
        if r.get("data_recebida"):
            raise HTTPException(status_code=409, detail="Recebível já baixado não pode ser editado")
        sent = data.model_dump(exclude_unset=True)
        if any(sent.get(k) is None for k in sent):
            raise HTTPException(status_code=422, detail="Informe valores, não vazios")
        valor = _money_cents(sent["valor"]) if "valor" in sent else int(r.get("valor_cents", 0))
        if "taxa_pct" in sent:
            pct = float(sent["taxa_pct"])
        elif r.get("taxa_pct") is not None:
            pct = float(r["taxa_pct"])
        else:  # recebível antigo, sem taxa gravada: deduz pela estimativa
            base = int(r.get("valor_cents", 0)) or 1
            pct = round((base - int(r.get("valor_liquido_estimado_cents", base))) / base * 100, 4)
        upd = {"valor_cents": valor, "valor_liquido_estimado_cents": valor - fc.pct_of(valor, pct),
               "data_prevista": sent.get("data_prevista", r.get("data_prevista")), "taxa_pct": pct}
        if "taxa_pct" in sent:
            upd["taxa_pct_editada"] = True
        mudancas = audit_changes(r, upd, RECEIVABLE_AUDIT_FIELDS)
        if mudancas:
            res = await db.receivables.update_one(
                {"id": receivable_id, "data_recebida": None},
                {"$set": {**upd, "atualizado_por": who(current_user), "atualizado_em": utc_now()}})
            if res.matched_count != 1:
                raise HTTPException(status_code=409, detail="Recebível já baixado não pode ser editado")
            await audit("receivable", receivable_id, "editar", current_user, mudancas)
        return _receivable_out(await db.receivables.find_one({"id": receivable_id}, {"_id": 0}))

    # ================================================================ histórico
    @api_router.get("/finance/audit")
    async def list_audit(entidade: Optional[Literal["expense", "payroll_profile", "receivable"]] = None,
                         entidade_id: Optional[str] = Query(default=None, max_length=64),
                         skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=PAGE_MAX),
                         current_user: dict = Depends(admin_only)):
        """Histórico de alterações do Financeiro, mais recente primeiro."""
        q: dict = {}
        if entidade:
            q["entidade"] = entidade
        if entidade_id:
            q["entidade_id"] = entidade_id
        return await page(db.finance_audit, q, [("em", -1), ("id", 1)], skip, limit, lambda x: x)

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

    async def cmv_rows(a: date, b: date):
        """(linhas por produto, CMV, venda dos produtos, produtos sem ficha), valores em centavos."""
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
        return out, cmv_total, sales_total, missing

    @api_router.get("/finance/reports/result")
    async def report_result(mes: Optional[str] = None, current_user: dict = Depends(admin_only)):
        """Está dando lucro? Vendas do mês contra CMV, compras com nota e as contas da casa.

        Mês atual: vendas e compras até hoje, e as contas do mês (aluguel, folha...) na
        proporção dos dias que já passaram. 10% e taxa de entrega ficam fora da conta.
        """
        month = _month(mes)
        days, hoje = fc.month_days(month), fc.today_local()
        if days[0] > hoje:
            raise HTTPException(status_code=422, detail="Esse mês ainda não começou")
        a, fim_mes = days[0], days[-1]
        b = min(fim_mes, hoje)
        cfg = await settings()
        orders, recs = await load_orders(a, b)
        vendas = fc.sales_summary(orders, cfg["taxa_plataforma_pct"], recs)
        linhas, cmv, venda_total, _ = await cmv_rows(a, b)
        sem_custo = [r for r in linhas if not r["cmv"]]  # sem ficha, ou ficha com custo zerado no estoque
        com_ficha = venda_total - sum(fc.cents(r["receita"]) for r in sem_custo)
        por_cat = {}
        async for e in db.expenses.find(
                {"is_modelo": {"$ne": True}, "cancelada": {"$ne": True},
                 "data_competencia": {"$gte": a.isoformat(), "$lte": fim_mes.isoformat()}},
                {"_id": 0, "categoria": 1, "valor_cents": 1, "data_competencia": 1}):
            cat = e.get("categoria") or "outros"
            if cat in ("insumos", "taxas_plataforma") and e["data_competencia"] > b.isoformat():
                continue
            por_cat[cat] = por_cat.get(cat, 0) + int(e.get("valor_cents", 0))
        compras = por_cat.pop("insumos", 0)
        receita = fc.cents(vendas["total"]["venda_produtos"])
        # Taxa das plataformas pode estar nas vendas e também lançada como despesa: vale a maior, uma vez só.
        taxa = max(fc.cents(vendas["total"]["taxa_plataforma"]), por_cat.pop("taxas_plataforma", 0))
        contas_mes = sum(por_cat.values())
        contas = round(contas_mes * b.day / len(days))
        res = fc.month_result(receita, taxa, compras, cmv, com_ficha, venda_total, contas)
        avisos = []
        for cat, frase in (("folha", "Folha não foi lançada"), ("aluguel", "Aluguel não foi lançado"),
                           ("energia", "Energia não foi lançada")):
            if not por_cat.get(cat):
                avisos.append(f"{frase} neste mês: o lucro pode estar aparecendo maior do que é.")
        if not compras:
            avisos.append("Nenhuma compra de insumo lançada no período: lance as notas para comparar com o CMV.")
        elif res["lucro_compras_cents"] is None and receita > 0:
            avisos.append(f"As compras lançadas são menos de {fc.COMPRAS_MINIMAS}% da venda: parece que faltam notas, "
                          "por isso ainda não entram na resposta.")
        if sem_custo:
            avisos.append(f"{len(sem_custo)} produto(s) vendido(s) sem custo na ficha técnica: "
                          + ("o CMV deles é estimado." if res["cmv_estimado_cents"] is not None
                             else "ainda não dá para usar o CMV."))
        if not taxa and any(vendas["por_canal"][c]["pedidos"] for c in fc.PLATFORMS):
            avisos.append("Houve venda por iFood ou 99 com taxa zero: confira a taxa em Recebíveis.")
        diferenca = compras - res["cmv_estimado_cents"] if compras and res["cmv_estimado_cents"] is not None else None
        return {"mes": month, "inicio": a.isoformat(), "fim": b.isoformat(), "mes_fechado": hoje > fim_mes,
                **{(k[:-6] if k.endswith("_cents") else k):
                   (fc.money(v) if k.endswith("_cents") and v is not None else v) for k, v in res.items()},
                "receita": fc.money(receita), "taxa_plataforma": fc.money(taxa), "compras": fc.money(compras),
                "contas": fc.money(contas), "contas_mes": fc.money(contas_mes),
                "contas_por_categoria": [{"categoria": k, "total": fc.money(v)}
                                         for k, v in sorted(por_cat.items(), key=lambda x: -x[1]) if v],
                "diferenca_compras_cmv": fc.money(diferenca) if diferenca is not None else None,
                "fora_da_conta": {"taxa_servico": vendas["total"]["taxa_servico"],
                                  "taxa_entrega": vendas["total"]["taxa_entrega"]},
                "produtos_sem_custo": sorted(r["produto"] or "?" for r in sem_custo)[:50],
                "avisos": avisos}

    @api_router.get("/finance/reports/cmv")
    async def report_cmv(inicio: str, fim: str, skip: int = Query(0, ge=0),
                         limit: int = Query(50, ge=1, le=PAGE_MAX), current_user: dict = Depends(admin_only)):
        """CMV teórico do período: quantidade vendida (inclusive cortesia) x custo atual da ficha (receita)."""
        a, b = _range(inicio, fim)
        out, cmv_total, sales_total, missing = await cmv_rows(a, b)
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
