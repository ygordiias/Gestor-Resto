"""Reservas: agenda interna do salão e pedidos de reserva da página pública.

Só funções puras (sem banco). As rotas ficam no server.py.

Regras:
- A reserva guarda nome, telefone, data, hora, nº de pessoas, ambiente,
  mesa (opcional) e observação. Nome e telefone são dados pessoais: ver
  docs/lgpd/inventario-de-dados.md.
- Status: pendente (pedido da página pública) -> confirmada | recusada;
  confirmada -> chegou | cancelada | não compareceu. Recusada, chegou,
  cancelada e não compareceu são finais. Nada é apagado: cada mudança vai
  para o `history` da reserva.
- Conflito de MESA: a mesma mesa com outra reserva confirmada ou "chegou" a
  menos de `conflict_window_minutes` (padrão 90). Reserva sem mesa não entra.
- CAPACIDADE do AMBIENTE: soma as pessoas das reservas pendentes, confirmadas
  e "chegou" do mesmo ambiente a menos da mesma janela. Ambiente sem
  capacidade configurada não tem limite.
- Horário de funcionamento, datas fechadas, tolerância e capacidades vêm das
  configurações (settings `_id: "reservations"`), não do código. Sem horário
  configurado, a página pública fica fechada.
- A "noite de operação" agrupa a madrugada com a noite anterior: sexta com
  fechamento à 01h -> uma reserva às 00h00 de sábado é da noite de sexta.
- Data e hora são as do restaurante (America/Sao_Paulo).
"""
import base64
import hashlib
import hmac
import re
import secrets
from datetime import date, datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    LOCAL_TZ = ZoneInfo("America/Sao_Paulo")
except Exception:  # Windows sem tzdata: o Brasil não tem horário de verão desde 2019
    LOCAL_TZ = timezone(timedelta(hours=-3))

STATUSES = ("pending", "confirmed", "arrived", "cancelled", "no_show", "rejected")
STATUS_LABELS = {"pending": "Pendente", "confirmed": "Confirmada", "arrived": "Chegou", "cancelled": "Cancelada",
                 "no_show": "Não compareceu", "rejected": "Recusada"}
ACTIVE_STATUSES = ("confirmed", "arrived")             # ocupam a MESA
CAPACITY_STATUSES = ("pending", "confirmed", "arrived")  # ocupam o AMBIENTE
# De qual status cada mudança pode partir.
TRANSITIONS = {"confirmed": ("pending",), "rejected": ("pending",),
               "arrived": ("confirmed",), "cancelled": ("confirmed",), "no_show": ("confirmed",)}

AREAS = ("salao", "externa", "calcada")
AREA_LABELS = {"salao": "Salão", "externa": "Área externa", "calcada": "Calçada"}

DEFAULT_WINDOW_MINUTES = 90
MIN_WINDOW_MINUTES = 15
MAX_WINDOW_MINUTES = 480

MAX_NAME = 80
MAX_NOTE = 300
MAX_PEOPLE = 100
MAX_REASON = 200

# Configuração padrão. O horário começa VAZIO: a página pública só abre
# depois que o admin salvar o horário de funcionamento.
DEFAULT_SETTINGS = {
    "conflict_window_minutes": DEFAULT_WINDOW_MINUTES,
    "tolerance_minutes": 40,
    "slot_interval_minutes": 30,
    "last_slot_before_close_minutes": 60,
    "schedule": {str(d): None for d in range(1, 8)},   # 1 = segunda ... 7 = domingo
    "closed_dates": [],
    "capacities": {"salao": None, "externa": 20, "calcada": None},
    "online_enabled": True,
    "online_max_people": 30,
    "online_max_days_ahead": 30,
    "online_min_notice_minutes": 120,
}

# Ambientes que NUNCA ficam sem limite de pessoas (regra do restaurante).
REQUIRED_CAPACITIES = {"externa": 20}

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ReservationError(ValueError):
    """Erro de validação; a mensagem vai para o usuário."""


def now_local() -> datetime:
    return datetime.now(LOCAL_TZ)


# ------------------------------------------------------------ campos
def parse_day(value, label="Data") -> date:
    if not isinstance(value, str) or not _DATE_RE.match(value):
        raise ReservationError(f"{label} inválida (use AAAA-MM-DD)")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ReservationError(f"{label} inválida")


def _time(value, label="Hora") -> str:
    if not isinstance(value, str) or not _TIME_RE.match(value):
        raise ReservationError(f"{label} inválida (use HH:MM)")
    return value


def _minutes(hhmm: str) -> int:
    hh, mm = hhmm.split(":")
    return int(hh) * 60 + int(mm)


def _hhmm(minutes: int) -> str:
    minutes %= 24 * 60
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _text(value, label, max_len, required=False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ReservationError(f"{label} inválido")
    value = " ".join(value.split())
    if required and not value:
        raise ReservationError(f"Informe o {label.lower()}")
    if len(value) > max_len:
        raise ReservationError(f"{label} muito longo (máximo {max_len} caracteres)")
    return value


def phone(value, required=False) -> str:
    """Só os dígitos, com DDD: de 10 a 13 dígitos (com ou sem o 55)."""
    if value is None or value == "":
        if required:
            raise ReservationError("Informe o telefone (WhatsApp) com DDD")
        return ""
    if not isinstance(value, str):
        raise ReservationError("Telefone inválido")
    digits = re.sub(r"\D", "", value)
    if not 10 <= len(digits) <= 13:
        raise ReservationError("Confira o telefone: coloque o DDD e o número, ex.: (16) 99999-9999.")
    return digits


def _people(value, max_people=MAX_PEOPLE) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= max_people:
        raise ReservationError(f"Número de pessoas inválido (de 1 a {max_people})")
    return value


def _area(value) -> str:
    if value not in AREAS:
        raise ReservationError("Escolha o ambiente: Salão, Área externa ou Calçada")
    return value


def normalize(data: dict) -> dict:
    """Formulário INTERNO (equipe): valida e devolve só os campos aceitos."""
    if not isinstance(data, dict):
        raise ReservationError("Dados inválidos")
    day = parse_day(data.get("date"))
    table_id = data.get("table_id") or None
    if table_id is not None and (not isinstance(table_id, str) or not table_id.strip()):
        raise ReservationError("Mesa inválida")
    return {
        "customer_name": _text(data.get("customer_name"), "Nome", MAX_NAME, required=True),
        "customer_phone": phone(data.get("customer_phone")),
        "date": day.isoformat(),
        "time": _time(data.get("time")),
        "people": _people(data.get("people")),
        "area": _area(data.get("area")),
        "table_id": table_id.strip() if table_id else None,
        "note": _text(data.get("note"), "Observação", MAX_NOTE),
    }


# ------------------------------------------------------------ configuração
def _int_in(value, label, low, high) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ReservationError(f"{label} inválido (de {low} a {high})")
    return value


def normalize_window(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not MIN_WINDOW_MINUTES <= value <= MAX_WINDOW_MINUTES:
        raise ReservationError(
            f"Janela de conflito inválida (de {MIN_WINDOW_MINUTES} a {MAX_WINDOW_MINUTES} minutos)")
    return value


def _schedule(value) -> dict:
    if not isinstance(value, dict):
        raise ReservationError("Horário de funcionamento inválido")
    out = {}
    for d in range(1, 8):
        day = value.get(str(d))
        if day is None:
            out[str(d)] = None
            continue
        if not isinstance(day, dict):
            raise ReservationError("Horário de funcionamento inválido")
        opens, closes = _time(day.get("open"), "Abertura"), _time(day.get("close"), "Fechamento")
        if opens == closes:
            raise ReservationError("Abertura e fechamento não podem ser iguais")
        out[str(d)] = {"open": opens, "close": closes}
    return out


def _closed_dates(value) -> list:
    if not isinstance(value, list):
        raise ReservationError("Datas fechadas inválidas")
    return sorted({parse_day(v, "Data fechada").isoformat() for v in value})


def _capacities(value) -> dict:
    if not isinstance(value, dict):
        raise ReservationError("Capacidades inválidas")
    out = {}
    for area in AREAS:
        cap = value.get(area)
        if cap is None:
            # A área externa nunca fica sem limite: campo em branco volta ao padrão (20).
            cap = REQUIRED_CAPACITIES.get(area)
        out[area] = None if cap is None else _int_in(cap, f"Capacidade de {AREA_LABELS[area]}", 1, 1000)
    return out


def normalize_settings(data: dict, current: dict) -> dict:
    """Mescla o que veio com a configuração atual e valida tudo."""
    if not isinstance(data, dict):
        raise ReservationError("Dados inválidos")
    merged = {**current, **{k: v for k, v in data.items() if k in DEFAULT_SETTINGS}}
    online = merged.get("online_enabled")
    if not isinstance(online, bool):
        raise ReservationError("Reservas online: use verdadeiro ou falso")
    return {
        "conflict_window_minutes": normalize_window(merged["conflict_window_minutes"]),
        "tolerance_minutes": _int_in(merged["tolerance_minutes"], "Tolerância", 0, 180),
        "slot_interval_minutes": _int_in(merged["slot_interval_minutes"], "Intervalo entre horários", 10, 120),
        "last_slot_before_close_minutes": _int_in(merged["last_slot_before_close_minutes"],
                                                  "Último horário antes de fechar", 0, 240),
        "schedule": _schedule(merged["schedule"]),
        "closed_dates": _closed_dates(merged["closed_dates"]),
        "capacities": _capacities(merged["capacities"]),
        "online_enabled": online,
        "online_max_people": _int_in(merged["online_max_people"], "Máximo de pessoas online", 1, MAX_PEOPLE),
        "online_max_days_ahead": _int_in(merged["online_max_days_ahead"], "Dias à frente", 0, 365),
        "online_min_notice_minutes": _int_in(merged["online_min_notice_minutes"], "Antecedência mínima", 0, 2880),
    }


def settings_from_doc(doc) -> dict:
    """Configuração salva; campo ausente ou estranho vira o padrão (campo a campo)."""
    doc = doc or {}
    out = {}
    for key, default in DEFAULT_SETTINGS.items():
        try:
            out[key] = normalize_settings({key: doc[key]}, DEFAULT_SETTINGS)[key] if key in doc else default
        except (ReservationError, KeyError, TypeError, ValueError, AttributeError):
            out[key] = default
    return out


def window_from_settings(doc) -> int:
    return settings_from_doc(doc)["conflict_window_minutes"]


# ------------------------------------------------------------ tempo
def starts_at(reservation: dict) -> datetime:
    day = date.fromisoformat(reservation["date"])
    hh, mm = (int(p) for p in reservation["time"].split(":"))
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=LOCAL_TZ)


def neighbor_days(day_iso: str) -> list:
    """O dia e os vizinhos: uma reserva às 23h30 conflita com uma às 00h15."""
    day = date.fromisoformat(day_iso)
    return [(day + timedelta(days=d)).isoformat() for d in (-1, 0, 1)]


def _day_hours(settings: dict, night: date):
    return (settings.get("schedule") or {}).get(str(night.isoweekday()))


def crosses_midnight(hours) -> bool:
    return bool(hours) and _minutes(hours["close"]) <= _minutes(hours["open"])


def night_of(reservation: dict, settings: dict) -> str:
    """Noite de operação: a madrugada (antes do fechamento da noite anterior) fica com a véspera."""
    day = date.fromisoformat(reservation["date"])
    prev = day - timedelta(days=1)
    hours = _day_hours(settings, prev)
    if crosses_midnight(hours) and _minutes(reservation["time"]) < _minutes(hours["close"]):
        return prev.isoformat()
    return day.isoformat()


def slots_for_night(settings: dict, night: date) -> list:
    """Horários oferecidos na noite: [(HH:MM, data do calendário)], em ordem.
    Vazio se a noite estiver fechada (sem horário ou data fechada)."""
    hours = _day_hours(settings, night)
    if not hours or night.isoformat() in (settings.get("closed_dates") or []):
        return []
    start = _minutes(hours["open"])
    end = _minutes(hours["close"])
    if end <= start:
        end += 24 * 60
    last = end - int(settings.get("last_slot_before_close_minutes") or 0)
    step = int(settings.get("slot_interval_minutes") or 30)
    out = []
    t = start
    while t <= last:
        cal = night + timedelta(days=t // (24 * 60))
        out.append((_hhmm(t), cal.isoformat()))
        t += step
    return out


# ------------------------------------------------------------ conflito e capacidade
def conflicts(candidate: dict, others: list, window_minutes: int, ignore_id=None) -> list:
    """Reservas que ocupam a MESA a menos de `window_minutes` da candidata."""
    if not candidate.get("table_id"):
        return []
    start = starts_at(candidate)
    window = timedelta(minutes=window_minutes)
    found = []
    for other in others:
        if other.get("id") == ignore_id or other.get("table_id") != candidate["table_id"]:
            continue
        if other.get("status") not in ACTIVE_STATUSES:
            continue
        if abs(starts_at(other) - start) < window:
            found.append(other)
    found.sort(key=starts_at)
    return found


def area_people(area: str, moment: datetime, others: list, window_minutes: int, ignore_id=None) -> int:
    """Pessoas no ambiente a menos de `window_minutes` de `moment`."""
    window = timedelta(minutes=window_minutes)
    total = 0
    for other in others:
        if other.get("id") == ignore_id or other.get("area") != area:
            continue
        if other.get("status") not in CAPACITY_STATUSES:
            continue
        if abs(starts_at(other) - moment) < window:
            total += int(other.get("people") or 0)
    return total


def capacity_problem(candidate: dict, others: list, settings: dict, ignore_id=None):
    """None se cabe; senão a mensagem para o usuário (sem números)."""
    area = candidate.get("area")
    cap = (settings.get("capacities") or {}).get(area)
    if not area or cap is None:
        return None
    label = AREA_LABELS[area]
    if candidate["people"] > cap:
        return "Para um grupo maior, escolha o salão."
    used = area_people(area, starts_at(candidate), others, settings["conflict_window_minutes"], ignore_id)
    if used + candidate["people"] > cap:
        return f"Não temos lugar na {label} nesse horário. Escolha outro ambiente ou horário."
    return None


def occupancy(reservations: list, settings: dict, night: date) -> list:
    """Para a EQUIPE: pessoas por ambiente em cada horário da noite."""
    slots = slots_for_night(settings, night)
    if not slots:  # noite fechada: usa os horários das reservas que existirem
        slots = sorted({(r["time"], r["date"]) for r in reservations if r.get("status") in CAPACITY_STATUSES},
                       key=lambda s: (s[1], s[0]))
    window = settings["conflict_window_minutes"]
    out = []
    for area in AREAS:
        rows = []
        for hhmm, cal in slots:
            moment = starts_at({"date": cal, "time": hhmm})
            rows.append({"time": hhmm, "date": cal, "people": area_people(area, moment, reservations, window)})
        out.append({"area": area, "label": AREA_LABELS[area], "capacity": settings["capacities"].get(area),
                    "slots": rows})
    return out


def conflict_message(found: list, table_number=None) -> str:
    mesa = f"A mesa {table_number}" if table_number is not None else "A mesa"
    first = found[0]
    return (f"{mesa} já tem reserva às {first['time']} de {first['date'][8:10]}/{first['date'][5:7]} "
            f"({first.get('customer_name') or 'sem nome'}).")


# ------------------------------------------------------------ página pública
PUBLIC_UNAVAILABLE = "No momento não estamos recebendo reservas pelo site. Fale com a gente pelo WhatsApp."


def delivery_only_night(settings: dict, night: date) -> bool:
    """Noite só de delivery (store_hours.py): o site não oferece nem aceita reserva."""
    return night.isoweekday() in (settings.get("delivery_only_days") or [])


def public_calendar(settings: dict, now: datetime) -> list:
    """Noites abertas e horários que o cliente pode escolher agora (já sem os que passaram
    da antecedência mínima). Não depende de nenhuma reserva."""
    if not settings.get("online_enabled"):
        return []
    earliest = now + timedelta(minutes=int(settings.get("online_min_notice_minutes") or 0))
    today = now.date()
    out = []
    for offset in range(-1, int(settings.get("online_max_days_ahead") or 0) + 1):
        night = today + timedelta(days=offset)
        if delivery_only_night(settings, night):
            continue
        times = [hhmm for hhmm, cal in slots_for_night(settings, night)
                 if starts_at({"date": cal, "time": hhmm}) >= earliest]
        if times:
            out.append({"date": night.isoformat(), "times": times})
    return out


def normalize_public(data: dict, settings: dict, now: datetime) -> dict:
    """Formulário PÚBLICO: valida contra o horário de funcionamento e devolve os campos.
    `date` volta como data do calendário (a madrugada vai para o dia seguinte)."""
    if not isinstance(data, dict):
        raise ReservationError("Dados inválidos")
    if not settings.get("online_enabled"):
        raise ReservationError(PUBLIC_UNAVAILABLE)
    name = _text(data.get("customer_name"), "Nome", MAX_NAME, required=True)
    tel = phone(data.get("customer_phone"), required=True)
    max_people = int(settings.get("online_max_people") or MAX_PEOPLE)
    people = data.get("people")
    if isinstance(people, bool) or not isinstance(people, int) or people < 1:
        raise ReservationError("Informe o número de pessoas")
    if people > max_people:
        raise ReservationError(f"Para grupos de mais de {max_people} pessoas, fale com a gente pelo WhatsApp.")
    area = _area(data.get("area"))
    night = parse_day(data.get("date"))
    hhmm = _time(data.get("time"), "Horário")
    if delivery_only_night(settings, night):
        raise ReservationError("Nesse dia atendemos só por delivery. Escolha outra data.")
    slots = dict(slots_for_night(settings, night))
    if not slots:
        raise ReservationError("Não abrimos nesse dia. Escolha outra data.")
    if hhmm not in slots:
        raise ReservationError("Escolha um horário dentro do nosso funcionamento.")
    start = starts_at({"date": slots[hhmm], "time": hhmm})
    if start < now + timedelta(minutes=int(settings.get("online_min_notice_minutes") or 0)):
        raise ReservationError("Esse horário já não está disponível para reserva pelo site. Escolha outro.")
    if night > now.date() + timedelta(days=int(settings.get("online_max_days_ahead") or 0)):
        raise ReservationError("Essa data ainda não está aberta para reservas. Escolha uma data mais próxima.")
    if data.get("consent") is not True:
        raise ReservationError("Para reservar, aceite a política de privacidade.")
    return {
        "customer_name": name,
        "customer_phone": tel,
        "date": slots[hhmm],
        "time": hhmm,
        "people": people,
        "area": area,
        "table_id": None,
        "note": _text(data.get("note"), "Observações", MAX_NOTE),
    }


# Token do formulário: prova que o formulário foi carregado pelo menos
# `min_seconds` antes do envio (robôs enviam na hora). Assinado com a SECRET_KEY.
def make_form_token(key: str, now: datetime) -> str:
    payload = f"{int(now.timestamp())}.{secrets.token_urlsafe(8)}"
    sig = hmac.new(key.encode(), payload.encode(), hashlib.sha256).digest()
    return f"{payload}.{base64.urlsafe_b64encode(sig).decode().rstrip('=')}"


def form_token_age(key: str, token, now: datetime):
    """Idade do token em segundos, ou None se ausente ou adulterado."""
    if not isinstance(token, str) or token.count(".") != 2:
        return None
    issued, nonce, sig = token.split(".")
    expected = hmac.new(key.encode(), f"{issued}.{nonce}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(base64.urlsafe_b64encode(expected).decode().rstrip("="), sig):
        return None
    try:
        return now.timestamp() - int(issued)
    except ValueError:
        return None
