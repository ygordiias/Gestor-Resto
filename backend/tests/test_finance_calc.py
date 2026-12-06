"""Financeiro: contas puras de finance_calc (vendas, entrega, projeção, folha).

Teste OFFLINE, sem banco. Rodar: cd backend && python -m pytest tests/test_finance_calc.py
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import finance_calc as fc  # noqa: E402

CLOSED = "2026-11-10T15:00:00+00:00"  # 12:00 em São Paulo, dia 10


def order(**kw):
    base = {"id": kw.pop("id", "o"), "is_closed": True, "closed_at": CLOSED, "status": "delivered", "items": []}
    base.update(kw)
    return base


def salao(total=110, fee=10, **kw):
    return order(total=total, service_fee=fee, service_fee_percentage=10, **kw)


def ifood_manual(total=100, **kw):
    return order(source="online", origin="ifood", platform="ifood", total=total, service_fee=0,
                 settlement_status="pending_platform", **kw)


def nostfood(total, delivery, platform=None, **kw):
    return order(source="online", origin="nostfood", platform="nostfood", external_source="nostfood",
                 external_origin_platform=platform, total=total, delivery_fee=delivery,
                 delivery_type="delivery", service_fee=0, **kw)


# ------------------------------------------------------------------ canais
def test_channels():
    assert fc.channel(salao()) == "salao"
    assert fc.channel(order(source="online", platform="other", origin="other")) == "balcao"
    assert fc.channel(order(source="online", origin="web")) == "site_whatsapp"
    assert fc.channel(ifood_manual()) == "ifood"
    assert fc.channel(order(source="online", platform="99food")) == "99food"
    assert fc.channel(nostfood(10, 0, "99food")) == "99food"
    assert fc.channel(nostfood(10, 0, "ifood")) == "ifood"
    assert fc.channel(nostfood(10, 0, None)) == "site_whatsapp"


# ------------------------------------------------------------------ resumo de vendas
def test_service_fee_only_on_salao():
    s = fc.sales_summary([
        salao(id="a"),
        # Balcão com service_fee gravado por engano: não conta como 10%.
        order(id="b", source="online", platform="other", total=55, service_fee=5),
    ])
    assert s["por_canal"]["salao"]["taxa_servico"] == 10.0
    assert s["por_canal"]["salao"]["venda_produtos"] == 100.0
    assert s["por_canal"]["balcao"]["taxa_servico"] == 0.0
    assert s["por_canal"]["balcao"]["venda_produtos"] == 55.0
    assert s["total"]["taxa_servico"] == 10.0
    assert s["total"]["venda_bruta"] == 165.0
    assert s["total"]["receita_liquida"] == 155.0  # sem os 10%


def test_courtesy_and_discount_do_not_inflate_sales():
    items = [
        {"product_id": "p1", "quantity": 1, "unit_price": 0, "is_courtesy": True, "courtesy_original_price": 20},
        {"product_id": "p2", "quantity": 2, "unit_price": 24, "discount_original_price": 30},
        {"product_id": "p3", "quantity": 1, "unit_price": 9, "status": "cancelled"},
    ]
    s = fc.sales_summary([
        salao(id="a", total=52.8, fee=4.8, items=items),
        salao(id="comp", total=80, fee=0, is_comp=True),  # cortesia/permuta da comanda inteira
    ])
    t = s["total"]
    assert t["pedidos"] == 1
    assert t["venda_bruta"] == 52.8
    assert t["venda_produtos"] == 48.0
    assert t["cortesia_itens"] == 20.0
    assert t["desconto"] == 12.0
    assert s["cortesia_permuta_comandas"] == {"pedidos": 1, "valor": 80.0}


def test_order_level_discount_is_reported_separately():
    s = fc.sales_summary([salao(id="a", total=100, fee=10, discount=10)])
    assert s["total"]["desconto"] == 10.0
    assert s["total"]["venda_bruta"] == 100.0


def test_cancelled_test_and_not_received_are_excluded():
    s = fc.sales_summary([
        salao(id="a", status="cancelled"),
        salao(id="b", is_test=True),
        salao(id="c", payment_status="not_received"),
        salao(id="d", is_closed=False),
    ])
    assert s["total"]["pedidos"] == 0
    assert s["total"]["venda_bruta"] == 0.0


def test_pending_platform_fee_estimated_then_real():
    pcts = {"ifood": 12, "99food": 10}
    o = ifood_manual(id="if1", total=100)
    est = fc.sales_summary([o], pcts)["por_canal"]["ifood"]
    assert est["taxa_plataforma"] == 12.0
    assert est["receita_liquida"] == 88.0
    assert est["taxa_plataforma_status"] == "estimado"
    rec = {"order_id": "if1", "valor_cents": 10000, "valor_recebido_cents": 8500}
    real = fc.sales_summary([o], pcts, {"if1": rec})["por_canal"]["ifood"]
    assert real["taxa_plataforma"] == 15.0
    assert real["receita_liquida"] == 85.0
    assert real["taxa_plataforma_status"] == "real"


def test_mixed_fee_status():
    pcts = {"ifood": 10}
    rec = {"order_id": "a", "valor_cents": 10000, "valor_recebido_cents": 9000}
    s = fc.sales_summary([ifood_manual(id="a"), ifood_manual(id="b")], pcts, {"a": rec})
    row = s["por_canal"]["ifood"]
    assert row["taxa_plataforma_status"] == "misto"
    assert row["taxa_plataforma_real"] == 10.0
    assert row["taxa_plataforma_estimada"] == 10.0


def test_delivery_fee_separate_by_channel():
    pcts = {"99food": 10}
    s = fc.sales_summary([
        nostfood(57, 7, "99food", id="n1"),
        nostfood(48, 8, "99food", id="n2"),
        nostfood(30, 5, "ifood", id="n3"),
        nostfood(25, 5, None, id="n4"),                      # direto na NostFood
        order(id="w1", source="online", origin="web", total=36, delivery_fee=6, delivery_type="delivery"),
        order(id="w2", source="online", origin="web", total=20, delivery_fee=0, delivery_type="pickup"),
        nostfood(40, 9, "99food", id="n5", is_comp=True),    # cortesia: fora
        nostfood(40, 9, "99food", id="n6", status="cancelled"),
    ], pcts)
    d = s["entregas"]["por_canal"]
    assert d["99food"] == {"entregas": 2, "taxa_entrega": 15.0, "taxa_media": 7.5}
    assert d["ifood"] == {"entregas": 1, "taxa_entrega": 5.0, "taxa_media": 5.0}
    assert d["site_whatsapp"] == {"entregas": 2, "taxa_entrega": 11.0, "taxa_media": 5.5}
    assert s["entregas"]["total"]["entregas"] == 5
    assert s["entregas"]["total"]["taxa_entrega"] == 31.0
    # A entrega não entra na venda de produtos nem na receita líquida.
    c99 = s["por_canal"]["99food"]
    assert c99["venda_produtos"] == 90.0
    assert c99["taxa_entrega"] == 15.0
    assert c99["receita_liquida"] == round(90.0 - c99["taxa_plataforma"], 2)


def test_platform_client_fee_is_not_product_sale():
    s = fc.sales_summary([nostfood(62, 7, "ifood", id="n", platform_service_fee=5)])
    row = s["por_canal"]["ifood"]
    assert row["taxa_cliente_plataforma"] == 5.0
    assert row["venda_produtos"] == 50.0


# ------------------------------------------------------------------ projeção
def test_daily_net_uses_local_day_and_excludes_comp():
    late = "2026-11-11T02:30:00+00:00"  # 23:30 do dia 10 em São Paulo
    daily = fc.daily_net([
        salao(id="a", closed_at=late),
        salao(id="b", is_comp=True),
        nostfood(57, 7, "99food", id="c"),
    ], {"99food": 10})
    # salão: 110 - 10% = 100; 99: 50 produtos - 5,70 taxa + 7 entrega = 51,30
    assert daily == {date(2026, 11, 10): 10000 + 5130}


def test_weekday_average_counts_days_without_sales_as_zero():
    ref = date(2026, 12, 7)  # segunda
    daily = {date(2026, 11, 30): 8000, date(2026, 11, 23): 8000, date(2026, 12, 6): 16000}
    avg = fc.weekday_average(daily, ref, 8)
    assert avg[0] == 2000   # 16000 / 8 semanas
    assert avg[6] == 2000   # domingo
    assert avg[2] == 0
    # Dia de referência e depois ficam fora.
    assert fc.weekday_average({ref: 99999}, ref, 8)[0] == 0


def test_cash_projection_series_and_first_negative_day():
    snap_day = date(2026, 12, 6)
    avg = {wd: 10000 for wd in range(7)}
    receivables = [
        {"data_prevista": "2026-12-01", "valor_cents": 5000},   # atrasado: cai no dia 7
        {"data_prevista": "2026-12-09", "valor_cents": 50000},
        {"data_prevista": "2027-01-30", "valor_cents": 99999},  # depois do horizonte
    ]
    expenses = [
        {"data_vencimento": "2026-12-05", "valor_cents": 20000},  # atrasada: cai no dia 7
        {"data_vencimento": "2026-12-08", "valor_cents": 120000},
    ]
    r = fc.cash_projection(30000, snap_day, date(2026, 12, 10), avg, receivables, expenses)
    saldos = [(d["data"], d["saldo"]) for d in r["serie"]]
    assert saldos == [("2026-12-07", 250.0), ("2026-12-08", -850.0), ("2026-12-09", -250.0),
                      ("2026-12-10", -150.0)]
    assert r["primeiro_dia_negativo"] == "2026-12-08"
    assert r["menor_saldo"] == {"data": "2026-12-08", "saldo": -850.0}
    assert r["saldo_final"] == -150.0


def test_cash_projection_never_negative():
    r = fc.cash_projection(1000, date(2026, 12, 6), date(2026, 12, 8), {i: 0 for i in range(7)}, [], [])
    assert r["primeiro_dia_negativo"] is None
    assert len(r["serie"]) == 2


# ------------------------------------------------------------------ recorrência e folha
def test_recurring_dates():
    assert fc.recurring_dates({"frequencia": "mensal", "dia": 31}, "2027-02") == [date(2027, 2, 28)]
    weekly = fc.recurring_dates({"frequencia": "semanal", "dia": 0}, "2026-12")
    assert [d.day for d in weekly] == [7, 14, 21, 28]


def test_payroll_monthly_with_vale():
    p = {"id": "p1", "tipo": "mensal", "valor_cents": 200000, "dias_pagamento": [5], "vale_cents": 80000, "dia_vale": 20}
    entries = fc.payroll_entries(p, "2026-12")
    assert [(e["tipo"], e["data"].day, e["valor_cents"]) for e in entries] == [
        ("vale", 20, 80000), ("salario", 5, 120000)]
    assert len({e["chave"] for e in entries}) == 2


def test_payroll_biweekly_and_daily():
    q = {"id": "q", "tipo": "quinzenal", "valor_cents": 90000, "dias_pagamento": [20, 5]}
    assert [(e["data"].day, e["valor_cents"]) for e in fc.payroll_entries(q, "2026-12")] == [(5, 90000), (20, 90000)]
    d = {"id": "d", "tipo": "diaria", "valor_cents": 12000, "dias_semana": [4, 5]}  # sexta e sábado
    entries = fc.payroll_entries(d, "2026-12")
    assert [e["data"].day for e in entries] == [4, 5, 11, 12, 18, 19, 25, 26]


def test_growth_variation():
    periods = fc.periods_back(date(2026, 12, 15), "mensal", 3)
    assert [p[0] for p in periods] == ["2026-10", "2026-11", "2026-12"]
    net = {date(2026, 10, 3): 10000, date(2026, 11, 3): 15000, date(2026, 12, 3): 12000}
    rows = fc.growth(net, net, periods)
    assert [r["variacao_pct_vs_anterior"] for r in rows] == [None, 50.0, -20.0]
    weeks = fc.periods_back(date(2026, 12, 9), "semanal", 2)
    assert [w[0] for w in weeks] == ["2026-11-30", "2026-12-07"]


# ------------------------------------------------------------------ 10% e entrega na projeção
def test_daily_components_split_service_and_delivery():
    daily = fc.daily_components([
        salao(id="a"),                       # 110: líquida 100, 10% 10
        nostfood(57, 7, "99food", id="b"),   # líquida 50 - 10% de 57, entrega 7
        salao(id="c", is_comp=True),
    ], {"99food": 10})
    day = daily[date(2026, 11, 10)]
    assert day == {"bruto": 16700, "liquida": 10000 + 5000 - 570, "entrega": 700, "servico": 1000}
    # Resumo de vendas: entrega e 10% continuam fora da receita líquida.
    total = fc.sales_summary([salao(id="a"), nostfood(57, 7, "99food", id="b")], {"99food": 10})["total"]
    assert total["receita_liquida"] == 144.3
    assert total["taxa_entrega"] == 7.0 and total["taxa_servico"] == 10.0


def test_service_fee_payouts_mix_actual_and_forecast():
    snap = date(2026, 12, 9)  # quarta
    actual = {date(2026, 12, 7): 2000, date(2026, 12, 9): 3000,
              date(2026, 12, 1): 99999}  # semana anterior: repasse já feito em 08/12
    avg = {wd: 0 for wd in range(7)}
    avg[4] = 1000  # sexta
    pays = fc.service_fee_payouts(actual, avg, snap, date(2026, 12, 23), payout_weekday=1)
    assert pays == [
        # semana 07-13: 20 + 30 reais + 10 previsto na sexta 11
        {"data": "2026-12-15", "valor_cents": 6000, "semana_inicio": "2026-12-07"},
        # semana 14-20: só previsto (sexta 18)
        {"data": "2026-12-22", "valor_cents": 1000, "semana_inicio": "2026-12-14"},
    ]


def test_service_fee_payout_on_first_day_after_snapshot():
    # Saldo informado no domingo; repasse na segunda seguinte cobre a semana toda, já real.
    snap = date(2026, 12, 13)
    actual = {date(2026, 12, 7 + i): 500 for i in range(7)}
    pays = fc.service_fee_payouts(actual, {}, snap, date(2026, 12, 14), payout_weekday=0)
    assert pays == [{"data": "2026-12-14", "valor_cents": 3500, "semana_inicio": "2026-12-07"}]


def test_cash_projection_counts_delivery_service_and_payout():
    snap = date(2026, 12, 9)
    net = {wd: 10000 for wd in range(7)}
    delivery = {wd: 700 for wd in range(7)}
    service = {wd: 1000 for wd in range(7)}
    r = fc.cash_projection(0, snap, date(2026, 12, 15), net, [], [], delivery_avg=delivery,
                           service_avg=service, service_payouts=[{"data": "2026-12-15", "valor_cents": 9000}])
    first = r["serie"][0]
    assert (first["vendas_previstas"], first["entrega_prevista"], first["taxa_servico_prevista"]) == (100.0, 7.0, 10.0)
    assert first["saldo"] == 117.0
    assert r["serie"][-1]["repasse_10"] == 90.0
    assert len(r["serie"]) == 6  # 10 a 15/12
    assert r["saldo_final"] == 6 * 117.0 - 90.0
    # Sem a entrega, o saldo final cai 7 por dia.
    r2 = fc.cash_projection(0, snap, date(2026, 12, 15), net, [], [], service_avg=service,
                            service_payouts=[{"data": "2026-12-15", "valor_cents": 9000}])
    assert r2["saldo_final"] == r["saldo_final"] - 6 * 7.0


def test_fee_status_counts_orders_even_with_zero_pct():
    """Taxa estimada de 0% (padrão): os pedidos sem baixa continuam "estimado", não somem do status."""
    rec = {"order_id": "a", "valor_cents": 10000, "valor_recebido_cents": 8500}
    s = fc.sales_summary([ifood_manual(id="a"), ifood_manual(id="b")], {"ifood": 0}, {"a": rec})
    row = s["por_canal"]["ifood"]
    assert row["taxa_plataforma_status"] == "misto"
    assert (row["pedidos_taxa_real"], row["pedidos_taxa_estimada"]) == (1, 1)
    assert row["taxa_plataforma_real"] == 15.0 and row["taxa_plataforma_estimada"] == 0.0
    only_est = fc.sales_summary([ifood_manual(id="b")], {"ifood": 0})["por_canal"]["ifood"]
    assert only_est["taxa_plataforma_status"] == "estimado"
    assert fc.sales_summary([salao(id="s")])["por_canal"]["salao"]["taxa_plataforma_status"] is None
