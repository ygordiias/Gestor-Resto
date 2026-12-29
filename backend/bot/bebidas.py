"""Acha na frase do cliente a bebida citada: "quanto custa a coca 2 litros?" -> Coca-cola 2l.

"Coca" traz todas as Cocas; com o tamanho ou o nome completo, só a pedida. Sabor sozinho
("morango") não vale como bebida: pode ser a panqueca.
"""
import re
from typing import Dict, List, Optional

from .nomes import normalizar, palavra_bate

_CATEGORIA = re.compile(r"\b(bebidas?|sucos?|refrigerantes?|refris?|drinks?|aguas?)\b")
_TAMANHO = re.compile(r"\d+(ml|l)")
_LIGACAO = {"de", "da", "do", "com", "e"}
_SOZINHA_NAO_VALE = {"laranja", "uva", "limao", "morango", "acerola", "abacaxi", "maracuja", "hortela", "mango", "manga",
                     "gas", "zero", "original", "citrus", "loco", "lata", "garrafa", "natural", "antartica", "gelada", "gelado"}


def e_bebida(produto: dict, categorias: Dict[str, str]) -> bool:
    categoria = normalizar(categorias.get(produto.get("category_id")))
    return produto.get("type") == "drink" or bool(_CATEGORIA.search(categoria))


def _palavras(texto: Optional[str]) -> List[str]:
    """Palavras normalizadas com o tamanho num formato só: "2 litros" = "2l"; "lata" e "350" = "350ml"."""
    t = normalizar(texto).replace("cocacola", "coca cola")
    t = re.sub(r"\b(\d+) ?mls?\b", r"\1ml", t)
    t = re.sub(r"\b(\d+) ?(l|lts?|litros?)\b", r"\1l", t)
    t = re.sub(r"\b(350|600)\b", r"\1ml", t)
    t = re.sub(r"\b(lata|latinha)s?\b", "350ml", t)
    t = re.sub(r"\b(suco|agua)s\b", r"\1", t)
    return list(dict.fromkeys(p for p in t.split() if p not in _LIGACAO))


def _nome(produto: dict, categorias: Dict[str, str]) -> List[str]:
    palavras = _palavras(produto.get("name"))
    # "Laranja com morango", na categoria Sucos, também é "suco de laranja com morango".
    if "suco" in _palavras(categorias.get(produto.get("category_id"))) and "suco" not in palavras:
        palavras.append("suco")
    return palavras


def achar(mensagem: str, bebidas: List[dict], categorias: Dict[str, str]) -> List[dict]:
    """Bebidas citadas na frase, sem repetir nome."""
    frase = _palavras(mensagem)
    candidatas = []
    for bebida in bebidas:
        nome = _nome(bebida, categorias)
        citadas = [p for p in nome if any(palavra_bate(f, p) for f in frase)]
        sabor = [p for p in citadas if not _TAMANHO.fullmatch(p)]
        if not [p for p in sabor if p not in _SOZINHA_NAO_VALE]:
            continue
        inteiro = [p for p in nome if not _TAMANHO.fullmatch(p)]
        candidatas.append((len(citadas), len(sabor) > 1 and sabor == inteiro, bebida))
    maior = max((n for n, _, _ in candidatas), default=0)
    melhores = [c for c in candidatas if c[0] == maior]
    if any(completo for _, completo, _ in melhores):  # "suco de laranja" não é o de laranja com acerola
        melhores = [c for c in melhores if c[1]]
    # Nome repetido no Gestor: vale o disponível e o que aparece no site.
    unicas = {}
    for _, _, b in sorted(melhores, key=lambda c: (c[2].get("is_available") is False, c[2].get("site_visible") is False)):
        unicas.setdefault(normalizar(b["name"]), b)
    return sorted(unicas.values(), key=lambda b: normalizar(b["name"]))
