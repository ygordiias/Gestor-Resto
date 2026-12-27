"""Horário de funcionamento da loja: um só, usado pelo delivery/retirada e pelas reservas.

Guardado em settings {_id: "store_hours"} com `schedule` (1 = segunda ... 7 = domingo,
cada dia {"open": "HH:MM", "close": "HH:MM"} ou None = fechado) e `closed_dates`
(AAAA-MM-DD). Fechamento depois da meia-noite vale para a mesma noite
(sexta 19:00 às 01:00 = aberto até 01:00 de sábado). `delivery_only_days` (1 a 7) são os
dias em que a loja abre só para entrega: sem retirada e sem reserva pelo site.

Compatibilidade (rollback): o mesmo horário é espelhado em settings
{_id: "reservations"}, de onde a versão anterior lê. Enquanto "store_hours" não
existir, o horário vem das reservas (o que já foi preenchido não se perde).
"""
from datetime import date, datetime, timedelta

import reservations

DAY_NAMES = {1: "segunda", 2: "terça", 3: "quarta", 4: "quinta", 5: "sexta", 6: "sábado", 7: "domingo"}
LOOKAHEAD_DAYS = 14

HoursError = reservations.ReservationError


def _delivery_only_days(value) -> list:
    if not isinstance(value, list) or any(isinstance(d, bool) or not isinstance(d, int) or not 1 <= d <= 7
                                          for d in value):
        raise HoursError("Dias só de delivery inválidos (use 1 = segunda a 7 = domingo)")
    return sorted(set(value))


def normalize(data: dict) -> dict:
    """Valida e devolve {"schedule", "closed_dates", "delivery_only_days"}; erro vira HoursError com mensagem para o usuário."""
    if not isinstance(data, dict):
        raise HoursError("Dados inválidos")
    return {
        "schedule": reservations._schedule(data.get("schedule")),
        "closed_dates": reservations._closed_dates(data.get("closed_dates") or []),
        "delivery_only_days": _delivery_only_days(data.get("delivery_only_days") or []),
    }


def from_docs(store_doc, reservations_doc) -> dict:
    """Horário salvo: o de "store_hours"; sem ele, o das reservas; sem nada, tudo fechado."""
    for doc in (store_doc, reservations_doc):
        if doc and isinstance(doc.get("schedule"), dict):
            try:
                return normalize({"schedule": doc["schedule"], "closed_dates": doc.get("closed_dates") or [],
                                  "delivery_only_days": doc.get("delivery_only_days") or []})
            except HoursError:
                continue
    return {"schedule": {str(d): None for d in range(1, 8)}, "closed_dates": [], "delivery_only_days": []}


def is_configured(hours: dict) -> bool:
    return any((hours.get("schedule") or {}).values())


def _interval(hours: dict, night: date):
    """(início, fim) da noite `night`, ou None se fechada."""
    day = (hours.get("schedule") or {}).get(str(night.isoweekday()))
    if not day or night.isoformat() in (hours.get("closed_dates") or []):
        return None
    tz = reservations.LOCAL_TZ
    oh, om = (int(p) for p in day["open"].split(":"))
    ch, cm = (int(p) for p in day["close"].split(":"))
    start = datetime(night.year, night.month, night.day, oh, om, tzinfo=tz)
    end = datetime(night.year, night.month, night.day, ch, cm, tzinfo=tz)
    if end <= start:
        end += timedelta(days=1)
    return start, end


def delivery_only(hours: dict, now: datetime = None) -> bool:
    """A noite atual é só de delivery? A madrugada conta como a noite em que abriu; com a
    loja fechada, vale a próxima abertura (é para ela que o cliente está olhando o site)."""
    days = hours.get("delivery_only_days") or []
    if not days:
        return False
    now = (now or reservations.now_local()).astimezone(reservations.LOCAL_TZ)
    for offset in range(-1, LOOKAHEAD_DAYS + 1):
        night = now.date() + timedelta(days=offset)
        span = _interval(hours, night)
        if span and now < span[1]:
            return night.isoweekday() in days
    return now.isoweekday() in days  # sem horário configurado: o dia do calendário


def _when(moment: datetime, now: datetime) -> str:
    hhmm = moment.strftime("%H:%M")
    days = (moment.date() - now.date()).days
    if days == 0:
        return f"hoje às {hhmm}"
    if days == 1:
        return f"amanhã às {hhmm}"
    return f"{DAY_NAMES[moment.isoweekday()]} às {hhmm}"


def status(hours: dict, now: datetime = None) -> dict:
    """Situação da loja agora, com o texto para o cliente.

    Sem horário configurado, `configured` é False e a loja conta como aberta
    (comportamento de antes desta configuração existir).
    """
    now = (now or reservations.now_local()).astimezone(reservations.LOCAL_TZ)
    if not is_configured(hours):
        return {"configured": False, "is_open": True, "label": "", "closes_at": None, "next_open": None}
    today = now.date()
    for night in (today - timedelta(days=1), today):
        span = _interval(hours, night)
        if span and span[0] <= now < span[1]:
            return {"configured": True, "is_open": True,
                    "label": f"Aberto agora · fecha {_when(span[1], now)}",
                    "closes_at": span[1].isoformat(), "next_open": None}
    for offset in range(0, LOOKAHEAD_DAYS + 1):
        span = _interval(hours, today + timedelta(days=offset))
        if span and span[0] > now:
            return {"configured": True, "is_open": False,
                    "label": f"Fechado agora · abre {_when(span[0], now)}",
                    "closes_at": None, "next_open": span[0].isoformat()}
    return {"configured": True, "is_open": False, "label": "Fechado agora", "closes_at": None, "next_open": None}
