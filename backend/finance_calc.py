"""Financeiro: contas puras (sem banco), em centavos e no fuso de São Paulo.

Tudo aqui recebe dicionários já lidos do banco e devolve números; as rotas ficam
em finance_module.py. Assim os testes conferem as regras sem MongoDB.

Definições usadas nos relatórios (por pedido vendido):
- venda_bruta       = total pago pelo cliente (order.total; já sem descontos).
- taxa_servico      = 10% do salão (service_fee); fora do salão é sempre 0.
- taxa_entrega      = delivery_fee do pedido (receita de entrega, separada).
- taxa_cliente_plataforma = platform_service_fee cobrada pela plataforma do cliente (NostFood).
- venda_produtos    = venda_bruta - taxa_servico - taxa_entrega - taxa_cliente_plataforma.
- taxa_plataforma   = real (bruto - valor recebido na baixa do recebível) ou
                      estimada (percentual configurado x venda_bruta) para iFood/99.
- receita_liquida   = venda_produtos - taxa_plataforma (sem 10% e sem entrega).
Cortesia (comanda inteira ou item), desconto manual e promoção aparecem à parte e
nunca somam no faturamento. Cancelado, teste e "Não recebido" ficam fora.
"""
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

import order_billing as billing

TZ = ZoneInfo("America/Sao_Paulo")

CHANNELS = ("salao", "balcao", "site_whatsapp", "ifood", "99food", "outros")
PLATFORMS = ("ifood", "99food")
DELIVERY_CHANNELS = ("99food", "ifood", "site_whatsapp")
RECEIVABLE_ORIGINS = ("ifood", "99food", "mercado_pago", "outros")
EXPENSE_CATEGORIES = (
    "insumos", "energia", "agua", "gas", "aluguel", "internet", "folha",
    "extras_freelancer", "taxas_plataforma", "impostos", "manutencao", "outros",
)


def cents(value) -> int:
    return billing.cents(value)


def money(value_cents) -> float:
    return billing.money(int(value_cents or 0))


def pct_of(base_cents: int, pct) -> int:
    return int((Decimal(int(base_cents)) * Decimal(str(pct or 0)) / Decimal(100))
               .quantize(Decimal("1"), rounding=ROUND_HALF_UP))


# ------------------------------------------------------------------ datas
def parse_day(value: str) -> date:
    return date.fromisoformat(str(value)[:10])


def local_day(iso_value) -> date | None:
    """Data local (São Paulo) de um ISO em UTC. None quando ilegível."""
    if not iso_value:
        return None
    try:
        if isinstance(iso_value, datetime):
            dt = iso_value
        else:
            dt = datetime.fromisoformat(str(iso_value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(TZ).date()
    except (ValueError, TypeError):
        return None


def utc_bounds(start: date, end_inclusive: date) -> tuple[str, str]:
    """[início 00:00 local, fim+1 00:00 local) em ISO UTC, para filtrar closed_at."""
    a = datetime.combine(start, datetime.min.time(), TZ).astimezone(timezone.utc)
    b = datetime.combine(end_inclusive + timedelta(days=1), datetime.min.time(), TZ).astimezone(timezone.utc)
    return a.isoformat(), b.isoformat()


def today_local() -> date:
    return datetime.now(TZ).date()


# ------------------------------------------------------------------ pedidos
def channel(order: dict) -> str:
    """salao | balcao | site_whatsapp | ifood | 99food | outros."""
    if billing.is_salon(order):
        return "salao"
    if order.get("external_source") == "nostfood":
        p = order.get("external_origin_platform")
        return p if p in PLATFORMS else "site_whatsapp"  # direto na NostFood = site/WhatsApp
    platform = (order.get("platform") or "").lower()
    if platform in PLATFORMS:
        return platform
    if order.get("origin") == "web":
        return "site_whatsapp"
    if platform == "other":
        return "balcao"
    return "outros"


def is_excluded(order: dict) -> bool:
    """Fora de tudo: aberto, cancelado, teste e "Não recebido"."""
    return (not order.get("is_closed") or order.get("status") == "cancelled"
            or bool(order.get("is_test")) or order.get("payment_status") == "not_received")


def receivable_origin(order: dict) -> str:
    ch = channel(order)
    if ch in PLATFORMS:
        return ch
    if "mercadopago" in str(order.get("payment_method") or "").lower().replace("_", "").replace(" ", ""):
        return "mercado_pago"
    return "outros"


def platform_fee(order: dict, fee_pcts: dict, receivable: dict | None) -> tuple[int, str | None]:
    """(taxa em centavos, "real" | "estimado" | None). Só iFood e 99 têm taxa."""
    ch = channel(order)
    gross = cents(order.get("total"))
    if receivable and receivable.get("valor_recebido_cents") is not None:
        base = receivable.get("valor_cents", gross)
        return max(0, base - receivable["valor_recebido_cents"]), "real"
    if ch not in PLATFORMS:
        return 0, None
    if receivable and receivable.get("taxa_pct_editada") and receivable.get("taxa_pct") is not None:
        return pct_of(gross, receivable["taxa_pct"]), "estimado"  # taxa ajustada à mão no recebível
    return pct_of(gross, (fee_pcts or {}).get(ch, 0)), "estimado"


def order_figures(order: dict, fee_pcts: dict | None = None, receivable: dict | None = None) -> dict:
    """Números de um pedido vendido (não cortesia, não excluído)."""
    ch = channel(order)
    gross = cents(order.get("total"))
    service = min(cents(order.get("service_fee")), gross) if ch == "salao" else 0
    delivery = min(cents(order.get("delivery_fee")), gross - service)
    client_platform = min(cents(order.get("platform_service_fee")), gross - service - delivery)
    products = gross - service - delivery - client_platform
    fee, fee_kind = platform_fee(order, fee_pcts or {}, receivable)
    discount = courtesy = promo = 0
    for item in billing.active_items(order):
        discount += billing.line_discount_cents(item)
        courtesy += billing.line_courtesy_cents(item)
        promo += billing.line_promo_cents(item)
    discount += cents(order.get("discount"))  # desconto na comanda (campo do pedido)
    return {
        "channel": ch, "venda_bruta": gross, "taxa_servico": service, "taxa_entrega": delivery,
        "taxa_cliente_plataforma": client_platform, "venda_produtos": products,
        "taxa_plataforma": fee, "taxa_plataforma_tipo": fee_kind,
        "receita_liquida": products - fee,
        "desconto": discount, "cortesia_itens": courtesy, "promocao": promo,
        "entrega": order.get("delivery_type") == "delivery",
    }


def _bucket():
    return {"pedidos": 0, "venda_bruta": 0, "taxa_servico": 0, "taxa_entrega": 0,
            "taxa_cliente_plataforma": 0, "venda_produtos": 0, "taxa_plataforma": 0,
            "taxa_plataforma_real": 0, "taxa_plataforma_estimada": 0, "receita_liquida": 0,
            "desconto": 0, "cortesia_itens": 0, "promocao": 0,
            # Contagem de pedidos por tipo de taxa: o status sai daqui, não da soma em reais
            # (com taxa estimada de 0% a soma estimada é zero, mas os pedidos seguem estimados).
            "pedidos_taxa_real": 0, "pedidos_taxa_estimada": 0}


_COUNT_KEYS = ("pedidos", "pedidos_taxa_real", "pedidos_taxa_estimada")
_MONEY_KEYS = [k for k in _bucket() if k not in _COUNT_KEYS]


def sales_summary(orders, fee_pcts: dict | None = None, receivables_by_order: dict | None = None) -> dict:
    """Resumo por canal + total, cortesia de comanda e taxa de entrega por canal."""
    receivables_by_order = receivables_by_order or {}
    by_channel = {c: _bucket() for c in CHANNELS}
    comp = {"pedidos": 0, "valor": 0}
    delivery = {c: {"entregas": 0, "taxa_entrega": 0} for c in DELIVERY_CHANNELS}
    for order in orders:
        if is_excluded(order):
            continue
        if order.get("is_comp"):  # cortesia/permuta da comanda inteira: separada
            comp["pedidos"] += 1
            comp["valor"] += cents(order.get("total"))
            continue
        f = order_figures(order, fee_pcts, receivables_by_order.get(order.get("id")))
        b = by_channel[f["channel"]]
        b["pedidos"] += 1
        for k in _MONEY_KEYS:
            if k in f:
                b[k] += f[k]
        if f["taxa_plataforma_tipo"] == "real":
            b["taxa_plataforma_real"] += f["taxa_plataforma"]
            b["pedidos_taxa_real"] += 1
        elif f["taxa_plataforma_tipo"] == "estimado":
            b["taxa_plataforma_estimada"] += f["taxa_plataforma"]
            b["pedidos_taxa_estimada"] += 1
        if f["entrega"] and f["channel"] in delivery:
            delivery[f["channel"]]["entregas"] += 1
            delivery[f["channel"]]["taxa_entrega"] += f["taxa_entrega"]

    total = _bucket()
    for b in by_channel.values():
        for k in total:
            total[k] += b[k]

    def out(b):
        row = {k: (b[k] if k in _COUNT_KEYS else money(b[k])) for k in b}
        real, est = b["pedidos_taxa_real"], b["pedidos_taxa_estimada"]
        row["taxa_plataforma_status"] = ("real" if real and not est else "estimado" if est and not real
                                         else "misto" if real and est else None)
        return row

    def delivery_row(d):
        return {"entregas": d["entregas"], "taxa_entrega": money(d["taxa_entrega"]),
                "taxa_media": money(round(d["taxa_entrega"] / d["entregas"])) if d["entregas"] else 0.0}

    delivery_total = {"entregas": sum(d["entregas"] for d in delivery.values()),
                      "taxa_entrega": sum(d["taxa_entrega"] for d in delivery.values())}
    return {
        "por_canal": {c: out(b) for c, b in by_channel.items()},
        "total": out(total),
        "cortesia_permuta_comandas": {"pedidos": comp["pedidos"], "valor": money(comp["valor"])},
        "entregas": {"por_canal": {c: delivery_row(d) for c, d in delivery.items()},
                     "total": delivery_row(delivery_total)},
    }


def daily_components(orders, fee_pcts: dict | None = None, receivables_by_order: dict | None = None) -> dict:
    """{dia_local: {"bruto", "liquida", "entrega", "servico"}} em centavos, por pedido vendido.

    liquida = receita líquida (sem 10%, sem entrega); entrega = taxa de entrega do cliente;
    servico = 10% do salão (entra no caixa e é repassado à equipe).
    """
    receivables_by_order = receivables_by_order or {}
    out = {}
    for order in orders:
        if is_excluded(order) or order.get("is_comp"):
            continue
        day = local_day(order.get("closed_at"))
        if day is None:
            continue
        f = order_figures(order, fee_pcts, receivables_by_order.get(order.get("id")))
        row = out.setdefault(day, {"bruto": 0, "liquida": 0, "entrega": 0, "servico": 0})
        row["bruto"] += f["venda_bruta"]
        row["liquida"] += f["receita_liquida"]
        row["entrega"] += f["taxa_entrega"]
        row["servico"] += f["taxa_servico"]
    return out


def component(daily: dict, key: str) -> dict:
    """{dia: valor} de um componente de daily_components."""
    return {d: v[key] for d, v in daily.items()}


def daily_totals(orders, fee_pcts: dict | None = None, receivables_by_order: dict | None = None):
    """({dia: venda_bruta}, {dia: receita líquida + taxa de entrega}) em centavos (relatório growth)."""
    daily = daily_components(orders, fee_pcts, receivables_by_order)
    return component(daily, "bruto"), {d: v["liquida"] + v["entrega"] for d, v in daily.items()}


def daily_net(orders, fee_pcts: dict | None = None, receivables_by_order: dict | None = None) -> dict:
    return daily_totals(orders, fee_pcts, receivables_by_order)[1]


def weekday_average(daily: dict, ref_day: date, weeks: int = 8) -> dict:
    """Média por dia da semana (0=segunda) das `weeks` semanas antes de ref_day (exclusive).

    Dia sem venda conta como zero; cada dia da semana divide por `weeks`.
    """
    sums = [0] * 7
    start = ref_day - timedelta(days=7 * weeks)
    d = start
    while d < ref_day:
        sums[d.weekday()] += daily.get(d, 0)
        d += timedelta(days=1)
    return {wd: round(sums[wd] / weeks) for wd in range(7)}


# ------------------------------------------------------------------ projeção
def service_fee_payouts(actual_service: dict, avg_service: dict, snapshot_day: date, until: date,
                        payout_weekday: int) -> list[dict]:
    """Repasses semanais do 10% entre snapshot_day+1 e `until`.

    O 10% da semana de segunda a domingo (mesma semana do relatório /reports/service-fees/weekly)
    é pago no `payout_weekday` (0=segunda) da semana seguinte. Dias até o snapshot usam o 10%
    real dos pedidos; dias depois usam a média prevista do dia da semana.
    """
    out = []
    d = snapshot_day + timedelta(days=1)
    while d <= until:
        if d.weekday() == payout_weekday:
            week_start = d - timedelta(days=d.weekday()) - timedelta(days=7)
            total = 0
            for i in range(7):
                day = week_start + timedelta(days=i)
                total += (actual_service.get(day, 0) if day <= snapshot_day
                          else int(avg_service.get(day.weekday(), 0)))
            if total > 0:
                out.append({"data": d.isoformat(), "valor_cents": total, "semana_inicio": week_start.isoformat()})
        d += timedelta(days=1)
    return out


def cash_projection(snapshot_cents: int, snapshot_day: date, until: date, weekday_avg: dict,
                    receivables: list, expenses: list, delivery_avg: dict | None = None,
                    service_avg: dict | None = None, service_payouts: list | None = None) -> dict:
    """Série dia a dia de snapshot_day+1 até `until`.

    - Ponto de partida: saldo do snapshot (fim do dia do snapshot).
    - Entradas: médias do dia da semana (receita líquida, taxa de entrega e 10%) +
      recebíveis em aberto na data prevista (atrasados caem no primeiro dia).
    - Saídas: despesas e folha em aberto no vencimento (atrasadas no primeiro dia) e
      o repasse semanal do 10% à equipe na data do repasse.
    receivables:     [{"data_prevista": "AAAA-MM-DD", "valor_cents": int}]
    expenses:        [{"data_vencimento": "AAAA-MM-DD", "valor_cents": int}]
    service_payouts: [{"data": "AAAA-MM-DD", "valor_cents": int}]
    """
    delivery_avg = delivery_avg or {}
    service_avg = service_avg or {}
    first = snapshot_day + timedelta(days=1)
    rec_by_day, exp_by_day, pay_by_day = {}, {}, {}
    for r in receivables:
        d = max(parse_day(r["data_prevista"]), first)
        if d <= until:
            rec_by_day[d] = rec_by_day.get(d, 0) + int(r["valor_cents"])
    for e in expenses:
        d = max(parse_day(e["data_vencimento"]), first)
        if d <= until:
            exp_by_day[d] = exp_by_day.get(d, 0) + int(e["valor_cents"])
    for p in service_payouts or []:
        d = parse_day(p["data"])
        if first <= d <= until:
            pay_by_day[d] = pay_by_day.get(d, 0) + int(p["valor_cents"])
    balance = int(snapshot_cents)
    series, first_negative, lowest = [], None, None
    d = first
    while d <= until:
        wd = d.weekday()
        sales = int(weekday_avg.get(wd, 0))
        delivery = int(delivery_avg.get(wd, 0))
        service = int(service_avg.get(wd, 0))
        rec = rec_by_day.get(d, 0)
        out = exp_by_day.get(d, 0)
        payout = pay_by_day.get(d, 0)
        balance += sales + delivery + service + rec - out - payout
        series.append({"data": d.isoformat(), "vendas_previstas": money(sales), "entrega_prevista": money(delivery),
                       "taxa_servico_prevista": money(service), "recebiveis": money(rec),
                       "saidas": money(out), "repasse_10": money(payout), "saldo": money(balance)})
        if balance < 0 and first_negative is None:
            first_negative = d.isoformat()
        if lowest is None or balance < lowest[1]:
            lowest = (d.isoformat(), balance)
        d += timedelta(days=1)
    return {
        "saldo_inicial": money(snapshot_cents), "serie": series,
        "primeiro_dia_negativo": first_negative,
        "menor_saldo": {"data": lowest[0], "saldo": money(lowest[1])} if lowest else None,
        "saldo_final": money(balance),
    }


# ------------------------------------------------------------------ recorrências e folha
def _clamp_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(max(1, int(day)), monthrange(year, month)[1]))


def month_days(month: str):
    y, m = int(month[:4]), int(month[5:7])
    return [date(y, m, d) for d in range(1, monthrange(y, m)[1] + 1)]


def recurring_dates(rule: dict, month: str) -> list[date]:
    """mensal: dia do mês (31 vira o último dia); semanal: dia da semana (0=segunda)."""
    y, m = int(month[:4]), int(month[5:7])
    if rule.get("frequencia") == "mensal":
        return [_clamp_day(y, m, rule.get("dia", 1))]
    if rule.get("frequencia") == "semanal":
        wd = int(rule.get("dia", 0))
        return [d for d in month_days(month) if d.weekday() == wd]
    return []


def payroll_entries(profile: dict, month: str) -> list[dict]:
    """Lançamentos de folha do mês para um perfil. Cada um: data, valor_cents, tipo, chave.

    - mensal: um pagamento no dia informado; o vale sai no dia do vale e é
      abatido do pagamento.
    - quinzenal: `valor` por pagamento em cada dia informado; vale abatido do último.
    - diaria: `valor` por diária em cada dia da semana trabalhado (pago no dia).
    """
    y, m = int(month[:4]), int(month[5:7])
    tipo = profile.get("tipo")
    valor = int(profile.get("valor_cents") or 0)
    pid = profile["id"]
    if tipo == "diaria":
        wds = set(profile.get("dias_semana") or [])
        return [{"data": d, "valor_cents": valor, "tipo": "diaria",
                 "chave": f"folha:{pid}:{d.isoformat()}:diaria"}
                for d in month_days(month) if d.weekday() in wds and valor > 0]
    days = sorted({_clamp_day(y, m, d) for d in (profile.get("dias_pagamento") or [5])})
    if tipo == "mensal":
        days = days[:1]
    pays = [{"data": d, "valor_cents": valor, "tipo": "salario"} for d in days]
    vale = int(profile.get("vale_cents") or 0)
    out = []
    if vale > 0 and pays:
        vale = min(vale, pays[-1]["valor_cents"])
        pays[-1]["valor_cents"] -= vale
        out.append({"data": _clamp_day(y, m, profile.get("dia_vale") or 20), "valor_cents": vale, "tipo": "vale"})
    out.extend(pays)
    for e in out:
        e["chave"] = f"folha:{pid}:{e['data'].isoformat()}:{e['tipo']}"
    return [e for e in out if e["valor_cents"] > 0]


# ------------------------------------------------------------------ crescimento
def period_key(day: date, granularity: str) -> str:
    if granularity == "semanal":
        monday = day - timedelta(days=day.weekday())
        return monday.isoformat()
    return day.strftime("%Y-%m")


def periods_back(ref: date, granularity: str, n: int) -> list[tuple[str, date, date]]:
    """Últimos n períodos (o atual incluso), do mais antigo ao mais novo: (chave, início, fim)."""
    out = []
    if granularity == "semanal":
        monday = ref - timedelta(days=ref.weekday())
        for i in range(n - 1, -1, -1):
            a = monday - timedelta(days=7 * i)
            out.append((a.isoformat(), a, a + timedelta(days=6)))
    else:
        y, m = ref.year, ref.month
        for i in range(n - 1, -1, -1):
            yy, mm = y, m - i
            while mm <= 0:
                mm += 12
                yy -= 1
            a = date(yy, mm, 1)
            out.append((a.strftime("%Y-%m"), a, date(yy, mm, monthrange(yy, mm)[1])))
    return out


def growth(daily_gross: dict, daily_net_values: dict, periods: list) -> list[dict]:
    """Por período: venda bruta e entrada líquida (receita líquida + entrega), com variação."""
    rows, prev = [], None
    for key, a, b in periods:
        gross = sum(v for d, v in daily_gross.items() if a <= d <= b)
        net = sum(v for d, v in daily_net_values.items() if a <= d <= b)
        var = None
        if prev is not None and prev > 0:
            var = round((net - prev) / prev * 100, 1)
        rows.append({"periodo": key, "inicio": a.isoformat(), "fim": b.isoformat(),
                     "venda_bruta": money(gross), "entrada_liquida": money(net),
                     "variacao_pct_vs_anterior": var})
        prev = net
    return rows


# ------------------------------------------------------------------ resultado do mês
COBERTURA_MINIMA = 50  # % da venda com ficha técnica para o CMV servir de base
COMPRAS_MINIMAS = 15  # % da receita: abaixo disso faltam notas, e a conta pelas compras mostraria lucro falso


def month_result(receita: int, taxa_plataforma: int, compras: int, cmv: int, venda_com_ficha: int,
                 venda_total: int, contas: int) -> dict:
    """Está dando lucro? Valores em centavos.

    A comida entra UMA vez em cada conta, vista por dois lados:
    - pelo CMV: o que saiu nos pratos vendidos (ficha técnica x venda);
    - pelas compras: o que foi gasto nas notas do período.
    Venda sem ficha entra no CMV com o mesmo percentual da venda que tem ficha (estimado).
    Situação: lucro ou prejuizo quando as contas possíveis concordam; atencao quando uma
    dá lucro e a outra não; sem_dados quando nenhuma das duas pode ser feita.
    """
    cobertura = round(venda_com_ficha / venda_total * 100, 1) if venda_total else 0.0
    sobra = receita - taxa_plataforma - contas
    cmv_est = lucro_cmv = None
    if venda_com_ficha > 0 and cmv > 0 and cobertura >= COBERTURA_MINIMA:
        cmv_est = round(cmv * venda_total / venda_com_ficha)
        lucro_cmv = sobra - cmv_est
    lucro_compras = sobra - compras if receita > 0 and compras * 100 >= receita * COMPRAS_MINIMAS else None
    possiveis = [v for v in (lucro_cmv, lucro_compras) if v is not None]
    if receita <= 0 or not possiveis:
        situacao = "sem_dados"
    elif all(v > 0 for v in possiveis):
        situacao = "lucro"
    elif all(v <= 0 for v in possiveis):
        situacao = "prejuizo"
    else:
        situacao = "atencao"

    def pct(v):
        return round(v / receita * 100, 1) if v is not None and receita > 0 else None

    return {"situacao": situacao, "cobertura_fichas_pct": cobertura,
            "cmv_estimado_cents": cmv_est, "lucro_cmv_cents": lucro_cmv, "lucro_compras_cents": lucro_compras,
            "cmv_pct": pct(cmv_est), "compras_pct": pct(compras) if compras > 0 else None,
            "margem_cmv_pct": pct(lucro_cmv), "margem_compras_pct": pct(lucro_compras)}
