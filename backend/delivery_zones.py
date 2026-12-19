"""Bairros atendidos pela entrega do pedido direto (site/WhatsApp) e a taxa de cada um.

Coleção `delivery_zones`: {id, name, fee, is_active, created_at, updated_at, updated_by_name}.
Sem nenhum bairro ativo, o site oferece só retirada. O pedido guarda uma cópia do
bairro e da taxa (`delivery_zone`, `delivery_fee`): mudar a taxa depois não mexe
em pedido já feito.
"""
import unicodedata

MAX_NAME = 60
MAX_FEE = 200.0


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
    return {"name": name, "fee": fee, "is_active": active}


def public_view(zones: list) -> list:
    """Bairros ativos para o site, em ordem alfabética, só id, nome e taxa."""
    active = [z for z in zones if z.get("is_active", True)]
    active.sort(key=lambda z: name_key(z.get("name", "")))
    return [{"id": z["id"], "name": z["name"], "fee": float(z.get("fee") or 0)} for z in active]
