"""Bebidas do pedido do SITE (entrega e retirada): quem pega é o caixa ou o bar?

Bebida simples (lata, garrafa, 2 L, água) sai pelo caixa: não aparece no bar, não segura o "pronto" do
cliente e entra no aviso "PEGAR BEBIDAS: 1x Coca-Cola 350ml" (painel Entregas, pedido e comanda).
Bebida preparada (suco, caipirinha) continua no bar. O produto decide em `site_drink_by` ("caixa" ou
"bar"); vazio, vale o nome e depois a categoria. Na dúvida, bar: alguém vê.
No pedido: o item simples vira item de balcão (`counter_item`) com `cashier_pick`; bebida simples
escolhida dentro de um lanche ganha `cashier_pick` na própria escolha. Salão e apps não mudam.
Sem banco aqui: só regras.
"""
import re
from typing import Optional

import site_catalog

CAIXA, BAR = "caixa", "bar"
OPTIONS = (CAIXA, BAR)
FLAG = "cashier_pick"

_PACKAGE = re.compile(r"\b(latas?|garrafas?|long ?neck|pet)\b")
_PREPARED = re.compile(r"\b(sucos?|caipi\w*|drinks?|batidas?|coquete(l|is)|\w*shakes?|gin|doses?|chopps?|cafes?|"
                       r"vitaminas?|limonadas?|soda italiana|natura(l|is)|whisk(e?y)|vodkas?|rum|cuba|mojitos?|spritz)\b")
_SIMPLE = re.compile(r"\b(refri(s|gerantes?)?|aguas?|cervejas?|energeticos?|h2oh?|coca|guarana|fanta|sprite|pepsi|schwepp\w*|monster|"
                     r"red bull|tonicas?|\d+([.,]\d+)? ?(ml|l|lts?|litros?))\b")


def is_simple(product: dict, category_name: Optional[str] = None) -> bool:
    if product.get("type") != "drink":
        return False
    if product.get("counter_item"):
        return True  # item de balcão já não ia para o bar
    if product.get("site_drink_by") in OPTIONS:
        return product["site_drink_by"] == CAIXA
    name, category = site_catalog.normalize(product.get("name")), site_catalog.normalize(category_name)
    if _PACKAGE.search(name):
        return True
    for text in (name, category):
        if _PREPARED.search(text):
            return False
        if _SIMPLE.search(text):
            return True
    return False


def product_ids(items: list) -> set:
    """Produtos dos itens e das escolhas deles."""
    return {pid for i in items for pid in [i.get("product_id"), *(o.get("product_id") for o in i.get("options") or [])] if pid}


def mark(items: list, simple_ids: set) -> None:
    for item in items:
        if item.get("product_id") in simple_ids:
            item[FLAG] = item["counter_item"] = True
            if item.get("status") in (None, "pending"):
                item["status"] = "delivered"
        for option in item.get("options") or []:
            if option.get("product_id") in simple_ids:
                option[FLAG] = True


def notice(order: dict) -> Optional[str]:
    """"PEGAR BEBIDAS: 2x Coca-Cola 350ml, 1x Fanta 2l", ou None."""
    total = {}
    for item in order.get("items") or []:
        if item.get("status") == "cancelled":
            continue
        names = [item.get("product_name")] if item.get(FLAG) else []
        names += [o.get("name") for o in item.get("options") or [] if o.get(FLAG)]
        for name in names:
            name = " ".join(str(name or "").split())
            total[name] = total.get(name, 0) + int(item.get("quantity") or 0)
    return "PEGAR BEBIDAS: " + ", ".join(f"{n}x {name}" for name, n in total.items()) if total else None
