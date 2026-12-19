"""CMV: regras puras de custo, unidades e margem por canal (sem banco).

Origem do custo de um produto, nesta ordem:
  1. receita (coleção recipes) com ingredientes;
  2. senão, o item de estoque próprio do produto (stock.product_id), se tiver custo;
  3. senão, o custo manual do cadastro (products.cost), se maior que zero.
Sem nenhum deles o produto fica "sem custo" e não entra em médias.

Unidades: cada ingrediente da receita pode ter unidade própria (g, kg, ml, L, un).
A quantidade é convertida para a unidade do insumo no estoque (gram, kg, liter,
unit). Ingrediente sem unidade (receitas antigas) usa a unidade do insumo, como
sempre foi.
"""
from __future__ import annotations

COST_DECIMALS = 4  # custo unitário do estoque: R$ 0,0420 por grama cabe

# Unidade da receita -> (grandeza, fator para a unidade base da grandeza)
RECIPE_UNITS = {
    "g": ("massa", 1.0),
    "kg": ("massa", 1000.0),
    "ml": ("volume", 1.0),
    "L": ("volume", 1000.0),
    "un": ("contagem", 1.0),
}
# Unidade do estoque (StockUnit) -> (grandeza, fator para a unidade base)
STOCK_UNITS = {
    "gram": ("massa", 1.0),
    "kg": ("massa", 1000.0),
    "liter": ("volume", 1000.0),
    "ml": ("volume", 1.0),
    "unit": ("contagem", 1.0),
}
STOCK_UNIT_LABEL = {"gram": "g", "kg": "kg", "liter": "L", "ml": "ml", "unit": "un"}
# Outros nomes aceitos na receita (ex.: gravados pelo PR #5, que usava os nomes do estoque).
UNIT_ALIASES = {"gram": "g", "grama": "g", "l": "L", "liter": "L", "litro": "L",
                "unit": "un", "und": "un", "unidade": "un", "kilo": "kg", "quilo": "kg"}


def normalize_unit(unit):
    """Unidade de receita canônica (g, kg, ml, L, un); None se vazia; desconhecida volta como veio."""
    if unit is None or str(unit).strip() == "":
        return None
    u = str(unit).strip()
    if u in RECIPE_UNITS:
        return u
    return UNIT_ALIASES.get(u.lower(), u)

CHANNELS = (  # (chave, rótulo, chave da taxa em finance_settings.taxa_plataforma_pct)
    ("salao", "Salão", None),
    ("site_whatsapp", "Web/WhatsApp", None),
    ("99food", "99", "99food"),
    ("ifood", "iFood", "ifood"),
)


class UnitError(ValueError):
    pass


def compatible_units(stock_unit: str) -> list[str]:
    """Unidades de receita aceitas para um insumo com esta unidade de estoque."""
    dim = STOCK_UNITS.get(stock_unit, (None,))[0]
    return [u for u, (d, _) in RECIPE_UNITS.items() if d == dim]


def to_stock_qty(qty: float, recipe_unit: str | None, stock_unit: str | None) -> float:
    """Converte a quantidade da receita para a unidade do insumo.

    Sem unidade na receita: devolve a quantidade como está (comportamento antigo).
    Unidade incompatível (g num insumo em litro): UnitError.
    """
    qty = float(qty or 0)
    recipe_unit = normalize_unit(recipe_unit)
    if not recipe_unit:
        return qty
    if recipe_unit not in RECIPE_UNITS:
        raise UnitError(f"unidade desconhecida: {recipe_unit}")
    if stock_unit not in STOCK_UNITS:
        raise UnitError(f"insumo com unidade desconhecida: {stock_unit}")
    r_dim, r_factor = RECIPE_UNITS[recipe_unit]
    s_dim, s_factor = STOCK_UNITS[stock_unit]
    if r_dim != s_dim:
        raise UnitError(f"{recipe_unit} não converte para {STOCK_UNIT_LABEL.get(stock_unit, stock_unit)}")
    return qty * r_factor / s_factor


def suspicious_unit(qty: float, recipe_unit: str | None, stock_unit: str | None) -> str | None:
    """Motivo, se a quantidade sem unidade parece estar em outra escala. Só lista; não corrige."""
    if recipe_unit:
        return None
    qty = float(qty or 0)
    if stock_unit in ("kg", "liter") and qty >= 5:
        big = "kg" if stock_unit == "kg" else "L"
        small = "g" if stock_unit == "kg" else "ml"
        return f"{qty:g} {big} por porção; talvez sejam {qty:g} {small}"
    if stock_unit in ("gram", "ml") and 0 < qty < 1:
        big, small = ("kg", "g") if stock_unit == "gram" else ("L", "ml")
        return f"{qty:g} {small} por porção; talvez sejam {qty:g} {big}"
    return None


def round_unit_cost(value) -> float:
    value = float(value or 0)
    if value < 0:
        raise ValueError("custo unitário não pode ser negativo")
    return round(value, COST_DECIMALS)


def recipe_cost(ingredients: list, stock_by_id: dict, names: dict | None = None) -> dict:
    """Custo da receita com conversão de unidades.

    Ingrediente cujo insumo não existe, tem custo 0 ou unidade incompatível
    entra como "incompleto" (custo da linha 0) e aparece em `incomplete_ingredients`.
    Insumo excluído também aparece como incompleto ("<nome> (excluído)"), mas a
    linha continua com o último custo cadastrado dele.
    """
    names = names or {}
    total = 0.0
    detail, incomplete = [], []
    for ing in ingredients or []:
        sid = ing.get("stock_item_id")
        stock = stock_by_id.get(sid)
        qty = float(ing.get("quantity", 0) or 0)
        unit = ing.get("unit") or None
        row = {"stock_item_id": sid, "quantity": qty, "recipe_unit": unit, "unit_cost": 0.0,
               "line_cost": 0.0, "ingredient_name": "", "unit": "", "problem": None,
               "deleted": False}
        if not stock:
            row["problem"] = "insumo inexistente"
            row["ingredient_name"] = ing.get("ingredient_name") or "insumo removido"
        else:
            row["ingredient_name"] = names.get(sid) or stock.get("name") or sid
            row["unit"] = stock.get("unit", "")
            row["deleted"] = bool(stock.get("deleted"))
            unit_cost = float(stock.get("unit_cost", 0) or 0)
            row["unit_cost"] = unit_cost
            try:
                stock_qty = to_stock_qty(qty, unit, stock.get("unit"))
            except UnitError as exc:
                row["problem"] = f"unidade incompatível ({exc})"
                stock_qty = None
            if stock_qty is not None:
                row["stock_quantity"] = stock_qty
                if unit_cost <= 0:
                    row["problem"] = "insumo sem custo"
                else:
                    line = stock_qty * unit_cost
                    row["line_cost"] = round(line, COST_DECIMALS)
                    total += line
            if row["deleted"]:
                row["problem"] = row["problem"] or "insumo excluído"
                row["ingredient_name"] = f"{row['ingredient_name']} (excluído)"
        if row["problem"]:
            incomplete.append({"name": row["ingredient_name"], "problem": row["problem"]})
        detail.append(row)
    return {"total_cost": round(total, 2), "ingredients_detail": detail, "incomplete_ingredients": incomplete}


def product_cost(product: dict, recipe: dict | None, recipe_detail: dict | None, own_stock: dict | None) -> dict:
    """Custo do produto e a origem: "receita", "estoque", "manual" ou None (sem custo)."""
    if recipe and recipe.get("ingredients"):
        total = float((recipe_detail or {}).get("total_cost", 0) or 0)
        return {"cost": total if total > 0 else None, "cost_source": "receita",
                "incomplete_ingredients": (recipe_detail or {}).get("incomplete_ingredients", [])}
    if own_stock and not own_stock.get("deleted") and float(own_stock.get("unit_cost", 0) or 0) > 0:
        return {"cost": round(float(own_stock["unit_cost"]), COST_DECIMALS), "cost_source": "estoque", "incomplete_ingredients": []}
    manual = float(product.get("cost", 0) or 0)
    if manual > 0:
        return {"cost": manual, "cost_source": "manual", "incomplete_ingredients": []}
    return {"cost": None, "cost_source": None, "incomplete_ingredients": []}


SITE_CHANNEL = "site_whatsapp"


def channel_margins(price: float, cost: float | None, fee_pcts: dict,
                    site_price: float | None = None, site_extra_cost: float | None = 0.0) -> dict:
    """Margem por canal: preço - taxa da plataforma - custo (o 10% fica de fora).

    Web/WhatsApp (pedido direto) usa o preço do site (`site_price`, vazio = preço do salão) e
    soma ao custo o acompanhamento incluso (batata 100 g). Acompanhamento sem custo cadastrado
    (`site_extra_cost` None): margem do canal fica sem valor, como produto sem custo.
    """
    price = float(price or 0)
    out = {}
    for key, label, fee_key in CHANNELS:
        ch_price, extra = price, 0.0
        if key == SITE_CHANNEL:
            ch_price = float(site_price) if site_price is not None else price
            extra = site_extra_cost
        pct = float((fee_pcts or {}).get(fee_key, 0) or 0) if fee_key else 0.0
        fee = round(ch_price * pct / 100, 2)
        if cost is None or extra is None:
            profit = margin = None
        else:
            profit = round(ch_price - fee - cost - float(extra or 0), 2)
            margin = round(profit / ch_price * 100, 2) if ch_price > 0 else None
        out[key] = {"label": label, "price": ch_price, "extra_cost": extra,
                    "fee_pct": pct, "fee": fee, "profit": profit, "margin": margin}
    return out
