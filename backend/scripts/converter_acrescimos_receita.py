#!/usr/bin/env python3
"""Converte produtos do "caso A" do CMV em receitas. SIMULAÇÃO POR PADRÃO.

Caso A: produto SEM receita ligado direto (stock.product_id) a um insumo contado
em kg, g, L ou ml. Hoje o preço do kg vira o "custo" de cada venda e, desde a
correção do CMV, ele não baixa estoque (fica em "Falhas de baixa" com
"informe a porção na receita"). A receita resolve: 1 linha com o próprio insumo
e a porção vendida (ex.: 80 g de mussarela).

Simulação (padrão, só leitura): lista produto, insumo, unidade, porção sugerida
e de onde veio a sugestão:
  - do nome do produto ("Bacon 50g", "Contra filé 100 g", "Cheddar 30ml");
  - do custo manual ÷ custo do insumo (ex.: R$ 2,40 ÷ R$ 0,03/g = 80 g),
    só quando dá entre 1 e 500 g/ml.
Nada é sugerido quando não há pista: informe com --porcao.

Gravar (--apply) exige confirmação digitando CONFIRMO e salva antes um backup
fora do repositório (~/backup_receitas_AAAAMMDD_HHMM.json, permissão 600).
Só converte os produtos com porção definida: por --porcao PRODUTO_ID=80g ou,
com --usar-sugestoes, a porção sugerida. Tudo numa transação; nunca apaga nada.
Também marca como resolvidas as falhas "porção não informada" desses produtos.

Lê MONGO_URL e DB_NAME das variáveis de ambiente. Não imprime dados de clientes.

Uso:
    python3 backend/scripts/converter_acrescimos_receita.py
    python3 backend/scripts/converter_acrescimos_receita.py --apply --porcao ID1=80g --porcao ID2=100g
    python3 backend/scripts/converter_acrescimos_receita.py --apply --usar-sugestoes
"""
import argparse
import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from pymongo import MongoClient
from pymongo.errors import PyMongoError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cmv  # noqa: E402

CONFIRMACAO = "CONFIRMO"
REPO_ROOT = Path(__file__).resolve().parents[2]
NOT_DELETED = {"deleted": {"$ne": True}}
MAX_PORCAO = 500  # g ou ml: acima disso a sugestão pelo custo é descartada

# "50g", "100 g", "1,5 kg", "30ml", "0,3 L", "80 gramas"
RE_PORCAO = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(kg|quilos?|g|gr|gramas?|ml|l|litros?)(?![a-zà-ú])", re.IGNORECASE)
UNIDADE_NOME = {"kg": ("g", 1000), "quilo": ("g", 1000), "quilos": ("g", 1000),
                "g": ("g", 1), "gr": ("g", 1), "grama": ("g", 1), "gramas": ("g", 1),
                "ml": ("ml", 1), "l": ("ml", 1000), "litro": ("ml", 1000), "litros": ("ml", 1000)}


class Recusa(Exception):
    pass


def unidade_porcao(stock_unit):
    """Unidade da porção na receita: g para insumo por peso, ml para volume."""
    return "g" if stock_unit in ("kg", "gram") else "ml"


def fmt_qtd(q):
    return f"{q:g}".replace(".", ",")


def brl(v):
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def sugestao_pelo_nome(nome, stock_unit):
    """(quantidade, unidade) achada no nome, se for da mesma grandeza do insumo."""
    alvo = unidade_porcao(stock_unit)
    for m in RE_PORCAO.finditer(nome or ""):
        unidade, fator = UNIDADE_NOME[m.group(2).lower()]
        if unidade != alvo:
            continue
        q = float(m.group(1).replace(",", ".")) * fator
        if q > 0:
            return round(q, 3), unidade
    return None


def sugestao_pelo_custo(custo_manual, stock):
    """Porção = custo manual ÷ custo do insumo, arredondada a 5 g/ml."""
    custo_manual = float(custo_manual or 0)
    unit_cost = float(stock.get("unit_cost", 0) or 0)
    if custo_manual <= 0 or unit_cost <= 0:
        return None
    em_estoque = custo_manual / unit_cost                        # na unidade do insumo
    base = em_estoque * cmv.STOCK_UNITS[stock["unit"]][1]         # em g ou ml
    q = round(base / 5) * 5
    if not 1 <= q <= MAX_PORCAO:
        return None
    return float(q), unidade_porcao(stock["unit"])


def parse_porcao(texto):
    """PRODUTO_ID=80g -> (id, 80.0, "g")."""
    m = re.fullmatch(r"\s*([^=\s]+)\s*=\s*(\d+(?:[.,]\d+)?)\s*(g|kg|ml|L|l)\s*", texto or "")
    if not m:
        raise argparse.ArgumentTypeError(f"use PRODUTO_ID=QUANTIDADE+UNIDADE (ex.: abc=80g), recebido: {texto!r}")
    unidade = cmv.normalize_unit(m.group(3))
    return m.group(1), float(m.group(2).replace(",", ".")), unidade


def parse_args(argv):
    ap = argparse.ArgumentParser(description="Converte acréscimos ligados a insumo em kg/L em receitas.")
    ap.add_argument("--apply", action="store_true", help="grava (sem isto: só simulação)")
    ap.add_argument("--porcao", action="append", type=parse_porcao, default=[],
                    help="PRODUTO_ID=80g (pode repetir)")
    ap.add_argument("--usar-sugestoes", action="store_true",
                    help="com --apply, usa a porção sugerida de quem não tiver --porcao")
    ap.add_argument("--backup-dir", default="~")
    return ap.parse_args(argv)


def candidatos(db):
    """Produtos do caso A, com insumo e sugestão de porção."""
    receitas = {r.get("product_id"): r for r in db.recipes.find({}, {"_id": 0})}
    estoque = {}
    for s in db.stock.find({"product_id": {"$ne": None}, **NOT_DELETED}, {"_id": 0}):
        if s.get("product_id") and cmv.is_bulk_unit(s.get("unit")):
            estoque.setdefault(s["product_id"], s)
    if not estoque:
        return []
    produtos = list(db.products.find({"id": {"$in": list(estoque)}, **NOT_DELETED}, {"_id": 0}))
    out = []
    for p in sorted(produtos, key=lambda p: (p.get("name") or "").lower()):
        receita = receitas.get(p["id"])
        if receita and receita.get("ingredients"):
            continue  # já tem receita: não é caso A
        s = estoque[p["id"]]
        sug, origem = sugestao_pelo_nome(p.get("name"), s["unit"]), "nome do produto"
        if not sug:
            sug, origem = sugestao_pelo_custo(p.get("cost"), s), f"custo manual {brl(float(p.get('cost') or 0))}"
        out.append({
            "product": p, "stock": s, "recipe": receita,
            "sugestao": sug, "origem": origem if sug else None,
        })
    return out


def planejar(db, porcoes, usar_sugestoes):
    cands = candidatos(db)
    por_id = {c["product"]["id"]: c for c in cands}
    for pid, _, _ in porcoes:
        if pid not in por_id:
            raise Recusa(f"{pid}: não é um produto do caso A (sem receita, ligado a insumo em kg/g/L/ml).")
    escolhidas = {pid: (q, u) for pid, q, u in porcoes}
    for c in cands:
        pid = c["product"]["id"]
        if pid in escolhidas:
            q, u = escolhidas[pid]
            try:
                cmv.to_stock_qty(q, u, c["stock"]["unit"])
            except cmv.UnitError as exc:
                raise Recusa(f"{c['product'].get('name')}: {exc}")
            c["porcao"], c["porcao_origem"] = (q, u), "--porcao"
        elif usar_sugestoes and c["sugestao"]:
            c["porcao"], c["porcao_origem"] = c["sugestao"], "sugestão"
        else:
            c["porcao"], c["porcao_origem"] = None, None
    return cands


def custo_porcao(c, porcao):
    q, u = porcao
    return cmv.to_stock_qty(q, u, c["stock"]["unit"]) * float(c["stock"].get("unit_cost", 0) or 0)


def imprimir(plano, apply):
    print("=" * 78)
    print(("GRAVAÇÃO" if apply else "SIMULAÇÃO") + " — acréscimos ligados a insumo em kg/L (caso A) → receita")
    print("=" * 78)
    if not plano:
        print("Nenhum produto no caso A. Nada a converter.")
        return
    for c in plano:
        p, s = c["product"], c["stock"]
        unidade = cmv.STOCK_UNIT_LABEL.get(s["unit"], s["unit"])
        print(f"\n• {p.get('name')}  (id {p['id']})  preço {brl(float(p.get('price') or 0))}")
        print(f"  insumo: {s.get('name') or '(sem nome)'} — estoque em {unidade}, "
              f"custo {cmv.round_unit_cost(s.get('unit_cost')):.4f}".replace(".", ",") + f" por {unidade}")
        if c["sugestao"]:
            q, u = c["sugestao"]
            print(f"  porção sugerida: {fmt_qtd(q)} {u} (pelo {c['origem']}) → custo {brl(custo_porcao(c, c['sugestao']))}")
        else:
            print("  porção sugerida: — (sem pista; informe com --porcao)")
        if c.get("porcao"):
            q, u = c["porcao"]
            print(f"  >> {'VAI GRAVAR' if apply else 'gravaria'}: receita {fmt_qtd(q)} {u} "
                  f"({c['porcao_origem']}) → custo {brl(custo_porcao(c, c['porcao']))}")
        else:
            print("  >> fica de fora (sem porção definida)")
    total = sum(1 for c in plano if c.get("porcao"))
    print(f"\n{len(plano)} produto(s) no caso A; {total} com porção definida.")


def caminho_backup(backup_dir, agora=None):
    pasta = Path(backup_dir).expanduser().resolve()
    try:
        pasta.relative_to(REPO_ROOT)
        raise Recusa(f"A pasta de backup não pode ficar dentro do repositório ({REPO_ROOT}).")
    except ValueError:
        pass
    agora = agora or datetime.now()
    return pasta / f"backup_receitas_{agora.strftime('%Y%m%d_%H%M')}.json"


def salvar_backup(db, itens, caminho):
    if caminho.exists():
        raise Recusa(f"Backup {caminho} já existe; aguarde um minuto ou use outra --backup-dir.")
    ids = [c["product"]["id"] for c in itens]
    dados = {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "motivo": "converter acréscimos do caso A em receitas",
        "products": list(db.products.find({"id": {"$in": ids}}, {"_id": 0})),
        "recipes": list(db.recipes.find({"product_id": {"$in": ids}}, {"_id": 0})),
        "stock": list(db.stock.find({"id": {"$in": [c["stock"]["id"] for c in itens]}}, {"_id": 0})),
        "stock_deduction_failures": list(db.stock_deduction_failures.find(
            {"product_id": {"$in": ids}, "kind": "porcao_nao_informada", "resolved": False}, {"_id": 0})),
    }
    caminho.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2, default=str)
        f.flush()
        os.fsync(f.fileno())
    json.loads(caminho.read_text(encoding="utf-8"))
    return caminho


def aplicar(client, db, itens):
    """Cria as receitas numa transação, reconferindo cada produto lá dentro."""
    agora = datetime.now(timezone.utc).isoformat()
    criadas = []
    with client.start_session() as session:
        with session.start_transaction():
            for c in itens:
                pid, sid = c["product"]["id"], c["stock"]["id"]
                atual = db.recipes.find_one({"product_id": pid}, {"_id": 0}, session=session)
                if atual and atual.get("ingredients"):
                    raise Recusa(f"{c['product'].get('name')}: ganhou receita desde a simulação. Rode de novo.")
                stock = db.stock.find_one({"id": sid, **NOT_DELETED}, {"_id": 0}, session=session)
                if not stock or stock.get("product_id") != pid or stock.get("unit") != c["stock"]["unit"]:
                    raise Recusa(f"{c['product'].get('name')}: o insumo mudou desde a simulação. Rode de novo.")
                q, u = c["porcao"]
                ingredientes = [{"stock_item_id": sid, "quantity": q, "unit": u}]
                if atual:  # receita vazia já existente: preenche, não cria outra
                    db.recipes.update_one({"id": atual["id"]},
                                          {"$set": {"ingredients": ingredientes, "updated_at": agora,
                                                    "converted_by_script": True}}, session=session)
                    criadas.append(atual["id"])
                else:
                    rid = str(uuid.uuid4())
                    db.recipes.insert_one({"id": rid, "product_id": pid, "ingredients": ingredientes,
                                           "created_at": agora, "updated_at": agora,
                                           "converted_by_script": True}, session=session)
                    criadas.append(rid)
                db.stock_deduction_failures.update_many(
                    {"product_id": pid, "kind": "porcao_nao_informada", "resolved": False},
                    {"$set": {"resolved": True, "resolved_at": agora,
                              "resolved_note": "receita criada pelo script de conversão"}},
                    session=session)
    return criadas


def _transacao_nao_suportada(exc):
    code = getattr(exc, "code", None)
    text = str(exc).lower()
    return code in (20, 263) or "replica set" in text or "transaction numbers" in text


def main(argv=None, client_factory=MongoClient, entrada=input):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    if (args.porcao or args.usar_sugestoes) and not args.apply:
        print("Aviso: --porcao e --usar-sugestoes só gravam com --apply. Simulando.\n")

    mongo_url = os.environ.get("MONGO_URL")
    db_name = os.environ.get("DB_NAME")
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
            db = client[db_name]
            plano = planejar(db, args.porcao, args.usar_sugestoes)
            imprimir(plano, args.apply)
            if not args.apply:
                print("\nDRY-RUN: nada foi gravado. Para gravar: --apply com --porcao ID=80g "
                      "(ou --usar-sugestoes).")
                return 0
            itens = [c for c in plano if c.get("porcao")]
            if not itens:
                print("Nenhum produto com porção definida. Nada foi gravado.")
                return 1
            caminho = caminho_backup(args.backup_dir)
            if entrada(f"Digite {CONFIRMACAO} para criar {len(itens)} receita(s): ").strip() != CONFIRMACAO:
                print("Cancelado. Nada foi gravado.")
                return 1
            salvar_backup(db, itens, caminho)
            print(f"Backup salvo em {caminho}")
            criadas = aplicar(client, db, itens)
            print(f"OK: {len(criadas)} receita(s) criada(s). Confira no relatório de CMV.")
            return 0
        finally:
            client.close()
    except Recusa as exc:
        print(f"RECUSADO: {exc}\nNada foi gravado.", file=sys.stderr)
        return 1
    except PyMongoError as exc:
        if _transacao_nao_suportada(exc):
            print("ERRO: o banco não aceita transações. Nada foi gravado.", file=sys.stderr)
        else:
            print(f"ERRO no banco ({type(exc).__name__}). Nada foi gravado.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
