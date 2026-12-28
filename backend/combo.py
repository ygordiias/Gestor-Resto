"""Transformar em combo (loja online): o lanche ganha uma bebida do cardápio, com o "desconto do combo".

- Vale para todo produto de comida em categoria de lanches/hambúrgueres. Fica de fora o combo que já
  existe no cardápio ("Combo" no nome, ou escolha própria ligada a uma bebida) e a lista "não oferecer
  combo em" do Gestor. Enquanto ninguém salvar a lista, valem os acréscimos conhecidos pelo nome.
- Bebidas: as que aparecem à venda na loja, sem escolha obrigatória. Nome repetido entra uma vez.
- Preço: o da bebida no site (com a promoção dela, se houver) menos o desconto, nunca abaixo de zero.
- No pedido a bebida é um ITEM próprio (bar, estoque, relatórios), ligado ao lanche por `combo`.
  O desconto usa os campos `promo_*`, então caixa e relatório de promoções já entendem.
Sem banco aqui: só regras.
"""
import math
import re

import product_options
import promotions
import site_catalog

SETTINGS_ID = "combo"
PROMO_ID = "combo"
PROMO_NAME = "Desconto do combo"
MAX_DISCOUNT = 100

_SNACKS = re.compile(r"\b(lanches?|hamburguer(es)?|hamburger(s)?|burgu?ers?|sanduiches?)\b")
_DRINKS = re.compile(r"\b(bebidas?|refri(s|gerantes?)?|sucos?)\b")
_SODA = re.compile(r"\brefri")
_COMBO = re.compile(r"\bcombos?\b")
_ADDON = re.compile(r"\b(piscina de cheddar|adiciona(l|is)|acrescimos?)\b")


class ComboError(ValueError):
    """Mensagem para o usuário."""


def normalize_discount(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
            or not 0 <= value <= MAX_DISCOUNT:
        raise ComboError(f"Desconto do combo: use um valor de R$ 0,00 a R$ {MAX_DISCOUNT},00")
    return round(float(value), 2)


def _category(product: dict, names: dict) -> str:
    return site_catalog.normalize(names.get(product.get("category_id")))


def is_drink(product: dict, names: dict) -> bool:
    return product.get("type") == "drink" or bool(_DRINKS.search(_category(product, names)))


def drinks(products: list, reasons: dict, categories: list) -> list:
    """Bebidas do combo, refrigerantes primeiro e depois na ordem das categorias do cardápio."""
    names = {c["id"]: c.get("name") for c in categories}
    order = {c["id"]: n for n, c in enumerate(site_catalog.in_order(categories))}

    def position(p):
        return (not _SODA.search(_category(p, names)), order.get(p.get("category_id"), len(order)))

    out, seen = [], set()
    for p in sorted((p for p in products if reasons.get(p["id"], "?") is None and is_drink(p, names)), key=position):
        name = site_catalog.normalize(p.get("name"))
        if name in seen or any(g.get("required") for g in p.get("option_groups") or []):
            continue
        seen.add(name)
        out.append(p)
    return out


def eligible(product: dict, products: list, categories: list) -> bool:
    """O lanche pode virar combo?"""
    names = {c["id"]: c.get("name") for c in categories}
    category = _category(product, names)
    if is_drink(product, names) or not _SNACKS.search(category):
        return False
    if _COMBO.search(category) or _COMBO.search(site_catalog.normalize(product.get("name"))):
        return False
    linked = product_options.linked_product_ids(product.get("option_groups"))
    return not any(p["id"] in linked and is_drink(p, names) for p in products)


def candidates(products: list, categories: list) -> list:
    """Lanches que poderiam virar combo, em ordem de nome: as opções da lista do Gestor."""
    return sorted((p for p in products if eligible(p, products, categories)),
                  key=lambda p: site_catalog.normalize(p.get("name")))


def excluded_ids(saved, snacks: list) -> list:
    """Lanches em que o combo não é oferecido: a lista salva ou, sem ela, os acréscimos pelo nome."""
    if saved is None:
        return [p["id"] for p in snacks if _ADDON.search(site_catalog.normalize(p.get("name")))]
    return [p["id"] for p in snacks if p["id"] in saved]


def normalize_excluded(value, snacks: list) -> list:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ComboError("Não oferecer combo em: lista inválida")
    if set(value) - {p["id"] for p in snacks}:
        raise ComboError("Não oferecer combo em: escolha um lanche do cardápio")
    return list(dict.fromkeys(value))


def price_cents(drink_cents: int, discount: float) -> int:
    return max(0, drink_cents - round(float(discount or 0) * 100))


def link(snack_item: dict) -> dict:
    """Ligação gravada no item da bebida."""
    return {"item_id": snack_item["id"], "name": snack_item["product_name"].strip()}


def display_name(item: dict) -> str:
    """"Combo Amós: + Coca-Cola lata"; item comum: o próprio nome."""
    name = item.get("product_name") or ""
    of = (item.get("combo") or {}).get("name")
    return f"Combo {of}: + {name.strip()}" if of else name


def apply_discount(item: dict, discount: float) -> None:
    """Desconto do combo no item da bebida, depois da promoção dela (que continua valendo)."""
    before = round(float(item.get("unit_price") or 0) * 100)
    after = price_cents(before, discount)
    if after == before:
        return
    full, promo_id, promo_name = (item.get(k) for k in ("promo_original_price", "promo_id", "promo_name"))
    item["unit_price"] = full if full is not None else item["unit_price"]
    total_off = round(float(item["unit_price"]) * 100) - after
    promotions.apply_to_item(item, {
        "id": f"{PROMO_ID}:{promo_id}" if promo_id else PROMO_ID,
        "name": f"{promo_name} + {PROMO_NAME.lower()}" if promo_name else PROMO_NAME,
        "discount_type": "value", "discount_value": round(total_off / 100, 2)}, after)
