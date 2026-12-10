"""Reservas: agenda interna do salão.

Só funções puras (sem banco). As rotas ficam no server.py.

Regras:
- A reserva guarda nome, telefone (opcional), data, hora, nº de pessoas,
  mesa (opcional) e observação. Nome e telefone são dados pessoais: ver
  docs/lgpd/inventario-de-dados.md.
- Status: confirmada -> chegou | cancelada | não compareceu. Os três últimos
  são finais. Nada é apagado: cada mudança vai para o `history` da reserva.
- Conflito: a mesma mesa com outra reserva ativa (confirmada ou chegou) a
  menos de `conflict_window_minutes` de distância (padrão 90, configurável).
  Reserva sem mesa não entra na checagem.
- Data e hora são as do restaurante (America/Sao_Paulo).
"""
import re
from datetime import date, datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    LOCAL_TZ = ZoneInfo("America/Sao_Paulo")
except Exception:  # Windows sem tzdata: o Brasil não tem horário de verão desde 2019
    LOCAL_TZ = timezone(timedelta(hours=-3))

STATUSES = ("confirmed", "arrived", "cancelled", "no_show")
STATUS_LABELS = {"confirmed": "Confirmada", "arrived": "Chegou", "cancelled": "Cancelada",
                 "no_show": "Não compareceu"}
ACTIVE_STATUSES = ("confirmed", "arrived")

DEFAULT_WINDOW_MINUTES = 90
MIN_WINDOW_MINUTES = 15
MAX_WINDOW_MINUTES = 480

MAX_NAME = 80
MAX_NOTE = 300
MAX_PEOPLE = 100

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ReservationError(ValueError):
    """Erro de validação; a mensagem vai para o usuário."""


def now_local() -> datetime:
    return datetime.now(LOCAL_TZ)


def parse_day(value, label="Data") -> date:
    if not isinstance(value, str) or not _DATE_RE.match(value):
        raise ReservationError(f"{label} inválida (use AAAA-MM-DD)")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ReservationError(f"{label} inválida")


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


def _phone(value) -> str:
    """Guarda só os dígitos. Vazio é aceito (o telefone é opcional)."""
    if value is None or value == "":
        return ""
    if not isinstance(value, str):
        raise ReservationError("Telefone inválido")
    digits = re.sub(r"\D", "", value)
    if not 8 <= len(digits) <= 13:
        raise ReservationError("Telefone inválido (use DDD + número)")
    return digits


def normalize(data: dict) -> dict:
    """Valida o formulário e devolve só os campos aceitos."""
    if not isinstance(data, dict):
        raise ReservationError("Dados inválidos")
    day = parse_day(data.get("date"))
    hour = data.get("time")
    if not isinstance(hour, str) or not _TIME_RE.match(hour):
        raise ReservationError("Hora inválida (use HH:MM)")
    people = data.get("people")
    if isinstance(people, bool) or not isinstance(people, int) or not 1 <= people <= MAX_PEOPLE:
        raise ReservationError(f"Número de pessoas inválido (de 1 a {MAX_PEOPLE})")
    table_id = data.get("table_id") or None
    if table_id is not None and (not isinstance(table_id, str) or not table_id.strip()):
        raise ReservationError("Mesa inválida")
    return {
        "customer_name": _text(data.get("customer_name"), "Nome", MAX_NAME, required=True),
        "customer_phone": _phone(data.get("customer_phone")),
        "date": day.isoformat(),
        "time": hour,
        "people": people,
        "table_id": table_id.strip() if table_id else None,
        "note": _text(data.get("note"), "Observação", MAX_NOTE),
    }


def normalize_window(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not MIN_WINDOW_MINUTES <= value <= MAX_WINDOW_MINUTES:
        raise ReservationError(
            f"Janela de conflito inválida (de {MIN_WINDOW_MINUTES} a {MAX_WINDOW_MINUTES} minutos)")
    return value


def window_from_settings(doc) -> int:
    """Lê a janela salva; valor ausente ou estranho vira o padrão."""
    try:
        return normalize_window((doc or {}).get("conflict_window_minutes"))
    except ReservationError:
        return DEFAULT_WINDOW_MINUTES


def starts_at(reservation: dict) -> datetime:
    day = date.fromisoformat(reservation["date"])
    hh, mm = (int(p) for p in reservation["time"].split(":"))
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=LOCAL_TZ)


def neighbor_days(day_iso: str) -> list:
    """O dia e os vizinhos: uma reserva às 23h30 conflita com uma às 00h15."""
    day = date.fromisoformat(day_iso)
    return [(day + timedelta(days=d)).isoformat() for d in (-1, 0, 1)]


def conflicts(candidate: dict, others: list, window_minutes: int, ignore_id=None) -> list:
    """Reservas ativas da mesma mesa a menos de `window_minutes` da candidata."""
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


def conflict_message(found: list, table_number=None) -> str:
    mesa = f"A mesa {table_number}" if table_number is not None else "A mesa"
    first = found[0]
    return (f"{mesa} já tem reserva às {first['time']} de {first['date'][8:10]}/{first['date'][5:7]} "
            f"({first.get('customer_name') or 'sem nome'}).")
