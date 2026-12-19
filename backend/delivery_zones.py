"""Bairros atendidos pela entrega do pedido direto (site/WhatsApp) e a taxa de cada um.

Coleção `delivery_zones`: {id, name, fee, eta_minutes, is_active, created_at, updated_at, updated_by_name}.
Sem nenhum bairro ativo, o site oferece só retirada. O pedido guarda uma cópia do
bairro e da taxa (`delivery_zone`, `delivery_fee`): mudar a taxa depois não mexe
em pedido já feito.

Regras gerais em `settings` (_id "delivery"): {enabled, min_order, max_change}. `min_order` vale
para os produtos, sem a taxa; `max_change` é o maior troco que o motoboy leva. 0 = sem regra.
"""
import unicodedata

MAX_NAME = 60
MAX_FEE = 200.0
MAX_ETA = 240
SETTINGS_ID = "delivery"
DEFAULTS = {"enabled": True, "min_order": 0.0, "max_change": 0.0}


class ZoneError(ValueError):
    """Erro de validação; a mensagem vai para o usuário."""


def name_key(name: str) -> str:
    """Chave para comparar nomes: sem acento, sem caixa e sem espaços repetidos."""
    base = unicodedata.normalize("NFKD", name or "")
    base = "".join(c for c in base if not unicodedata.combining(c))
    return " ".join(base.lower().split())


def normalize(data: dict, current: dict = None) -> dict:
    """Valida nome, taxa e situação; campos não enviados ficam como estão."""
    if not isinstance(data, dict):
        raise ZoneError("Dados inválidos")
    current = current or {}
    name = data.get("name", current.get("name"))
    if not isinstance(name, str) or not " ".join(name.split()):
        raise ZoneError("Informe o nome do bairro")
    name = " ".join(name.split())
    if len(name) > MAX_NAME:
        raise ZoneError(f"Nome do bairro muito longo (até {MAX_NAME} letras)")
    fee = data.get("fee", current.get("fee"))
    if isinstance(fee, bool) or not isinstance(fee, (int, float)):
        raise ZoneError("Informe a taxa de entrega (R$)")
    fee = round(float(fee), 2)
    if not 0 <= fee <= MAX_FEE:
        raise ZoneError(f"Taxa de entrega inválida (de R$ 0,00 a R$ {MAX_FEE:.2f})".replace(".", ","))
    active = data.get("is_active", current.get("is_active", True))
    if not isinstance(active, bool):
        raise ZoneError("Situação inválida")
    eta = data.get("eta_minutes", current.get("eta_minutes"))
    if eta is not None and (isinstance(eta, bool) or not isinstance(eta, int) or not 1 <= eta <= MAX_ETA):
        raise ZoneError(f"Tempo estimado: minutos inteiros, de 1 a {MAX_ETA} (ou vazio)")
    return {"name": name, "fee": fee, "eta_minutes": eta, "is_active": active}


def settings_view(doc: dict) -> dict:
    return {k: (doc or {}).get(k, v) for k, v in DEFAULTS.items()}


def normalize_settings(data: dict, current: dict) -> dict:
    """Entrega ligada, pedido mínimo e troco máximo; campos não enviados ficam como estão."""
    if not isinstance(data, dict):
        raise ZoneError("Dados inválidos")
    out = {**settings_view(current), **{k: data[k] for k in DEFAULTS if k in data}}
    if not isinstance(out["enabled"], bool):
        raise ZoneError("Situação da entrega inválida")
    for key, label in (("min_order", "Pedido mínimo"), ("max_change", "Troco máximo")):
        value = out[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1000:
            raise ZoneError(f"{label}: valor de R$ 0,00 a R$ 1000,00")
        out[key] = round(float(value), 2)
    return out


def reais(value: float) -> str:
    return f"R$ {value:.2f}".replace(".", ",")


def check_minimum(settings: dict, subtotal: float) -> None:
    if round(subtotal, 2) < settings["min_order"]:
        raise ZoneError(f"Pedido mínimo para entrega: {reais(settings['min_order'])} em produtos, sem a taxa")


def check_change(settings: dict, change_for, total: float, delivery: bool):
    """Valor do "troco para" conferido, ou None quando não precisa de troco."""
    if change_for is None:
        return None
    if not 0 < change_for <= 10000:  # recusa também NaN
        raise ZoneError("Valor do troco inválido")
    change = round(change_for - total, 2)
    if change < 0:
        raise ZoneError(f"O valor em dinheiro precisa cobrir o total ({reais(total)})")
    if delivery and settings["max_change"] and change > settings["max_change"]:
        raise ZoneError(f"Levamos troco de até {reais(settings['max_change'])}. Informe um valor menor ou pague com Pix ou cartão")
    return round(change_for, 2) if change else None


def public_view(zones: list) -> list:
    """Bairros ativos para o site, em ordem alfabética, só id, nome, taxa e tempo."""
    active = [z for z in zones if z.get("is_active", True)]
    active.sort(key=lambda z: name_key(z.get("name", "")))
    return [{"id": z["id"], "name": z["name"], "fee": float(z.get("fee") or 0),
             "eta_minutes": z.get("eta_minutes")} for z in active]
