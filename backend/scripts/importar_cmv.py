#!/usr/bin/env python3
"""Importa as planilhas de CMV geradas por exportar_cardapio_cmv.py.

SIMULAÇÃO É O PADRÃO: sem --apply, nada é gravado.

Lê da pasta (padrão ~/cmv_planilhas/), cada arquivo é opcional:
  produtos.csv         custo_manual_novo -> products.cost
  insumos.csv          linhas com insumo_id: corrige stock.unit_cost;
                       linhas sem insumo_id: cria insumo novo (estoque 0)
  receitas_modelo.csv  cria receitas (recipes) para produtos SEM receita

Regras de segurança:
  - Não apaga nada e não sobrescreve receita existente (produto que já tem
    receita é recusado: altere pela tela Cardápio). Nome/unidade de insumo
    existente não são alterados.
  - Recusa: unidade desconhecida ou incompatível com o insumo, insumo
    duplicado (novo com nome de um existente ou repetido), linha ambígua
    (nome que casa com mais de um produto/insumo, id e nome que não batem,
    mesmo insumo duas vezes na receita, linha incompleta, número com
    separador de milhar), linha ainda marcada "A CONFERIR", valor negativo.
    Se houver QUALQUER recusa, nada é gravado; todas são listadas.
  - Mostra tudo que vai mudar (com o CMV resultante) antes de gravar.
  - --apply pede a confirmação digitada CONFIRMO, salva backup em
    ~/backup_cmv_AAAAMMDD_HHMM.json (fora do repositório) e grava numa
    transação: tudo ou nada. Sem suporte a transação, para sem gravar.

Lê MONGO_URL e DB_NAME das variáveis de ambiente (não lê .env).
Não lê nem imprime dados de clientes.

Uso:
    python3 backend/scripts/importar_cmv.py                 # simulação
    python3 backend/scripts/importar_cmv.py --apply         # grava (pede CONFIRMO)
"""
import argparse
import csv
import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from exportar_cardapio_cmv import (A_CONFERIR, ARQ_INSUMOS, ARQ_PRODUTOS, ARQ_RECEITAS, COLS_INSUMOS,
                                   COLS_PRODUTOS, COLS_RECEITAS, PASTA_PADRAO, REPO_ROOT, UNIT_CURTA,
                                   UNIT_DIM, carregar, chave_nome, fmt_num, fmt_preco, nome_insumo,
                                   normalizar_unidade, pasta_fora_do_repo)

CONFIRMACAO = "CONFIRMO"
UNIT_FATOR = {"gram": 1.0, "kg": 1000.0, "ml": 1.0, "liter": 1000.0, "unit": 1.0}


class Recusa(Exception):
    """Importação recusada: nada será gravado."""

    def __init__(self, motivos):
        self.motivos = motivos if isinstance(motivos, list) else [motivos]
        super().__init__("; ".join(self.motivos))


# ---------------------------------------------------------------- leitura dos .csv
def ler_csv(caminho, colunas):
    """Lista de (nº da linha, dict). Aceita ';', ',' ou tab como separador."""
    texto = caminho.read_text(encoding="utf-8-sig")
    cabecalho = texto.splitlines()[0] if texto.strip() else ""
    sep = max((";", ",", "\t"), key=cabecalho.count)
    leitor = csv.DictReader(texto.splitlines(), delimiter=sep)
    faltando = [c for c in colunas if c not in (leitor.fieldnames or [])]
    if faltando:
        raise Recusa(f"{caminho.name}: colunas faltando: {', '.join(faltando)}")
    linhas = []
    for n, row in enumerate(leitor, start=2):
        linhas.append((n, {c: str(row.get(c) or "").strip() for c in colunas}))
    return linhas


_RE_MILHAR = re.compile(r"^\d{1,3}\.\d{3}$")


def ler_numero(texto):
    """'12,5' ou '12.5' -> 12.5. Recusa separador de milhar e '1.500' (ambíguo)."""
    t = texto.replace("R$", "").replace(" ", "")
    if "." in t and "," in t:
        raise ValueError(f"'{texto}': use só vírgula decimal, sem separador de milhar")
    if _RE_MILHAR.match(t):
        raise ValueError(f"'{texto}' é ambíguo (milhar ou decimal?): escreva 1500 ou 1,5")
    try:
        return float(t.replace(",", "."))
    except ValueError:
        raise ValueError(f"'{texto}' não é um número") from None


def vazia(row):
    return not any(row.values())


# ---------------------------------------------------------------- planejamento (somente leitura)
def planejar(dados, pasta):
    """Lê as planilhas, confere tudo contra o banco e devolve o plano. Junta TODAS as recusas."""
    erros = []
    produtos = {p["id"]: p for p in dados["products"] if p.get("id")}
    produtos_por_nome = {}
    for p in produtos.values():
        produtos_por_nome.setdefault(chave_nome(p.get("name")), []).append(p)
    estoque = {s["id"]: s for s in dados["stock"] if s.get("id")}
    estoque_nome = {sid: nome_insumo(s, produtos) for sid, s in estoque.items()}
    insumos_por_nome = {}
    for sid, nome in estoque_nome.items():
        insumos_por_nome.setdefault(chave_nome(nome), []).append(sid)
    tem_receita = {r.get("product_id") for r in dados["recipes"]}

    plano = {"custos_produto": [], "custos_insumo": [], "insumos_novos": [], "receitas": [],
             "arquivos": []}
    custo_insumo = {sid: float(s.get("unit_cost") or 0) for sid, s in estoque.items()}
    unidade_insumo = {sid: normalizar_unidade(s.get("unit")) for sid, s in estoque.items()}

    # ---- produtos.csv
    arq = pasta / ARQ_PRODUTOS
    if arq.exists():
        plano["arquivos"].append(arq.name)
        vistos = set()
        for n, row in ler_csv(arq, COLS_PRODUTOS):
            onde = f"{arq.name} linha {n}"
            if not row["custo_manual_novo"]:
                continue
            pid = row["product_id"]
            if not pid:
                erros.append(f"{onde}: sem product_id (este script não cria produtos)")
                continue
            if pid in vistos:
                erros.append(f"{onde}: product_id repetido")
                continue
            vistos.add(pid)
            prod = produtos.get(pid)
            if not prod:
                erros.append(f"{onde}: produto {pid} não existe")
                continue
            if row["nome"] and chave_nome(row["nome"]) != chave_nome(prod.get("name")):
                erros.append(f"{onde}: nome '{row['nome']}' não bate com o produto {pid} "
                             f"('{prod.get('name')}'): linha deslocada?")
                continue
            try:
                novo = ler_numero(row["custo_manual_novo"])
            except ValueError as exc:
                erros.append(f"{onde}: custo_manual_novo {exc}")
                continue
            if novo < 0:
                erros.append(f"{onde}: custo negativo")
                continue
            atual = float(prod.get("cost") or 0)
            if round(novo, 2) == round(atual, 2):
                continue
            plano["custos_produto"].append({"product_id": pid, "nome": prod.get("name", ""),
                                            "antes": prod.get("cost"), "depois": round(novo, 2)})

    # ---- insumos.csv
    arq = pasta / ARQ_INSUMOS
    novos_por_nome = {}
    if arq.exists():
        plano["arquivos"].append(arq.name)
        vistos = set()
        for n, row in ler_csv(arq, COLS_INSUMOS):
            onde = f"{arq.name} linha {n}"
            if vazia(row):
                continue
            sid = row["insumo_id"]
            if sid:  # existente: só o custo
                if sid in vistos:
                    erros.append(f"{onde}: insumo_id repetido")
                    continue
                vistos.add(sid)
                s = estoque.get(sid)
                if not s:
                    erros.append(f"{onde}: insumo {sid} não existe")
                    continue
                if row["nome"] and chave_nome(row["nome"]) != chave_nome(estoque_nome[sid]):
                    erros.append(f"{onde}: nome '{row['nome']}' diferente do cadastrado "
                                 f"('{estoque_nome[sid]}'); nome de insumo existente não é alterado aqui")
                    continue
                if row["unidade"] and normalizar_unidade(row["unidade"]) != unidade_insumo[sid]:
                    erros.append(f"{onde}: unidade '{row['unidade']}' diferente da cadastrada "
                                 f"('{s.get('unit')}'); unidade de insumo existente não é alterada aqui")
                    continue
                if not row["custo_por_unidade"]:
                    continue
                try:
                    novo = ler_numero(row["custo_por_unidade"])
                except ValueError as exc:
                    erros.append(f"{onde}: custo_por_unidade {exc}")
                    continue
                if novo < 0:
                    erros.append(f"{onde}: custo negativo")
                    continue
                if abs(round(novo, 6) - round(custo_insumo[sid], 6)) < 1e-9:
                    continue
                plano["custos_insumo"].append({"id": sid, "nome": estoque_nome[sid], "unidade": s.get("unit"),
                                               "antes": s.get("unit_cost"), "depois": round(novo, 6)})
                custo_insumo[sid] = round(novo, 6)
            else:  # novo
                nome = " ".join(row["nome"].split())
                if not nome:
                    erros.append(f"{onde}: insumo novo sem nome")
                    continue
                chave = chave_nome(nome)
                if chave in insumos_por_nome:
                    erros.append(f"{onde}: insumo duplicado: '{nome}' já existe no estoque "
                                 f"(id {', '.join(insumos_por_nome[chave])})")
                    continue
                if chave in novos_por_nome:
                    erros.append(f"{onde}: insumo duplicado: '{nome}' aparece mais de uma vez na planilha")
                    continue
                unidade = normalizar_unidade(row["unidade"])
                if unidade is None:
                    erros.append(f"{onde}: unidade '{row['unidade']}' inválida (use un, g, kg, ml ou l)")
                    continue
                if not row["custo_por_unidade"]:
                    erros.append(f"{onde}: insumo novo sem custo_por_unidade")
                    continue
                try:
                    custo = ler_numero(row["custo_por_unidade"])
                except ValueError as exc:
                    erros.append(f"{onde}: custo_por_unidade {exc}")
                    continue
                if custo < 0:
                    erros.append(f"{onde}: custo negativo")
                    continue
                novo = {"id": str(uuid.uuid4()), "name": nome, "unit": unidade, "unit_cost": round(custo, 6)}
                novos_por_nome[chave] = novo
                plano["insumos_novos"].append(novo)
                custo_insumo[novo["id"]] = novo["unit_cost"]
                unidade_insumo[novo["id"]] = unidade

    # ---- receitas_modelo.csv
    arq = pasta / ARQ_RECEITAS
    if arq.exists():
        plano["arquivos"].append(arq.name)
        receitas = {}  # product_id -> {"ingredientes": [...], "linhas": [...]}
        com_erro = set()
        for n, row in ler_csv(arq, COLS_RECEITAS):
            onde = f"{arq.name} linha {n}"
            if vazia(row):
                continue
            if row["conferir"].strip().upper() == A_CONFERIR:
                erros.append(f"{onde}: ainda marcada '{A_CONFERIR}' ({row['produto']} / {row['insumo']}): "
                             "confira e apague a marca")
                continue
            # produto
            pid = row["product_id"]
            if pid:
                prod = produtos.get(pid)
                if not prod:
                    erros.append(f"{onde}: produto {pid} não existe")
                    continue
                if row["produto"] and chave_nome(row["produto"]) != chave_nome(prod.get("name")):
                    erros.append(f"{onde}: produto '{row['produto']}' não bate com o id {pid} ('{prod.get('name')}')")
                    continue
            else:
                cands = produtos_por_nome.get(chave_nome(row["produto"]), []) if row["produto"] else []
                if not row["produto"]:
                    erros.append(f"{onde}: linha sem produto")
                    continue
                if not cands:
                    erros.append(f"{onde}: produto '{row['produto']}' não encontrado")
                    continue
                if len(cands) > 1:
                    erros.append(f"{onde}: produto '{row['produto']}' é ambíguo ({len(cands)} produtos com esse nome): informe product_id")
                    continue
                prod = cands[0]
                pid = prod["id"]
            if pid in tem_receita:
                erros.append(f"{onde}: '{prod.get('name')}' já tem receita; não é sobrescrita (altere pela tela Cardápio)")
                com_erro.add(pid)
                continue
            # insumo
            sid = row["insumo_id"]
            if sid:
                if sid in estoque:
                    nome_ok = estoque_nome[sid]
                else:
                    erros.append(f"{onde}: insumo {sid} não existe")
                    com_erro.add(pid)
                    continue
                if row["insumo"] and chave_nome(row["insumo"]) != chave_nome(nome_ok):
                    erros.append(f"{onde}: insumo '{row['insumo']}' não bate com o id {sid} ('{nome_ok}')")
                    com_erro.add(pid)
                    continue
                nome_ins = nome_ok
            else:
                chave = chave_nome(row["insumo"])
                if not chave:
                    erros.append(f"{onde}: linha sem insumo")
                    com_erro.add(pid)
                    continue
                cands = list(insumos_por_nome.get(chave, []))
                if chave in novos_por_nome:
                    cands.append(novos_por_nome[chave]["id"])
                if not cands:
                    erros.append(f"{onde}: insumo '{row['insumo']}' não cadastrado (inclua em insumos.csv)")
                    com_erro.add(pid)
                    continue
                if len(cands) > 1:
                    erros.append(f"{onde}: insumo '{row['insumo']}' é ambíguo ({len(cands)} com esse nome): informe insumo_id")
                    com_erro.add(pid)
                    continue
                sid = cands[0]
                nome_ins = estoque_nome.get(sid) or novos_por_nome[chave]["name"]
            # quantidade e unidade
            try:
                qtd = ler_numero(row["quantidade"]) if row["quantidade"] else None
            except ValueError as exc:
                erros.append(f"{onde}: quantidade {exc}")
                com_erro.add(pid)
                continue
            if qtd is None or qtd <= 0:
                erros.append(f"{onde}: quantidade precisa ser maior que zero")
                com_erro.add(pid)
                continue
            unidade = normalizar_unidade(row["unidade"])
            if unidade is None:
                erros.append(f"{onde}: unidade '{row['unidade']}' inválida (use un, g, kg, ml ou l)")
                com_erro.add(pid)
                continue
            uni_ins = unidade_insumo.get(sid)
            if uni_ins is None or UNIT_DIM[unidade] != UNIT_DIM[uni_ins]:
                erros.append(f"{onde}: unidade incompatível: receita em {UNIT_CURTA[unidade]}, "
                             f"insumo '{nome_ins}' em {UNIT_CURTA.get(uni_ins, '?')}")
                com_erro.add(pid)
                continue
            rec = receitas.setdefault(pid, {"product": prod, "ingredientes": []})
            if any(i["stock_item_id"] == sid for i in rec["ingredientes"]):
                erros.append(f"{onde}: '{nome_ins}' aparece duas vezes na receita de '{prod.get('name')}'")
                com_erro.add(pid)
                continue
            rec["ingredientes"].append({"stock_item_id": sid, "quantity": qtd, "unit": unidade,
                                        "_nome": nome_ins, "_linha": n})
        for pid, rec in receitas.items():
            if pid in com_erro:
                continue
            custo, sem_custo = 0.0, []
            for i in rec["ingredientes"]:
                na_unidade_insumo = i["quantity"] * UNIT_FATOR[i["unit"]] / UNIT_FATOR[unidade_insumo[i["stock_item_id"]]]
                custo += na_unidade_insumo * custo_insumo[i["stock_item_id"]]
                if not custo_insumo[i["stock_item_id"]] > 0:
                    sem_custo.append(i["_nome"])
            plano["receitas"].append({"product_id": pid, "nome": rec["product"].get("name", ""),
                                      "preco": float(rec["product"].get("price") or 0),
                                      "ingredientes": rec["ingredientes"], "custo": round(custo, 2),
                                      "sem_custo": sem_custo})

    if not plano["arquivos"]:
        erros.append(f"nenhuma planilha encontrada em {pasta} "
                     f"({ARQ_PRODUTOS}, {ARQ_INSUMOS} ou {ARQ_RECEITAS})")
    if erros:
        raise Recusa(erros)
    return plano


def imprimir_plano(plano, apply):
    print(f"=== {'GRAVAÇÃO' if apply else 'SIMULAÇÃO (dry-run): nada será gravado'} ===")
    print(f"planilhas lidas: {', '.join(plano['arquivos'])}")
    print()
    print(f"--- custo manual de produtos: {len(plano['custos_produto'])} ---")
    for c in plano["custos_produto"]:
        print(f"  {c['nome']}: {fmt_preco(c['antes'])} -> {fmt_preco(c['depois'])}")
    print(f"--- custo de insumos existentes: {len(plano['custos_insumo'])} ---")
    for c in plano["custos_insumo"]:
        print(f"  {c['nome']} ({c['unidade']}): {fmt_num(c['antes'] or 0)} -> {fmt_num(c['depois'])}")
    print(f"--- insumos novos (estoque 0): {len(plano['insumos_novos'])} ---")
    for s in plano["insumos_novos"]:
        print(f"  {s['name']} ({UNIT_CURTA[s['unit']]}): custo {fmt_num(s['unit_cost'])} por {UNIT_CURTA[s['unit']]}")
    print(f"--- receitas novas: {len(plano['receitas'])} ---")
    for r in plano["receitas"]:
        margem = f"{(r['preco'] - r['custo']) / r['preco'] * 100:.1f}%" if r["preco"] > 0 else "-"
        print(f"  {r['nome']}: custo {fmt_preco(r['custo'])} | preço {fmt_preco(r['preco'])} | margem {margem}")
        for i in r["ingredientes"]:
            print(f"      {fmt_num(i['quantity'])} {UNIT_CURTA[i['unit']]} {i['_nome']}")
        if r["sem_custo"]:
            print(f"      ATENÇÃO: insumo sem custo, CMV continuará incompleto: {', '.join(r['sem_custo'])}")
    print()
    if plano["insumos_novos"] and plano["receitas"]:
        print("Obs.: insumo novo entra com estoque 0; até dar entrada, cada venda deixa o estoque negativo")
        print("e aparece em 'falhas de baixa' (não bloqueia a venda).")
        print()


def plano_vazio(plano):
    return not any(plano[k] for k in ("custos_produto", "custos_insumo", "insumos_novos", "receitas"))


# ---------------------------------------------------------------- backup e gravação
def caminho_backup(backup_dir, agora=None):
    pasta = Path(backup_dir).expanduser().resolve()
    try:
        pasta.relative_to(REPO_ROOT)
        raise Recusa(f"A pasta de backup não pode ficar dentro do repositório ({REPO_ROOT}).")
    except ValueError:
        pass
    agora = agora or datetime.now()
    return pasta / f"backup_cmv_{agora.strftime('%Y%m%d_%H%M')}.json"


def salvar_backup(db, plano, caminho):
    if caminho.exists():
        raise Recusa(f"Backup {caminho} já existe; aguarde um minuto ou use outra --backup-dir.")
    dados = {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "motivo": "importar_cmv.py: estado anterior dos documentos alterados e ids criados",
        "products_antes": [db.products.find_one({"id": c["product_id"]}, {"_id": 0}) for c in plano["custos_produto"]],
        "stock_antes": [db.stock.find_one({"id": c["id"]}, {"_id": 0}) for c in plano["custos_insumo"]],
        "stock_criados_ids": [s["id"] for s in plano["insumos_novos"]],
        "recipes_criadas_product_ids": [r["product_id"] for r in plano["receitas"]],
    }
    caminho.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2, default=str)
        f.flush()
        os.fsync(f.fileno())
    json.loads(caminho.read_text(encoding="utf-8"))
    return caminho


def aplicar(client, db, plano):
    """Grava tudo numa transação, reconferindo o banco dentro dela."""
    agora = datetime.now(timezone.utc).isoformat()
    with client.start_session() as session:
        with session.start_transaction():
            for c in plano["custos_produto"]:
                atual = db.products.find_one({"id": c["product_id"]}, {"_id": 0}, session=session)
                if not atual or atual.get("cost") != c["antes"]:
                    raise Recusa(f"produto '{c['nome']}' mudou desde a simulação. Rode de novo.")
                res = db.products.update_one({"id": c["product_id"]}, {"$set": {"cost": c["depois"]}}, session=session)
                if res.matched_count != 1:
                    raise Recusa(f"produto '{c['nome']}' não foi atualizado.")
            for c in plano["custos_insumo"]:
                atual = db.stock.find_one({"id": c["id"]}, {"_id": 0}, session=session)
                if not atual or atual.get("unit_cost") != c["antes"]:
                    raise Recusa(f"insumo '{c['nome']}' mudou desde a simulação. Rode de novo.")
                res = db.stock.update_one({"id": c["id"]},
                                          {"$set": {"unit_cost": c["depois"], "last_updated": agora}}, session=session)
                if res.matched_count != 1:
                    raise Recusa(f"insumo '{c['nome']}' não foi atualizado.")
            if plano["insumos_novos"]:
                nomes = {chave_nome(s["name"]) for s in plano["insumos_novos"]}
                for s in db.stock.find({}, {"_id": 0}, session=session):
                    if chave_nome(s.get("name")) in nomes:
                        raise Recusa(f"insumo '{s.get('name')}' foi cadastrado desde a simulação. Rode de novo.")
                db.stock.insert_many([{
                    "id": s["id"], "product_id": None, "name": s["name"], "category": None,
                    "stock_type": "raw_material", "quantity": 0.0, "unit": s["unit"],
                    "min_quantity": 0.0, "max_quantity": 100.0, "unit_cost": s["unit_cost"],
                    "last_updated": agora,
                } for s in plano["insumos_novos"]], session=session)
            if plano["receitas"]:
                for r in plano["receitas"]:
                    if db.recipes.find_one({"product_id": r["product_id"]}, {"_id": 0}, session=session):
                        raise Recusa(f"'{r['nome']}' ganhou receita desde a simulação. Rode de novo.")
                db.recipes.insert_many([{
                    "id": str(uuid.uuid4()), "product_id": r["product_id"],
                    "ingredients": [{"stock_item_id": i["stock_item_id"], "quantity": i["quantity"], "unit": i["unit"]}
                                    for i in r["ingredientes"]],
                    "created_at": agora, "updated_at": agora,
                } for r in plano["receitas"]], session=session)


def _transacao_nao_suportada(exc):
    code = getattr(exc, "code", None)
    text = str(exc).lower()
    return code in (20, 263) or "replica set" in text or "transaction numbers" in text


# ---------------------------------------------------------------- main
def parse_args(argv):
    ap = argparse.ArgumentParser(description="Importa as planilhas de CMV (simulação por padrão).")
    ap.add_argument("--pasta", default=str(PASTA_PADRAO), help="pasta das planilhas (padrão: ~/cmv_planilhas)")
    ap.add_argument("--apply", action="store_true", help="grava de verdade (sem isto, só simula)")
    ap.add_argument("--backup-dir", default=str(Path.home()),
                    help="pasta do backup (padrão: sua pasta pessoal; nunca dentro do repositório)")
    return ap.parse_args(argv)


def main(argv=None, client_factory=MongoClient, entrada=input):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    mongo_url, db_name = os.environ.get("MONGO_URL"), os.environ.get("DB_NAME")
    faltando = [n for n, v in (("MONGO_URL", mongo_url), ("DB_NAME", db_name)) if not v]
    if faltando:
        print(f"Erro: defina as variáveis de ambiente: {', '.join(faltando)}", file=sys.stderr)
        return 2
    kwargs = {"serverSelectionTimeoutMS": 10000, "connectTimeoutMS": 10000}
    if mongo_url.startswith("mongodb+srv://") or "mongodb.net" in mongo_url:
        kwargs["tls"] = True

    try:
        pasta = Path(args.pasta).expanduser().resolve()
        if args.apply:
            pasta_fora_do_repo(args.backup_dir)
        client = client_factory(mongo_url, **kwargs)
        try:
            db = client[db_name]
            plano = planejar(carregar(db), pasta)
            imprimir_plano(plano, args.apply)
            if plano_vazio(plano):
                print("Nada a importar.")
                return 0
            if not args.apply:
                print("DRY-RUN: nada foi gravado. Para gravar, rode de novo com --apply.")
                return 0
            caminho = caminho_backup(args.backup_dir)
            if entrada(f"Digite {CONFIRMACAO} para gravar: ").strip() != CONFIRMACAO:
                print("Cancelado. Nada foi gravado.")
                return 1
            salvar_backup(db, plano, caminho)
            print(f"Backup salvo em {caminho}")
            aplicar(client, db, plano)
            print(f"OK: {len(plano['custos_produto'])} custo(s) de produto, {len(plano['custos_insumo'])} custo(s) "
                  f"de insumo, {len(plano['insumos_novos'])} insumo(s) novo(s), {len(plano['receitas'])} receita(s).")
            return 0
        finally:
            client.close()
    except ValueError as exc:  # pasta de backup dentro do repositório
        print(f"Erro: {exc}", file=sys.stderr)
        return 2
    except Recusa as exc:
        print(f"RECUSADO ({len(exc.motivos)} problema(s)); nada foi gravado:", file=sys.stderr)
        for m in exc.motivos:
            print(f"  - {m}", file=sys.stderr)
        return 1
    except PyMongoError as exc:
        if _transacao_nao_suportada(exc):
            print("ERRO: o banco não aceita transações. Nada foi gravado.", file=sys.stderr)
        else:
            print(f"ERRO no banco ({type(exc).__name__}). Nada foi gravado.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
