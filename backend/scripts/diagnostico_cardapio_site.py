#!/usr/bin/env python3
"""Revisão do cardápio da loja online (/pedir). SOMENTE LEITURA (dry-run).

Lista, para você decidir e desligar pelo Cardápio do Gestor ("Mostrar na loja online"):
  1. adicionais: os que a loja já esconde sozinha e os que ainda aparecem;
  2. prováveis produtos de teste (carga inicial do sistema) e itens internos;
  3. nomes duplicados;
  4. nomes sem acento.

São suspeitas pelo nome, pela foto e pelo preço: confira antes de desligar.

Lê MONGO_URL e DB_NAME das variáveis de ambiente (não lê arquivo .env).
Não escreve nada no banco: só usa find em products, categories e stock.
Não lê pedidos nem dados de clientes.

Uso:
    python3 backend/scripts/diagnostico_cardapio_site.py
Código de saída: 0 ok; 2 erro de conexão ou de configuração.
"""
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import site_catalog  # noqa: E402
from site_catalog import normalize  # noqa: E402

PROJ_PRODUTO = {"_id": 0, "id": 1, "name": 1, "price": 1, "category_id": 1, "image_url": 1, "is_available": 1,
                "deleted": 1, "site_visible": 1, "option_groups": 1}
PROJ_CATEGORIA = {"_id": 0, "id": 1, "name": 1}
PROJ_ESTOQUE = {"_id": 0, "name": 1, "product_id": 1, "deleted": 1}

# Produtos da antiga carga de exemplo (rota /setup/seed, removida): nome -> (preço, foto).
SEED = {
    "X-Burguer Clássico": (28.90, "photo-1568901346375"), "X-Bacon Especial": (34.90, "photo-1553979459"),
    "X-Salada": (26.90, "photo-1572802419224"), "Filé à Parmegiana": (52.90, "photo-1632778149955"),
    "Picanha Grelhada": (68.90, "photo-1594041680534"), "Frango Grelhado": (38.90, "photo-1598515214211"),
    "Batata Frita": (18.90, "photo-1573080496219"), "Onion Rings": (22.90, "photo-1639024471283"),
    "Pudim": (14.90, "photo-1624353365286"), "Petit Gateau": (24.90, "photo-1606313564200"),
    "Coca-Cola": (7.90, "photo-1554866585"), "Guaraná": (7.90, "photo-1625772299848"),
    "Suco de Laranja": (9.90, "photo-1621506289937"), "Suco de Maracujá": (9.90, "photo-1546173159"),
    "Heineken": (14.90, "photo-1608270586620"), "Brahma": (9.90, "photo-1535958636474"),
    "Vinho Tinto": (89.90, "photo-1510812431401"), "Vinho Branco": (79.90, "photo-1558001373"),
    "Caipirinha": (19.90, "photo-1536935338788"), "Mojito": (24.90, "photo-1551538827"),
}
_SEED = {normalize(nome): dados for nome, dados in SEED.items()}
_TESTE = re.compile(r"\b(teste?s?|exemplo|demo|asdf+|xxx+)\b")

# Nome INTEIRO típico de adicional ("Bacon", "Carne 150 g", "Molho da casa"); "X-Bacon" não entra.
_ADICIONAL = re.compile(
    r"^((adicional|extra|porcao)( de)? )?(alface|tomate|bacon|ovos?|cheddar|queijo|mussarela|mucarela|catupiry|"
    r"cebola( roxa| caramelizada| crispy)?|picles|pepino|rucula|milho|jalapeno|maionese|ketchup|mostarda|barbecue|"
    r"(carne|blend|hamburguer|burger)( de)? \d+ ?(g|gr|gramas)|molhos?( .+)?)( extra| adicional| \d+ ?(g|gr|ml))?$")

# Palavra sem acento -> como deveria ser. Só palavras que não existem sem acento neste cardápio.
ACENTOS = {
    "file": "filé", "pao": "pão", "paes": "pães", "guarana": "guaraná", "maracuja": "maracujá", "limao": "limão",
    "agua": "água", "acai": "açaí", "classico": "clássico", "hamburguer": "hambúrguer", "porcao": "porção",
    "requeijao": "requeijão", "feijao": "feijão", "camarao": "camarão", "salmao": "salmão", "tilapia": "tilápia",
    "linguica": "linguiça", "cafe": "café", "cha": "chá", "acucar": "açúcar", "gas": "gás",
    "brocolis": "brócolis", "rucula": "rúcula", "pure": "purê", "pessego": "pêssego", "mamao": "mamão",
    "melao": "melão", "abobora": "abóbora", "medio": "médio", "media": "média", "pimentao": "pimentão",
    "mucarela": "muçarela", "jalapeno": "jalapeño", "grao": "grão", "coracao": "coração",
    "sansao": "Sansão", "salomao": "Salomão", "principe": "Príncipe", "abraao": "Abraão", "moises": "Moisés",
    "amos": "Amós", "gideao": "Gideão", "noe": "Noé", "mana": "Maná", "cordao": "cordão", "refeicao": "refeição",
}


def acento_sugerido(nome):
    """Nome com os acentos que faltam, ou None se não falta nenhum conhecido."""
    def trocar(m):
        palavra = m.group()
        certo = ACENTOS.get(palavra.lower())
        if not certo or certo.lower() == palavra.lower():
            return palavra
        return certo.upper() if palavra.isupper() and len(palavra) > 1 else (
            certo[0].upper() + certo[1:] if palavra[0].isupper() else certo)
    nome = nome or ""
    novo = re.sub(r"[^\W\d_]+", trocar, nome)
    return novo if novo != nome else None


def analisar(products, categories, stock=()):
    """Só contas, sem banco. Devolve as listas de suspeitas."""
    ativos = [p for p in products if not p.get("deleted") and p.get("id")]
    usados = site_catalog.used_in(ativos)
    cats_adicionais = site_catalog.addon_category_ids(categories)
    nome_cat = {c.get("id"): c.get("name") for c in categories}
    motivo = {p["id"]: site_catalog.hidden_reason(p, usados, cats_adicionais) for p in ativos}
    opcoes_sem_ligacao = {normalize(o.get("name")) for p in ativos for g in p.get("option_groups") or []
                          for o in g.get("options") or [] if not o.get("product_id")} - {""}
    insumos = {normalize(s.get("name")) for s in stock if not s.get("deleted") and not s.get("product_id")} - {""}

    def linha(p, porque=""):
        return {"id": p["id"], "nome": p.get("name") or "(sem nome)", "preco": p.get("price"),
                "categoria": nome_cat.get(p.get("category_id")) or "sem categoria",
                "na_loja": motivo[p["id"]] is None, "motivo": motivo[p["id"]], "porque": porque}

    r = {"total": len(ativos), "na_loja": sum(m is None for m in motivo.values()),
         "adicionais_escondidos": [], "adicionais_visiveis": [], "teste": [], "internos": [],
         "duplicados": [], "sem_acento": []}
    grupos = defaultdict(list)
    for p in sorted(ativos, key=lambda p: normalize(p.get("name"))):
        n = normalize(p.get("name"))
        grupos[n].append(p)
        adicional = False
        if motivo[p["id"]] == site_catalog.ADDON_OPTION:
            adicional = True
            r["adicionais_escondidos"].append(linha(p, "escolha de: " + ", ".join(sorted(usados[p["id"]]))))
        elif motivo[p["id"]] == site_catalog.ADDON_CATEGORY:
            adicional = True
            r["adicionais_escondidos"].append(linha(p, "categoria de adicionais"))
        elif motivo[p["id"]] is None and (n in opcoes_sem_ligacao or _ADICIONAL.match(n)):
            adicional = True
            r["adicionais_visiveis"].append(linha(p, "mesmo nome de uma escolha, sem ligação com este produto"
                                                  if n in opcoes_sem_ligacao else "nome de adicional"))
        if n in _SEED:
            preco, foto = _SEED[n]
            provas = [t for t, ok in (("mesma foto", foto in (p.get("image_url") or "")),
                                      ("mesmo preço", abs(float(p.get("price") or 0) - preco) < 0.005)) if ok]
            r["teste"].append(linha(p, "carga de exemplo: " + (" e ".join(provas) if provas
                                                               else "só o nome é igual, pode ser seu")))
        elif _TESTE.search(n):
            r["teste"].append(linha(p, "palavra de teste no nome"))
        elif not adicional and n in insumos:
            r["internos"].append(linha(p, "mesmo nome de um insumo do estoque"))
        elif not adicional and (p.get("name") or "")[:1].islower():
            r["internos"].append(linha(p, "nome começa com minúscula"))
        sugestao = acento_sugerido(p.get("name"))
        if sugestao:
            r["sem_acento"].append(linha(p, f"sugestão: {sugestao}"))
    r["duplicados"] = [[linha(p) for p in g] for n, g in grupos.items() if n and len(g) > 1]
    return r


def _reais(v):
    try:
        return f"R$ {float(v or 0):.2f}".replace(".", ",")
    except (TypeError, ValueError):
        return "R$ ?"


def _texto(x):
    estado = "NA LOJA" if x["na_loja"] else f"fora ({x['motivo']})"
    return (f"  [{estado}] {x['nome']} · {_reais(x['preco'])} · {x['categoria']} · id {x['id'][:8]}"
            + (f"\n      {x['porque']}" if x["porque"] else ""))


def imprimir(r, saida=print):
    saida(f"{r['total']} produtos ativos, {r['na_loja']} aparecem na loja online.")
    for titulo, chave in (
            ("1a. Adicionais que a loja já esconde sozinha (nada a fazer)", "adicionais_escondidos"),
            ("1b. Prováveis adicionais que AINDA aparecem sozinhos", "adicionais_visiveis"),
            ("2a. Prováveis produtos de teste", "teste"), ("2b. Prováveis itens internos", "internos")):
        saida(f"\n== {titulo}: {len(r[chave])}")
        for x in r[chave]:
            saida(_texto(x))
    saida(f"\n== 3. Nomes duplicados: {len(r['duplicados'])}")
    for grupo in r["duplicados"]:
        saida(f"  {grupo[0]['nome']} ({len(grupo)} vezes)")
        for x in grupo:
            saida("  " + _texto(x))
    saida(f"\n== 4. Nomes sem acento: {len(r['sem_acento'])}")
    for x in r["sem_acento"]:
        saida(_texto(x))
    saida("\nNada foi alterado no banco. Para tirar um item da loja: Cardápio > chave \"Mostrar na loja online\".")


def ler(db):
    return (list(db.products.find({}, PROJ_PRODUTO)), list(db.categories.find({}, PROJ_CATEGORIA)),
            list(db.stock.find({}, PROJ_ESTOQUE)))


def main():
    url, nome_db = os.environ.get("MONGO_URL"), os.environ.get("DB_NAME")
    if not url or not nome_db:
        print("Defina MONGO_URL e DB_NAME no ambiente.", file=sys.stderr)
        return 2
    from pymongo import MongoClient
    from pymongo.errors import PyMongoError
    try:
        dados = ler(MongoClient(url, serverSelectionTimeoutMS=15000)[nome_db])
    except PyMongoError as e:
        # Só o tipo do erro: a mensagem do driver pode conter o endereço do banco.
        print(f"Erro ao acessar o MongoDB ({type(e).__name__}).", file=sys.stderr)
        return 2
    print(f"Banco: {nome_db} (somente leitura)\n")
    imprimir(analisar(*dados))
    return 0


if __name__ == "__main__":
    sys.exit(main())
