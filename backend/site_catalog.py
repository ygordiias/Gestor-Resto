"""O que aparece na loja online (/pedir) e o que fica só no Gestor.

Um produto aparece sozinho na loja se:
  1. a chave "Mostrar na loja online" (`site_visible`) está ligada (sem o campo = ligada);
  2. não é adicional: não está ligado a uma escolha de outro produto (product_options,
     `product_id` da opção) nem fica numa categoria de adicionais;
  3. está disponível e não foi excluído.
O adicional continua aparecendo dentro do lanche, pelas escolhas. Sem banco aqui: só regras.
"""
import re
import unicodedata

import product_options

# Categoria de adicionais, pelo nome: "Adicionais", "Adicional", "Acréscimos", "Extras", "Complementos".
_ADDON_CATEGORY = re.compile(r"\b(adiciona(l|is)|acrescimos?|extras?|complementos?)\b")

# Motivos para não aparecer (a tela do Cardápio traduz).
ADDON_OPTION = "adicional"                  # ligado a uma escolha de outro produto
ADDON_CATEGORY = "categoria_adicionais"
OFF = "desligado"
UNAVAILABLE = "indisponivel"
NO_OPTION = "sem_opcao"                     # escolha obrigatória sem nenhuma opção disponível


def normalize(text) -> str:
    """minúsculas, sem acento, só letras e números."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def is_addon_category(name) -> bool:
    return bool(_ADDON_CATEGORY.search(normalize(name)))


def addon_category_ids(categories) -> set:
    return {c["id"] for c in categories or [] if c.get("id") and is_addon_category(c.get("name"))}


def in_order(categories) -> list:
    """Ordem escolhida no Gestor (`sort_order`); categoria sem ordem vai para o fim, como já estava."""
    return sorted(categories, key=lambda c: c["sort_order"] if isinstance(c.get("sort_order"), int) else 10 ** 6)


def used_in(products) -> dict:
    """{product_id: [nomes dos produtos que o usam como escolha]} (excluídos não contam)."""
    out = {}
    for p in products:
        if p.get("deleted"):
            continue
        for pid in product_options.linked_product_ids(p.get("option_groups")):
            if pid != p.get("id"):
                out.setdefault(pid, []).append(p.get("name") or "")
    return out


def hidden_reason(product: dict, used: dict, addon_categories: set):
    """Por que o produto não aparece sozinho na loja, ou None se aparece."""
    if product.get("id") in used:
        return ADDON_OPTION
    if product.get("category_id") in addon_categories:
        return ADDON_CATEGORY
    if product.get("site_visible") is False:
        return OFF
    if product.get("is_available") is False or product.get("deleted"):
        return UNAVAILABLE
    return None


def direct_price(product: dict) -> float:
    """Preço do pedido direto (site/WhatsApp): o do site, se preenchido; senão o do salão."""
    site = product.get("site_price")
    return float(site) if site not in (None, "") else float(product.get("price", 0) or 0)
