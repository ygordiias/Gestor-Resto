#!/usr/bin/env python3
"""Exporta o cardápio e o estoque em planilhas .csv para preencher o CMV.

SOMENTE LEITURA: não grava nada no banco. Lê apenas products, categories,
stock, recipes e technical_sheets (nenhum dado de cliente).

Gera, FORA do repositório (padrão: ~/cmv_planilhas/):
  produtos.csv          um produto por linha; preencha "custo_manual_novo"
                        (R$ por unidade vendida) quando não houver receita.
  insumos.csv           itens de estoque existentes (pode corrigir o custo)
                        e linhas vazias para cadastrar insumos novos.
  receitas_modelo.csv   uma linha por ingrediente: produto, insumo,
                        quantidade, unidade (un/g/kg/ml/l). Para produtos
                        com ficha técnica em texto vem uma SUGESTÃO marcada
                        "A CONFERIR" (o importador recusa a linha enquanto a
                        marca estiver lá).
  LEIAME.txt            como preencher e importar.

Formato: separador ";", UTF-8 com BOM, vírgula decimal (abre direto no
LibreOffice em português). Não sobrescreve planilhas já existentes sem
--sobrescrever (para não perder o que você já preencheu).

Lê MONGO_URL e DB_NAME das variáveis de ambiente (não lê .env).

Uso:
    python3 backend/scripts/exportar_cardapio_cmv.py
    python3 backend/scripts/exportar_cardapio_cmv.py --pasta ~/cmv_planilhas --linhas-novas 40
Depois de preencher: backend/scripts/importar_cmv.py (simulação por padrão).
"""
import argparse
import csv
import os
import re
import sys
import unicodedata
from pathlib import Path

from pymongo import MongoClient
from pymongo.errors import PyMongoError

REPO_ROOT = Path(__file__).resolve().parents[2]
PASTA_PADRAO = Path.home() / "cmv_planilhas"
A_CONFERIR = "A CONFERIR"

ARQ_PRODUTOS = "produtos.csv"
ARQ_INSUMOS = "insumos.csv"
ARQ_RECEITAS = "receitas_modelo.csv"
ARQ_LEIAME = "LEIAME.txt"

COLS_PRODUTOS = ["product_id", "nome", "categoria", "preco_venda", "custo_manual_atual",
                 "tem_receita", "tem_ficha_tecnica", "custo_manual_novo"]
COLS_INSUMOS = ["insumo_id", "nome", "unidade", "custo_por_unidade", "tipo"]
COLS_RECEITAS = ["product_id", "produto", "insumo_id", "insumo", "quantidade", "unidade",
                 "conferir", "observacao"]

# ---------------------------------------------------------------- unidades
# Mesma tabela de server.py (_UNIT_ALIASES/_UNIT_FACTORS); repetida aqui para
# o script não importar o servidor inteiro.
UNIT_ALIASES = {
    "g": "gram", "gr": "gram", "grama": "gram", "gramas": "gram", "gram": "gram",
    "kg": "kg", "quilo": "kg", "quilograma": "kg",
    "ml": "ml", "mililitro": "ml",
    "l": "liter", "lt": "liter", "litro": "liter", "liter": "liter",
    "un": "unit", "und": "unit", "unidade": "unit", "unit": "unit",
}
UNIT_DIM = {"gram": "massa", "kg": "massa", "ml": "volume", "liter": "volume", "unit": "unidade"}
UNIT_CURTA = {"gram": "g", "kg": "kg", "ml": "ml", "liter": "l", "unit": "un"}


def normalizar_unidade(texto):
    """Nome canônico (gram, kg, ml, liter, unit) ou None."""
    if texto is None:
        return None
    return UNIT_ALIASES.get(str(texto).strip().lower())


def chave_nome(texto):
    """Nome para comparação: sem acento, minúsculo, espaços simples."""
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(t.casefold().split())


def fmt_num(valor, casas=6):
    """Número com vírgula decimal, sem zeros sobrando; vazio se None."""
    if valor is None or valor == "":
        return ""
    s = f"{float(valor):.{casas}f}".rstrip("0").rstrip(".")
    return s.replace(".", ",") if s not in ("", "-0") else "0"


def fmt_preco(valor):
    return f"{float(valor or 0):.2f}".replace(".", ",")


def sim_nao(v):
    return "sim" if v else "não"


def pasta_fora_do_repo(pasta):
    pasta = Path(pasta).expanduser().resolve()
    try:
        pasta.relative_to(REPO_ROOT)
    except ValueError:
        return pasta
    raise ValueError(f"A pasta não pode ficar dentro do repositório ({REPO_ROOT}).")


def nome_insumo(stock, produtos_por_id):
    """Igual a _stock_item_name do servidor: stock.name; senão nome do produto ligado; senão id."""
    nome = stock.get("name") or ""
    if not nome and stock.get("product_id"):
        prod = produtos_por_id.get(stock["product_id"])
        nome = prod.get("name", "") if prod else stock["product_id"]
    return nome or stock.get("id", "")


# ---------------------------------------------------------------- sugestão da ficha técnica
_RE_QTD = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*([^\d\s].*)?$")


def sugerir_quantidade(texto):
    """'150g' -> ('150', 'g', ''); '2 fatias' -> ('', '', motivo). Nunca inventa."""
    texto = str(texto or "").strip()
    if not texto:
        return "", "", "ficha sem quantidade"
    m = _RE_QTD.match(texto)
    if not m:
        return "", "", f"quantidade na ficha: '{texto}'"
    numero, resto = m.group(1).replace(".", ","), (m.group(2) or "").strip()
    if not resto:
        return numero, "", f"ficha sem unidade: '{texto}'"
    unidade = normalizar_unidade(resto)
    if unidade is None:
        return "", "", f"quantidade na ficha: '{texto}'"
    return numero, UNIT_CURTA[unidade], ""


# ---------------------------------------------------------------- leitura (somente leitura)
def carregar(db):
    p = {"_id": 0}
    return {
        "products": list(db.products.find({}, p)),
        "categories": list(db.categories.find({}, p)),
        "stock": list(db.stock.find({}, p)),
        "recipes": list(db.recipes.find({}, p)),
        "sheets": list(db.technical_sheets.find({}, p)),
    }


def montar_linhas(dados, linhas_novas):
    produtos = sorted(dados["products"], key=lambda d: (chave_nome(d.get("name")), d.get("id", "")))
    por_id = {d["id"]: d for d in dados["products"] if d.get("id")}
    categorias = {c.get("id"): c.get("name", "") for c in dados["categories"]}
    # qualquer receita conta (mesmo vazia): o importador não sobrescreve receita existente
    com_receita = {r.get("product_id") for r in dados["recipes"]}
    fichas = {}
    for s in dados["sheets"]:
        if s.get("product_id") and any(str(i.get("name", "")).strip() for i in s.get("ingredients") or []):
            fichas.setdefault(s["product_id"], s)

    linhas_prod = []
    for p in produtos:
        linhas_prod.append({
            "product_id": p.get("id", ""),
            "nome": p.get("name", ""),
            "categoria": categorias.get(p.get("category_id"), ""),
            "preco_venda": fmt_preco(p.get("price")),
            "custo_manual_atual": fmt_preco(p.get("cost")),
            "tem_receita": sim_nao(p.get("id") in com_receita),
            "tem_ficha_tecnica": sim_nao(p.get("id") in fichas),
            "custo_manual_novo": "",
        })

    estoque = sorted(dados["stock"], key=lambda s: chave_nome(nome_insumo(s, por_id)))
    linhas_ins = []
    nomes_estoque = {}
    for s in estoque:
        nome = nome_insumo(s, por_id)
        nomes_estoque.setdefault(chave_nome(nome), []).append(s)
        unidade = normalizar_unidade(s.get("unit"))
        linhas_ins.append({
            "insumo_id": s.get("id", ""),
            "nome": nome,
            "unidade": UNIT_CURTA.get(unidade, str(s.get("unit") or "")),
            "custo_por_unidade": fmt_num(s.get("unit_cost") or 0),
            "tipo": s.get("stock_type", ""),
        })
    linhas_ins += [{c: "" for c in COLS_INSUMOS} for _ in range(max(0, linhas_novas))]

    linhas_rec = []
    for p in produtos:
        pid = p.get("id")
        if pid in com_receita or pid not in fichas:
            continue  # já tem receita (não é sobrescrita) ou não há texto para sugerir
        for ing in fichas[pid].get("ingredients") or []:
            nome_ficha = str(ing.get("name", "")).strip()
            if not nome_ficha:
                continue
            qtd, uni, obs = sugerir_quantidade(ing.get("quantity"))
            candidatos = nomes_estoque.get(chave_nome(nome_ficha), [])
            insumo_id = candidatos[0]["id"] if len(candidatos) == 1 else ""
            notas = [obs] if obs else []
            if not candidatos:
                notas.append("insumo não cadastrado: cadastre em insumos.csv ou troque pelo nome certo")
            elif len(candidatos) > 1:
                notas.append("há mais de um insumo com este nome: informe insumo_id")
            linhas_rec.append({
                "product_id": pid, "produto": p.get("name", ""),
                "insumo_id": insumo_id, "insumo": nome_ficha,
                "quantidade": qtd, "unidade": uni,
                "conferir": A_CONFERIR,
                "observacao": "; ".join(["sugestão da ficha técnica"] + notas),
            })

    resumo = {
        "produtos": len(produtos),
        "com_receita": sum(1 for p in produtos if p.get("id") in com_receita),
        "com_custo_manual": sum(1 for p in produtos
                                if p.get("id") not in com_receita and float(p.get("cost") or 0) > 0),
        "sem_nada": sum(1 for p in produtos
                        if p.get("id") not in com_receita and not float(p.get("cost") or 0) > 0),
        "com_ficha": sum(1 for p in produtos if p.get("id") in fichas),
        "insumos": len(estoque),
        "insumos_sem_custo": sum(1 for s in estoque if not float(s.get("unit_cost") or 0) > 0),
        "insumos_nome_repetido": sorted(k for k, v in nomes_estoque.items() if len(v) > 1),
        "sugestoes": len(linhas_rec),
    }
    return linhas_prod, linhas_ins, linhas_rec, resumo


# ---------------------------------------------------------------- escrita (só arquivos locais)
LEIAME = """Planilhas de CMV - como preencher

Abra os .csv no LibreOffice (separador ";", UTF-8). Use vírgula decimal e
NÃO use separador de milhar (1500 ou 1,5; nunca 1.500). Salve mantendo o
formato CSV.

produtos.csv
  custo_manual_novo: custo em R$ de 1 unidade vendida, para produtos SEM
  receita (ex.: lata de refrigerante). Vazio = não muda nada.
  Não altere product_id nem nome.

insumos.csv
  Linhas com insumo_id: insumos já cadastrados. Pode corrigir só o
  custo_por_unidade (R$ por 1 un / 1 g / 1 kg / 1 ml / 1 l, conforme a
  unidade). Nome e unidade de insumo existente não são alterados aqui.
  Linhas sem insumo_id: insumos NOVOS. Preencha nome, unidade
  (un, g, kg, ml ou l) e custo_por_unidade. Entram com estoque 0.

receitas_modelo.csv
  Uma linha por ingrediente de 1 porção vendida:
  produto (ou product_id), insumo (nome igual ao de insumos.csv, ou
  insumo_id), quantidade e unidade (un, g, kg, ml ou l; precisa ser
  compatível com a unidade do insumo: g/kg com g/kg, ml/l com ml/l, un com un).
  Linhas "A CONFERIR" foram sugeridas a partir da ficha técnica: confira
  e APAGUE "A CONFERIR" da coluna conferir; enquanto a marca estiver lá o
  importador recusa a linha. Produtos que já têm receita não aparecem e não
  são alterados (use a tela Cardápio).

Importar (simulação primeiro, nada é gravado):
  python3 backend/scripts/importar_cmv.py --pasta {pasta}
"""


def escrever_csv(caminho, colunas, linhas):
    with open(caminho, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=colunas, delimiter=";", quoting=csv.QUOTE_MINIMAL)
        w.writeheader()
        w.writerows(linhas)


def parse_args(argv):
    ap = argparse.ArgumentParser(description="Exporta cardápio e estoque em .csv para preencher o CMV (somente leitura).")
    ap.add_argument("--pasta", default=str(PASTA_PADRAO), help="pasta de saída (padrão: ~/cmv_planilhas; nunca dentro do repositório)")
    ap.add_argument("--linhas-novas", type=int, default=30, help="linhas vazias para insumos novos (padrão: 30)")
    ap.add_argument("--sobrescrever", action="store_true", help="substitui planilhas que já existem na pasta")
    return ap.parse_args(argv)


def main(argv=None, client_factory=MongoClient):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    try:
        pasta = pasta_fora_do_repo(args.pasta)
    except ValueError as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2
    arquivos = [pasta / n for n in (ARQ_PRODUTOS, ARQ_INSUMOS, ARQ_RECEITAS, ARQ_LEIAME)]
    existentes = [a.name for a in arquivos if a.exists()]
    if existentes and not args.sobrescrever:
        print(f"Erro: já existem em {pasta}: {', '.join(existentes)}. "
              "Mova-os (podem estar preenchidos) ou use --sobrescrever.", file=sys.stderr)
        return 2

    mongo_url, db_name = os.environ.get("MONGO_URL"), os.environ.get("DB_NAME")
    faltando = [n for n, v in (("MONGO_URL", mongo_url), ("DB_NAME", db_name)) if not v]
    if faltando:
        print(f"Erro: defina as variáveis de ambiente: {', '.join(faltando)}", file=sys.stderr)
        return 2
    kwargs = {"serverSelectionTimeoutMS": 10000, "connectTimeoutMS": 10000}
    if mongo_url.startswith("mongodb+srv://") or "mongodb.net" in mongo_url:
        kwargs["tls"] = True

    try:
        client = client_factory(mongo_url, **kwargs)
        try:
            dados = carregar(client[db_name])
        finally:
            client.close()
    except PyMongoError as exc:
        print(f"ERRO no banco ({type(exc).__name__}). Nada foi gerado.", file=sys.stderr)
        return 1

    prod, ins, rec, r = montar_linhas(dados, args.linhas_novas)
    pasta.mkdir(parents=True, exist_ok=True)
    escrever_csv(pasta / ARQ_PRODUTOS, COLS_PRODUTOS, prod)
    escrever_csv(pasta / ARQ_INSUMOS, COLS_INSUMOS, ins)
    escrever_csv(pasta / ARQ_RECEITAS, COLS_RECEITAS, rec)
    (pasta / ARQ_LEIAME).write_text(LEIAME.format(pasta=pasta), encoding="utf-8")

    print(f"Planilhas geradas em {pasta} (nada foi gravado no banco):")
    for a in arquivos:
        print(f"  {a.name}")
    print()
    print(f"produtos: {r['produtos']}  | com receita: {r['com_receita']}  | só custo manual: "
          f"{r['com_custo_manual']}  | sem receita e sem custo: {r['sem_nada']}  | com ficha técnica: {r['com_ficha']}")
    print(f"insumos: {r['insumos']}  | sem custo: {r['insumos_sem_custo']}")
    if r["insumos_nome_repetido"]:
        print(f"ATENÇÃO: insumos com nome repetido (use insumo_id nas receitas): "
              f"{', '.join(r['insumos_nome_repetido'])}")
    print(f"linhas sugeridas da ficha técnica (A CONFERIR): {r['sugestoes']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
