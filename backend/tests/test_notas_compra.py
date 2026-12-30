"""Notas de compra: leitura do QR/chave, página da SEFAZ, gravação sem repetir e resultado do mês. OFFLINE."""
import asyncio

import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

import finance_calc as fc
import nota_compra as nc

CHAVE = "35260537866791000147650020000717961837664556"  # chave pública real, para conferir o dígito
QR = f"https://www.nfce.fazenda.sp.gov.br/qrcode?p={CHAVE}|3|1"


def com_digito(c43):
    return next(c43 + str(d) for d in range(10) if nc.digito_ok(c43 + str(d)))


PAGINA = f"""<html><script>Valor a pagar R$: 1,00</script><div id="u20" class="txtTopo">SUPERMERCADO TESTE LTDA</div>
<div class="text">CNPJ: 37.866.791/0001-47</div><table id="tabResult">
<tr><td><span class="txtTit">CARNE MOIDA KG</span><span class="RCod">(C&oacute;digo: 123 )</span>
<span class="Rqtd"><strong>Qtde.:</strong>5,25</span><span class="RUN"><strong>UN: </strong>KG</span>
<span class="RvlUnit"><strong>Vl. Unit.:</strong>&nbsp;40,00</span></td><td>Vl. Total<br><span class="valor">210,00</span></td></tr>
<tr><td><span class="txtTit">PAO 12 UN</span><span class="RCod">(C&oacute;digo: 9 )</span><strong>Qtde.:</strong>10
<strong>UN: </strong>PC<strong>Vl. Unit.:</strong> 9,5</td><td>Vl. Total <span>95,00</span></td></tr></table>
<div id="linhaTotal"><label>Valor total R$:</label><span>305,00</span></div>
<div><label>Descontos R$:</label><span>5,00</span></div>
<div><label>Valor a pagar R$:</label><span class="totalNumb txtMax">300,00</span></div>
<li><strong>Emiss&atilde;o: </strong>06/05/2026 16:37:00-03:00</li>
<span class="chave">3526 0537 8667 9100 0147 6500 2000 0717 9618 3766 4556</span></html>"""


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs.extend({"id": f"u-{r}", "name": r, "email": f"{r}@x", "role": r, "is_active": True}
                           for r in ("superadmin", "admin", "cashier"))
    monkeypatch.setattr(server, "db", fake)
    from db_indexes import ensure_indexes
    import logging
    asyncio.run(ensure_indexes(fake, logging.getLogger("t")))
    return fake


@pytest.fixture
def pagina(monkeypatch):
    resposta = {"html": PAGINA}

    async def baixar(url):
        resposta["url"] = url
        if isinstance(resposta["html"], Exception):
            raise resposta["html"]
        return resposta["html"]
    monkeypatch.setattr(nc, "_baixar", baixar)
    return resposta


def tok(r="superadmin"):
    return token_for(f"u-{r}")


COMPRA = {"tipo": "carne", "descricao": "Carne do fim de semana", "valor": 300, "data_compra": "2026-05-06", "chave": CHAVE}


def test_le_qr_chave_com_espaco_e_nota_offline():
    lido = nc.ler_codigo(QR)
    assert (lido["chave"], lido["modelo"], lido["cnpj"], lido["numero_nota"]) == (CHAVE, "NFC-e", "37866791000147", "71796")
    assert nc.ler_codigo("3526 0537 8667 9100 0147 6500 2000 0717 9618 3766 4556")["chave"] == CHAVE
    off = nc.ler_codigo(f"https://www.nfce.fazenda.sp.gov.br/qrcode?p={CHAVE}|2|1|06|300.50|ABC|1|HASH")
    assert off["valor"] == 300.5 and off["data"] == "2026-05-06"


def test_le_sat_nfe_e_cnpj_com_letras():
    sat = com_digito("3512341234567800019959000123456" + "123456" + "654321")
    lido = nc.ler_codigo(f"{sat}|20251210143000|89.90||ASSINATURA")
    assert lido["modelo"] == "SAT" and lido["valor"] == 89.9 and lido["data"] == "2025-12-10"
    assert nc.ler_codigo(com_digito("3526051234567800019955001000000123112345678"))["numero_nota"] == "123"
    assert nc.ler_codigo(com_digito("35260512ABC34501DE3555001000000123112345678"))["cnpj"] == "12ABC34501DE35"


@pytest.mark.parametrize("texto", ["", "https://exemplo.com/x", "00020126580014br.gov.bcb.pix", CHAVE[:-1] + "0",
                                   QR.replace("|3|1", "|3|2"), "7891000100103"])
def test_recusa_codigo_que_nao_e_nota(texto):
    with pytest.raises(ValueError):
        nc.ler_codigo(texto)


def test_le_pagina():
    d = nc.ler_pagina(PAGINA, CHAVE)
    assert d["valor"] == 300 and d["fornecedor"] == "SUPERMERCADO TESTE LTDA" and d["data"] == "2026-05-06"
    assert d["itens"] == [
        {"nome": "CARNE MOIDA KG", "quantidade": 5.25, "unidade": "KG", "valor_unitario": 40, "valor_total": 210},
        {"nome": "PAO 12 UN", "quantidade": 10, "unidade": "PC", "valor_unitario": 9.5, "valor_total": 95}]
    assert nc.ler_pagina("<p>Serviço indisponível</p>", CHAVE) is None
    outra = com_digito("3526051234567800019965001000000123112345678")
    assert nc.ler_pagina(PAGINA, outra) is None  # página de outra nota


def test_so_consulta_a_sefaz(pagina):
    malicioso = f"https://malicioso.example/x?p={CHAVE}|3|1"
    asyncio.run(nc.consultar_sefaz(nc.ler_codigo(malicioso)))
    assert pagina["url"].startswith("https://www.nfce.fazenda.sp.gov.br/qrcode?p=" + CHAVE)
    for ruim in ("http://www.nfce.fazenda.sp.gov.br/", "https://fazenda.sp.gov.br.malicioso.example/",
                 "https://127.0.0.1/", "https://malicioso.example/#.fazenda.sp.gov.br"):
        assert not nc._host_ok(ruim)


@pytest.mark.parametrize("metodo,rota", [("GET", "/api/finance/purchases"), ("POST", "/api/finance/purchases"),
                                         ("POST", "/api/finance/purchases/scan"), ("GET", "/api/finance/reports/result")])
def test_so_quem_tem_financeiro(db, metodo, rota):
    assert call(metodo, rota, token=tok("cashier"))[0] == 403
    assert call(metodo, rota)[0] in (401, 403)


def test_escaneia_grava_e_nao_repete(db, pagina):
    st, lida = call("POST", "/api/finance/purchases/scan", token=tok(), body={"codigo": QR})
    assert st == 200 and lida["valor"] == 300 and len(lida["itens"]) == 2 and lida["consultada"]
    assert db.expenses.docs == []  # ler não grava
    st, e = call("POST", "/api/finance/purchases", token=tok(),
                 body={**COMPRA, "fornecedor": "Mercado X", "itens": lida["itens"]})
    assert st == 200 and e["status"] == "paga" and e["categoria"] == "insumos" and e["numero_nota"] == "71796"
    assert db.expenses.docs[0]["valor_cents"] == 30000
    assert call("POST", "/api/finance/purchases", token=tok(), body=COMPRA)[0] == 409
    assert call("POST", "/api/finance/purchases/scan", token=tok(), body={"codigo": QR})[1]["ja_lancada"]["valor"] == 300
    _, mes = call("GET", "/api/finance/purchases?mes=2026-05", token=tok())
    assert mes["valor_total"] == 300 and mes["por_tipo"][0]["nome"] == "Carne" and len(mes["items"][0]["itens"]) == 2
    # Excluída (reabre e cancela), a nota pode entrar de novo e a loja é lembrada.
    for passo in ("reopen", "cancel"):
        assert call("POST", f"/api/finance/expenses/{e['id']}/{passo}", token=tok(), body={"motivo": "valor errado"})[0] == 200
    assert call("POST", "/api/finance/purchases", token=tok(), body={**COMPRA, "fornecedor": "Mercado X"})[0] == 200


def test_indice_unico_barra_dois_aparelhos(db, monkeypatch):
    assert call("POST", "/api/finance/purchases", token=tok(), body=COMPRA)[0] == 200
    original = db.expenses.find_one

    async def ainda_nao_viu(q=None, *a, **k):
        return None if q and "chave_nota" in q else await original(q, *a, **k)
    monkeypatch.setattr(db.expenses, "find_one", ainda_nao_viu)
    assert call("POST", "/api/finance/purchases", token=tok(), body=COMPRA)[0] == 409
    assert len(db.expenses.docs) == 1


def test_sefaz_fora_nao_trava_e_loja_conhecida(db, pagina):
    call("POST", "/api/finance/purchases", token=tok(), body={**COMPRA, "fornecedor": "Açougue Z"})
    outra = com_digito("3526063786679100014765002000071797183766455")
    pagina["html"] = TimeoutError()
    st, lida = call("POST", "/api/finance/purchases/scan", token=tok(), body={"codigo": outra})
    assert st == 200 and lida["valor"] is None and not lida["consultada"]
    assert lida["fornecedor"] == "Açougue Z" and lida["tipo_sugerido"] == "carne"


def test_nota_a_pagar_e_sem_escanear(db):
    corpo = {**COMPRA, "chave": None, "pago": False}
    assert call("POST", "/api/finance/purchases", token=tok(), body=corpo)[0] == 422
    st, e = call("POST", "/api/finance/purchases", token=tok(), body={**corpo, "data_vencimento": "2026-06-06"})
    assert st == 200 and e["status"] == "em_aberto" and e["data_vencimento"] == "2026-06-06"
    assert call("POST", "/api/finance/purchases", token=tok(), body={**corpo, "data_vencimento": "2026-06-06"})[0] == 200
    assert call("POST", "/api/finance/purchases", token=tok(), body={**COMPRA, "tipo": "x"})[0] == 422
    st, e = call("PATCH", f"/api/finance/expenses/{e['id']}", token=tok(), body={"categoria": "gas"})
    assert e["categoria_compra"] is None


@pytest.mark.parametrize("compras,cmv,ficha,situacao", [
    (300, 250, 1000, "lucro"), (900, 800, 1000, "prejuizo"), (900, 250, 1000, "atencao"),
    (0, 0, 0, "sem_dados"), (50, 0, 0, "sem_dados"), (300, 0, 0, "lucro"), (0, 100, 400, "sem_dados")])
def test_situacao_do_mes(compras, cmv, ficha, situacao):
    assert fc.month_result(1000, 100, compras, cmv, ficha, 1000, 200)["situacao"] == situacao


def test_cmv_sem_ficha_e_estimado_na_mesma_proporcao():
    r = fc.month_result(1000, 0, 0, 160, 800, 1000, 0)
    assert r["cmv_estimado_cents"] == 200 and r["lucro_cmv_cents"] == 800 and r["cobertura_fichas_pct"] == 80


def test_resultado_junta_vendas_cmv_compras_e_contas(db, monkeypatch):
    async def custo(recipe):
        return {"total_cost": 10.0}
    monkeypatch.setattr(server, "_compute_recipe_cost", custo)
    db.recipes.docs.append({"product_id": "p1"})
    itens = [{"product_id": "p1", "product_name": "Josué", "quantity": 10, "unit_price": 40}]
    db.orders.docs.append({"id": "o1", "is_closed": True, "closed_at": "2026-05-10T23:00:00+00:00", "status": "delivered",
                           "table_number": 5, "origin": "table", "total": 400, "service_fee": 0, "items": itens})
    call("POST", "/api/finance/purchases", token=tok(), body={**COMPRA, "valor": 120})
    for cat, v in (("aluguel", 50), ("taxas_plataforma", 20), ("energia", 10)):
        call("POST", "/api/finance/expenses", token=tok(),
             body={"descricao": cat, "categoria": cat, "valor": v, "data_vencimento": "2026-05-20"})
    st, r = call("GET", "/api/finance/reports/result?mes=2026-05", token=tok())
    assert st == 200, r
    assert (r["receita"], r["cmv_estimado"], r["compras"], r["contas"], r["taxa_plataforma"]) == (400, 100, 120, 60, 20)
    assert (r["lucro_cmv"], r["lucro_compras"], r["situacao"]) == (220, 200, "lucro")
    assert r["diferenca_compras_cmv"] == 20 and any("Folha" in a for a in r["avisos"])
    assert call("GET", "/api/finance/reports/result?mes=2099-01", token=tok())[0] == 422
