"""Adicionais e escolhas do produto (ex.: "Como você quer?": só o lanche / + batata / + batata + refri;
"Quer bebida?" no lanche que já vem com batata).

Cada produto pode ter `option_groups` (opcional; produto sem o campo funciona como antes):

    {"id", "name", "required": bool, "min": int, "max": int, "show_if": option_id | None,
     "options": [{"id", "name", "price", "product_id": str | None}]}

- `show_if`: o grupo só aparece quando aquela opção (de um grupo anterior) foi escolhida.
  Ex.: o grupo "Refrigerante" aparece só com "+ batata + refri".
- `min`/`max`: quantas escolhas o cliente faz. Opcional = mínimo 0; obrigatório sem `min` = 1.
  Com `max` maior que 1, a mesma opção pode se repetir (2x Bacon): o id aparece duas vezes na
  lista, e o preço e a baixa de estoque contam as duas.
- `product_id`: produto do cadastro que a opção consome (batata do combo, o refri escolhido);
  a baixa de estoque segue a receita ou o estoque próprio desse produto.
- O acompanhamento incluso no site (batata 100 g) é do produto (`site_side_product_id`),
  não de uma opção: ver `included_side`.

O preço da opção soma ao preço do lanche e é sempre o do cadastro, nunca o do navegador.
"""
import uuid

MAX_GROUPS = 10
MAX_OPTIONS = 30
MAX_PICKS = 20
MAX_NAME = 60
MAX_PRICE = 500.0
MAX_NOTES = 140


class OptionsError(ValueError):
    pass


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _name(value, what: str) -> str:
    name = " ".join(str(value or "").split())
    if not name:
        raise OptionsError(f"Informe o nome {what}")
    if len(name) > MAX_NAME:
        raise OptionsError(f"Nome {what} muito longo (até {MAX_NAME} letras)")
    return name


def _price(value, option_name: str) -> float:
    if value in (None, ""):
        raise OptionsError(f"Informe o acréscimo de “{option_name}” (R$ 0,00 se não muda o preço)")
    try:
        price = round(float(str(value).replace(",", ".")), 2)
    except (TypeError, ValueError):
        raise OptionsError(f"Acréscimo inválido em “{option_name}”")
    if price < 0 or price > MAX_PRICE:
        raise OptionsError(f"Acréscimo de “{option_name}” deve ficar entre R$ 0,00 e R$ {MAX_PRICE:.2f}")
    return price


def normalize_groups(data) -> list:
    """Valida e limpa os grupos vindos do editor. Gera ids que faltarem."""
    if data in (None, ""):
        return []
    if not isinstance(data, list):
        raise OptionsError("Escolhas inválidas")
    if len(data) > MAX_GROUPS:
        raise OptionsError(f"No máximo {MAX_GROUPS} grupos de escolha por produto")
    groups, seen_options = [], {}
    for raw in data:
        if not isinstance(raw, dict):
            raise OptionsError("Escolhas inválidas")
        gname = _name(raw.get("name"), "do grupo")
        raw_options = raw.get("options") or []
        if not isinstance(raw_options, list) or not raw_options:
            raise OptionsError(f"O grupo “{gname}” precisa de pelo menos uma opção")
        if len(raw_options) > MAX_OPTIONS:
            raise OptionsError(f"No máximo {MAX_OPTIONS} opções no grupo “{gname}”")
        options, names = [], set()
        for ro in raw_options:
            if not isinstance(ro, dict):
                raise OptionsError("Escolhas inválidas")
            oname = _name(ro.get("name"), f"da opção em “{gname}”")
            if oname.lower() in names:
                raise OptionsError(f"Opção repetida em “{gname}”: {oname}")
            names.add(oname.lower())
            oid = str(ro.get("id") or "").strip() or _new_id()
            if oid in seen_options or oid in {o["id"] for o in options}:
                oid = _new_id()
            option = {
                "id": oid,
                "name": oname,
                "price": _price(ro.get("price"), oname),
                "product_id": (str(ro.get("product_id")).strip() or None) if ro.get("product_id") else None,
            }
            options.append(option)
        try:
            maximum = int(raw.get("max") or 1)
        except (TypeError, ValueError):
            raise OptionsError(f"Máximo de escolhas inválido em “{gname}”")
        if maximum < 1 or maximum > MAX_PICKS:
            raise OptionsError(f"Em “{gname}”, o máximo de escolhas vai de 1 a {MAX_PICKS}")
        required = bool(raw.get("required"))
        try:
            minimum = max(1, int(raw.get("min") or 1)) if required else 0
        except (TypeError, ValueError):
            raise OptionsError(f"Mínimo de escolhas inválido em “{gname}”")
        if minimum > maximum:
            raise OptionsError(f"Em “{gname}”, o mínimo de escolhas não pode passar do máximo ({maximum})")
        show_if = str(raw.get("show_if") or "").strip() or None
        # Só depende de opção de um grupo ANTERIOR (sem ciclos).
        if show_if and show_if not in seen_options:
            raise OptionsError(f"O grupo “{gname}” depende de uma opção que não existe num grupo anterior")
        seen_options.update({o["id"]: gname for o in options})
        groups.append({
            "id": str(raw.get("id") or "").strip() or _new_id(),
            "name": gname,
            "required": required,
            "min": minimum,
            "max": maximum,
            "show_if": show_if,
            "options": options,
        })
    ids = [g["id"] for g in groups]
    if len(set(ids)) != len(ids):
        raise OptionsError("Grupos com o mesmo id")
    return groups


def minimum_of(group: dict) -> int:
    """Grupo salvo antes do campo `min`: obrigatório = 1, opcional = 0."""
    return max(1, int(group.get("min") or 1)) if group.get("required") else 0


def option_labels(options: list) -> list:
    """Nomes das escolhas, com a quantidade quando repete: ["2x Bacon", "Cheddar"]."""
    counts = {}
    for o in options or []:
        key = (o.get("group_id"), o.get("option_id"), o.get("name"))
        counts[key] = counts.get(key, 0) + 1
    return [f"{n}x {key[2]}" if n > 1 else key[2] for key, n in counts.items()]


def linked_product_ids(groups: list) -> set:
    return {o["product_id"] for g in groups or [] for o in g.get("options", []) if o.get("product_id")}


def public_groups(groups: list, available: dict):
    """Grupos para o site: só id, nome e preço das opções disponíveis.

    `available` = {product_id: bool} dos produtos ligados às opções (False: indisponível,
    excluído ou estoque próprio zerado). Grupo obrigatório que fica sem opção esconde a
    opção que o faz aparecer; se não depende de nenhuma, devolve None (o produto sai do site).
    """
    groups = [dict(g, options=[o for o in g.get("options", [])
                               if not o.get("product_id") or available.get(o["product_id"], False)])
              for g in groups or []]
    hidden = set()
    changed = True
    while changed:
        changed = False
        for g in groups:
            if g["show_if"] in hidden:
                if g["id"] not in hidden:
                    hidden.add(g["id"])
                    hidden.update(o["id"] for o in g["options"])
                    changed = True
                continue
            opts = [o for o in g["options"] if o["id"] not in hidden]
            if g["required"] and not opts:
                if not g["show_if"]:
                    return None
                if g["show_if"] not in hidden:
                    hidden.add(g["show_if"])
                    changed = True
    out = []
    for g in groups:
        if g["id"] in hidden:
            continue
        opts = [{"id": o["id"], "name": o["name"], "price": o["price"]}
                for o in g["options"] if o["id"] not in hidden]
        if not opts:
            continue
        out.append({"id": g["id"], "name": g["name"], "required": g["required"],
                    "min": minimum_of(g), "max": g["max"], "show_if": g["show_if"], "options": opts})
    return out


def resolve(product_name: str, groups: list, choices, available: dict) -> list:
    """Confere as escolhas do cliente ({group_id: [option_id, ...]}) e devolve a cópia
    que vai no item do pedido. Recusa grupo obrigatório sem escolha, escolha a mais,
    opção indisponível e escolha em grupo que não aparece."""
    choices = choices or {}
    if not isinstance(choices, dict):
        raise OptionsError(f"Escolhas inválidas em {product_name}")
    by_id = {g["id"]: g for g in groups or []}
    unknown = [gid for gid in choices if gid not in by_id]
    if unknown:
        raise OptionsError(f"Escolha inválida em {product_name}. Atualize o cardápio e tente de novo.")
    chosen_ids, selected = set(), []
    for g in groups or []:
        picked = choices.get(g["id"]) or []
        if not isinstance(picked, list) or (g.get("max", 1) == 1 and len(set(picked)) != len(picked)):
            raise OptionsError(f"Escolha inválida em {product_name}")
        visible = not g.get("show_if") or g["show_if"] in chosen_ids
        if not visible:
            if picked:
                raise OptionsError(f"Escolha inválida em {product_name}. Atualize o cardápio e tente de novo.")
            continue
        if g.get("required") and not picked:
            raise OptionsError(f"Escolha uma opção em “{g['name']}” ({product_name})")
        if len(picked) < minimum_of(g):
            raise OptionsError(f"Escolha pelo menos {minimum_of(g)} em “{g['name']}” ({product_name})")
        if len(picked) > g.get("max", 1):
            raise OptionsError(f"Escolha no máximo {g.get('max', 1)} em “{g['name']}” ({product_name})")
        options = {o["id"]: o for o in g.get("options", [])}
        for oid in picked:
            option = options.get(oid)
            if not option:
                raise OptionsError(f"Escolha inválida em {product_name}. Atualize o cardápio e tente de novo.")
            if option.get("product_id") and not available.get(option["product_id"], False):
                raise OptionsError(f"{option['name']} acabou. Escolha outra opção em “{g['name']}”.")
            chosen_ids.add(oid)
            selected.append({
                "group_id": g["id"], "group_name": g["name"],
                "option_id": oid, "name": option["name"], "price": option["price"],
                "product_id": option.get("product_id"),
            })
    return selected


def options_total(selected: list) -> float:
    return round(sum(float(o.get("price") or 0) for o in selected or []), 2)


def clean_notes(value) -> str | None:
    notes = " ".join(str(value or "").split())
    if len(notes) > MAX_NOTES:
        raise OptionsError(f"Observação muito longa (até {MAX_NOTES} letras)")
    return notes or None


def stock_parts(item: dict) -> list:
    """Produtos que o item consome no estoque: o próprio produto e os ligados às escolhas."""
    parts = [item["product_id"]]
    parts += [o["product_id"] for o in item.get("options") or [] if o.get("product_id")]
    return parts


SIDE_GROUP_ID = "acompanha"
SIDE_GROUP_NAME = "Acompanha"


def included_side(side_product: dict) -> dict:
    """Acompanhamento incluso no preço do site (ex.: batata 100 g): entra no item como uma
    escolha de R$ 0,00 ligada ao produto, para baixar no estoque e aparecer na cozinha."""
    return {"group_id": SIDE_GROUP_ID, "group_name": SIDE_GROUP_NAME, "option_id": SIDE_GROUP_ID,
            "name": side_product.get("name") or "", "price": 0.0, "product_id": side_product["id"],
            "included": True}


def side_label(name: str) -> str:
    """"Batata 100 g" -> "batata 100 g", para o site escrever "Acompanha batata 100 g"."""
    name = (name or "").strip()
    return name[:1].lower() + name[1:] if name else ""
