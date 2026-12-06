"""Número do pedido no Gestor ("Nº 152"), por dia de operação.

Todo pedido criado (mesa/comanda, balcão, online lançado no caixa, site e
NostFood) recebe `order_number` (1, 2, 3…) e `business_date` (AAAA-MM-DD).

Dia de operação: a loja fica aberta até ~01h, então o contador NÃO vira à
meia-noite. Ele vira no horário `business_day_start_hour` (Configurações ›
Operação; padrão 5, no fuso de São Paulo). Um pedido às 00:40 do dia 6
continua a numeração do dia 5.

O contador é atômico (`order_counters`, `_id: "order_number:<data>"`, com
`$inc`): dois pedidos ao mesmo tempo nunca recebem o mesmo número. O par
(business_date, order_number) tem índice único (db_indexes.py). Se a criação
de um pedido falhar depois de pegar o número, ele é pulado (buraco aceito).
"""
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from pymongo import ReturnDocument

SAO_PAULO = ZoneInfo("America/Sao_Paulo")
DEFAULT_START_HOUR = 5
SETTING_KEY = "business_day_start_hour"


def valid_start_hour(value) -> Optional[int]:
    """Hora inteira de 0 a 23, ou None se inválida."""
    if isinstance(value, bool):
        return None
    try:
        hour = int(value)
    except (TypeError, ValueError):
        return None
    if hour != value and not (isinstance(value, str) and value.strip().isdigit()):
        return None  # 5.5 não vale
    return hour if 0 <= hour <= 23 else None


def business_date(now: datetime, start_hour: int = DEFAULT_START_HOUR) -> str:
    """Data de operação de um instante: antes da virada conta como o dia anterior."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    local = now.astimezone(SAO_PAULO)
    if local.hour < start_hour:
        local -= timedelta(days=1)
    return local.date().isoformat()


async def start_hour(db) -> int:
    ops = await db.settings.find_one({"_id": "operations"}, {"_id": 0, SETTING_KEY: 1})
    hour = valid_start_hour((ops or {}).get(SETTING_KEY))
    return DEFAULT_START_HOUR if hour is None else hour


async def assign(db, now: Optional[datetime] = None) -> dict:
    """Pega o próximo número do dia de operação. Devolve os campos a gravar no pedido."""
    day = business_date(now or datetime.now(timezone.utc), await start_hour(db))
    counter = await db.order_counters.find_one_and_update(
        {"_id": f"order_number:{day}"},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return {"order_number": int(counter["seq"]), "business_date": day}
