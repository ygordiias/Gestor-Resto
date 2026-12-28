"""Fidelidade do site (fidelidade.py): cupom, conta com PIN, ganho e troca de pontos.

Teste OFFLINE (banco falso em memória, sem servidor e sem rede). Nos testes de concorrência o
banco falso cede a vez antes de cada operação, para as chamadas se intercalarem de verdade.
Rodar: cd backend && python -m pytest tests/test_fidelidade.py
"""
import asyncio
import copy
import logging
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from starlette.requests import Request

import fidelidade
import order_billing as billing
import promotions
from _fake_mongo import Collection, FakeDB
from _offline_app import call, server, token_for

FONE, OUTRO = "16999990000", "16988887777"
PIN = "408215"
HOJE = datetime(2026, 12, 25, 20, 0, tzinfo=promotions.LOCAL_TZ)
RESPOSTA_DE_HOJE = {"order_code", "tracking_token", "order_id", "total", "subtotal", "delivery_fee", "status",
                    "payment_status"}


class ColecaoLenta(Collection):
    """Cada operação cede a vez antes e depois roda inteira (como no MongoDB)."""
    atomica = False

    async def _rodar(self, nome, *a, **k):
        if not self.atomica:
            await asyncio.sleep(0)
        antes, self.atomica = self.atomica, True
        try:
            return await getattr(super(), nome)(*a, **k)
        finally:
            self.atomica = antes

    async def find_one(self, *a, **k):
        return await self._rodar("find_one", *a, **k)

    async def insert_one(self, *a, **k):
        return await self._rodar("insert_one", *a, **k)

    async def update_one(self, *a, **k):
        return await self._rodar("update_one", *a, **k)

    async def delete_one(self, *a, **k):
        return await self._rodar("delete_one", *a, **k)

    async def find_one_and_update(self, *a, **k):
        return await self._rodar("find_one_and_update", *a, **k)


class BancoLento(FakeDB):
    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return self._cols.setdefault(name, ColecaoLenta(name))


@pytest.fixture
def db(monkeypatch):
    fake = BancoLento()
    fake.products.docs.extend([
        {"id": "p-davi", "name": "O Rei Davi", "price": 45.0, "site_price": 39.9, "type": "food",
         "category_id": "c1", "is_available": True, "image_url": "https://exemplo/davi.webp"},
        {"id": "p-coca", "name": "Coca-Cola 350ml", "price": 7.55, "type": "drink", "category_id": "c2",
         "is_available": True},
        {"id": "p-agua", "name": "Água", "price": 4.0, "type": "drink", "category_id": "c2", "is_available": True,
         "counter_item": True},
        {"id": "p-elias", "name": "Elias", "price": 50.0, "type": "food", "category_id": "c1", "is_available": True,
         "option_groups": [{"id": "g", "name": "Ponto da carne", "show_if": None, "required": True, "max": 1,
                            "options": [{"id": "o", "name": "Ao ponto", "price": 0, "product_id": None}]}]},
        {"id": "p-samuel", "name": "Samuel", "price": 30.0, "type": "food", "category_id": "c1", "is_available": True,
         "option_groups": [{"id": "g", "name": "Adicionais", "show_if": None, "required": False, "max": 2, "options": [
             {"id": "bacon", "name": "Bacon", "price": 5.55, "product_id": None}]}]},
    ])
    fake.categories.docs.extend([{"id": "c1", "name": "Hambúrgueres"}, {"id": "c2", "name": "Bebidas"}])
    fake.delivery_zones.docs.append({"id": "z", "name": "Centro", "fee": 5.1, "is_active": True})
    fake.users.docs.extend([
        {"id": "adm", "name": "Super", "email": "a@x", "role": "superadmin", "is_active": True},
        {"id": "ger", "name": "Gerente", "email": "g@x", "role": "admin", "is_active": True},
        {"id": "cx", "name": "Caixa", "email": "c@x", "role": "cashier", "is_active": True}])
    monkeypatch.setattr(server, "db", fake)
    monkeypatch.setattr(server.store_hours, "status", lambda *a, **k: {"is_open": True, "label": ""})
    monkeypatch.setattr(promotions, "now_local", lambda: HOJE)
    return fake


# ---------- apoio ----------

def gestor(metodo, rota, body=None):
    return call(metodo, f"/api/fidelidade/{rota}", token_for("adm"), body)


def ligar(cupons=True, pontos=True, **extra):
    status, body = gestor("PUT", "config", {"cupons_ativo": cupons, "pontos_ativo": pontos, **extra})
    assert status == 200, body


def cupom(**extra):
    status, body = gestor("POST", "cupons", {
        "codigo": "natal10", "titulo": "10% no site", "percentual": 10, "minimo": 0, "inicio": "2026-12-25",
        "fim": "2026-12-31", "limite_total": None, "ativo": True, **extra})
    assert status == 201, body
    return body


def recompensa(product_id="p-coca", pontos=80, dinheiro=0, ativo=True):
    status, body = gestor("POST", "recompensas", {
        "product_id": product_id, "pontos": pontos, "dinheiro": dinheiro, "ativo": ativo})
    assert status == 201, body
    return body


def corpo(*itens, fone=FONE, **extra):
    return {"customer_name": "Ana Cliente", "customer_phone": fone, "delivery_type": "delivery", "address": "Rua A, 1",
            "delivery_zone_id": "z", "payment_method": "pix",
            "items": [{"product_id": p, "name": "x", "price": 0, "quantity": q, **(o[0] if o else {})}
                      for p, q, *o in (itens or [("p-davi", 1)])], **extra}


_ip = iter(range(1, 100000))


def ip():
    n = next(_ip)
    return f"10.{n // 65536}.{n // 256 % 256}.{n % 256}"


def pedir(*itens, token=None, **extra):
    headers = {"x-forwarded-for": ip()}
    if token:
        headers["x-loja-token"] = token
    return call("POST", "/api/public/pedido", body=corpo(*itens, **extra), headers=headers)


def publico(metodo, rota, body=None, token=None, de=None):
    headers = {"x-forwarded-for": de or ip()}
    if token:
        headers["x-loja-token"] = token
    return call(metodo, f"/api/public/{rota}", body=body, headers=headers)


def pedido_db(db, order_id):
    return next(o for o in db.orders.docs if o["id"] == order_id)


def fechar(db, order_id, status="delivered"):
    pedido_db(db, order_id).update(is_closed=True, status=status, closed_at="2026-12-25T23:00:00+00:00")


def cancelar(order_id):
    return call("PATCH", f"/api/orders/{order_id}/cancel", token_for("adm"), {"reason": "cliente desistiu"})


def conta(db, saldo=None, fone=FONE):
    """Pedido no site + conta. Devolve o token da sessão."""
    s, feito = pedir(("p-agua", 1), fone=fone)
    assert s == 200, feito
    s, body = publico("POST", "pontos/conta", {"tracking_token": feito["tracking_token"], "pin": PIN, "nome": "Ana"})
    assert s == 200, body
    if saldo is not None:
        ficha(db, fone)["saldo"] = saldo
    return body["token"]


def ficha(db, fone=FONE):
    return next(c for c in db.pontos_contas.docs if c["telefone"] == fone)


def saldo(token):
    s, body = publico("GET", "pontos/eu", token=token)
    assert s == 200, body
    return body["saldo"]


def juntos(*tarefas):
    async def rodar():
        return await asyncio.gather(*tarefas, return_exceptions=True)
    return asyncio.run(rodar())


def pedir_async(*itens, token=None, **extra):
    headers = [(b"x-forwarded-for", ip().encode())] + ([(b"x-loja-token", token.encode())] if token else [])
    return server.create_public_order(server.PublicOrderCreate(**corpo(*itens, **extra)),
                                      Request({"type": "http", "headers": headers}))


def certos(db):
    """Os totais gravados batem com a conta do caixa (order_billing), que recalcula tudo."""
    for order in db.orders.docs:
        novos = billing.totals(copy.deepcopy(order))
        for campo in ("subtotal", "total", "item_promo_total"):
            assert order[campo] == novos[campo], (campo, order[campo], novos[campo])


# ---------- desligado ----------

def test_desligado_resposta_e_pedido_iguais_aos_de_hoje(db):
    s, a = pedir(("p-davi", 2))
    db.cupons.docs.append({"id": "c", "codigo": "NATAL10", "ativo": True, "percentual": 10, "minimo": 0,
                           "inicio": "2026-01-01", "fim": "2026-12-31", "limite_total": None, "usos": 0})
    s2, b = pedir(("p-davi", 2), cupom="NATAL10", recompensa_id="r")
    assert s == s2 == 200
    assert set(a) == set(b) == RESPOSTA_DE_HOJE
    o1, o2 = db.orders.docs
    assert set(o1) == set(o2) and "fidelidade" not in o1
    assert o1["items"][0].keys() == o2["items"][0].keys() and "promo_id" not in o2["items"][0]
    assert a["total"] == b["total"] and round(a["total"], 2) == 84.9 and o1["item_promo_total"] == 0
    assert db.cupons_usos.docs == [] and db.cupons.docs[0]["usos"] == 0


def test_desligado_vitrine_vazia_e_rotas_fechadas(db):
    assert publico("GET", "fidelidade") == (200, {
        "cupons_ativo": False, "pontos_ativo": False, "pontos_por_real": 1, "cupons": [], "recompensas": []})
    assert publico("POST", "cupom/validar", {"codigo": "X10", "subtotal": 10})[0] == 400
    assert publico("POST", "pontos/entrar", {"telefone": FONE, "pin": PIN})[0] == 409
    assert publico("GET", "pontos/eu")[0] == 409


def test_ligado_sem_usar_nada_nao_muda_valores(db):
    ligar()
    s, body = pedir(("p-davi", 1))
    assert s == 200 and set(body) == RESPOSTA_DE_HOJE | {"desconto_cupom", "pontos_usados"}
    assert (body["total"], body["desconto_cupom"], body["pontos_usados"]) == (45.0, 0, 0)


# ---------- cupom ----------

def test_percentual_arredonda_por_unidade_e_multiplica(db):
    ligar()
    cupom(percentual=15)
    # 7,55 x 15% = 1,1325 -> 1,13 por unidade; 39,90 x 15% = 5,985 -> 5,99
    s, body = pedir(("p-coca", 3), ("p-davi", 1), cupom=" natal10 ")
    assert s == 200
    assert body["desconto_cupom"] == 9.38 and body["subtotal"] == 53.17 and body["total"] == 58.27
    item = db.orders.docs[0]["items"][0]
    assert item["promo_id"].startswith("cupom:") and item["promo_name"] == "Cupom NATAL10"
    assert (item["promo_original_price"], item["promo_price"], item["unit_price"]) == (7.55, 6.42, 6.42)
    assert (item["promo_type"], item["promo_value"]) == ("percent", 15)
    assert db.orders.docs[0]["item_promo_total"] == 9.38
    certos(db)


def test_desconto_conta_os_acrescimos(db):
    ligar()
    cupom()
    s, body = pedir(("p-samuel", 2, {"choices": {"g": ["bacon"]}}), cupom="NATAL10")
    assert s == 200 and body["desconto_cupom"] == 7.12 and body["subtotal"] == 63.98  # 35,55 - 3,56
    certos(db)


def test_preco_e_desconto_do_navegador_sao_ignorados(db):
    ligar()
    cupom()
    s, body = pedir(("p-davi", 1), cupom="NATAL10", desconto_cupom=39, percentual=90, pontos_usados=0)
    assert s == 200 and body["desconto_cupom"] == 3.99


def promocao(db):
    db.promotions.docs.append({
        "id": "pr", "name": "Coca em dobro", "discount_type": "percent", "discount_value": 20.0, "category_ids": [],
        "product_ids": ["p-coca"], "start_date": "2026-12-01", "end_date": "2026-12-31", "weekdays": [],
        "start_time": None, "end_time": None, "channels": ["cardapio"], "is_active": True})


def test_nao_acumula_com_promocao(db):
    ligar()
    cupom()
    promocao(db)
    s, body = pedir(("p-coca", 1), ("p-davi", 1), cupom="NATAL10")
    assert s == 200 and body["desconto_cupom"] == 3.99
    coca, davi = db.orders.docs[0]["items"]
    assert coca["promo_id"] == "pr" and coca["unit_price"] == 6.04
    assert davi["promo_id"].startswith("cupom:")
    certos(db)


def test_so_itens_em_promocao_nao_gasta_o_cupom(db):
    ligar()
    cupom()
    promocao(db)
    s, body = pedir(("p-coca", 1), cupom="NATAL10")
    assert s == 400 and "promoção" in body["detail"]
    assert db.orders.docs == [] and db.cupons_usos.docs == [] and db.cupons.docs[0]["usos"] == 0


def test_minimo_sem_contar_a_entrega(db):
    ligar()
    cupom(minimo=40)
    s, body = pedir(("p-davi", 1), cupom="NATAL10")  # 39,90 + 5,10 de entrega
    assert s == 400 and "R$ 40,00" in body["detail"]
    assert publico("POST", "cupom/validar", {"codigo": "natal10", "subtotal": 39.99})[0] == 400
    assert publico("POST", "cupom/validar", {"codigo": "natal10", "subtotal": 40}) == (
        200, {"ok": True, "codigo": "NATAL10", "titulo": "10% no site", "percentual": 10, "minimo": 40.0})
    assert pedir(("p-davi", 1), ("p-agua", 1), cupom="NATAL10")[0] == 200


@pytest.mark.parametrize("quando,vale", [
    (datetime(2026, 12, 24, 23, 59, 59), False), (datetime(2026, 12, 25, 0, 0), True),
    (datetime(2026, 12, 31, 23, 59, 59), True), (datetime(2027, 1, 1, 0, 0), False)])
def test_validade_nos_limites(db, monkeypatch, quando, vale):
    ligar()
    cupom()
    monkeypatch.setattr(promotions, "now_local", lambda: quando.replace(tzinfo=promotions.LOCAL_TZ))
    assert (pedir(cupom="NATAL10")[0] == 200) is vale
    assert (publico("POST", "cupom/validar", {"codigo": "NATAL10", "subtotal": 50})[0] == 200) is vale
    assert bool(publico("GET", "fidelidade")[1]["cupons"]) is vale


def test_cupom_inexistente_ou_desligado(db):
    ligar()
    c = cupom()
    assert pedir(cupom="NADA10")[0] == 400
    assert gestor("PUT", f"cupons/{c['id']}", {"ativo": False})[0] == 200
    assert pedir(cupom="NATAL10")[0] == 400 and db.orders.docs == []


def test_um_uso_por_telefone_em_qualquer_formato(db):
    ligar()
    cupom()
    assert pedir(cupom="NATAL10", fone="(16) 99999-0000")[0] == 200
    for formato in ("16999990000", "+55 16 99999-0000", "5516999990000"):
        s, body = pedir(cupom="NATAL10", fone=formato)
        assert s == 400 and "já usou" in body["detail"]
        assert publico("POST", "cupom/validar", {"codigo": "NATAL10", "subtotal": 50, "telefone": formato})[0] == 400
    assert pedir(cupom="NATAL10", fone=OUTRO)[0] == 200
    assert db.cupons.docs[0]["usos"] == 2


def test_mesmo_telefone_ao_mesmo_tempo(db):
    ligar()
    cupom()
    r = juntos(*(pedir_async(cupom="NATAL10") for _ in range(5)))
    assert sum(isinstance(x, dict) for x in r) == 1
    assert len(db.orders.docs) == 1 and db.cupons.docs[0]["usos"] == 1 and len(db.cupons_usos.docs) == 1


def test_limite_total_com_pedidos_ao_mesmo_tempo(db):
    ligar()
    cupom(limite_total=3)
    r = juntos(*(pedir_async(cupom="NATAL10", fone=f"1698888000{i}") for i in range(8)))
    assert sum(isinstance(x, dict) for x in r) == 3
    assert all(isinstance(x, (dict, HTTPException)) for x in r)
    assert len(db.orders.docs) == 3 and db.cupons.docs[0]["usos"] == 3
    s, body = pedir(cupom="NATAL10", fone=OUTRO)
    assert s == 400 and "esgotou" in body["detail"]
    assert publico("GET", "fidelidade")[1]["cupons"] == []


def test_cancelar_libera_o_cupom_uma_vez(db):
    ligar()
    cupom()
    _, feito = pedir(cupom="NATAL10")
    assert cancelar(feito["order_id"])[0] == 200
    juntos(*(fidelidade.varrer_tudo() for _ in range(4)))
    assert db.cupons_usos.docs == [] and db.cupons.docs[0]["usos"] == 0
    assert pedir(cupom="NATAL10")[0] == 200


# ---------- conta e PIN ----------

def test_conta_so_com_o_codigo_de_pedido_do_site(db):
    ligar()
    _, feito = pedir(fone="(16) 99999-0000")
    db.orders.docs.append({"id": "ifood", "tracking_token": "t" * 30, "origin": "ifood", "customer_phone": OUTRO,
                           "status": "pending", "created_at": "2026-12-25T10:00:00+00:00"})
    for ruim in (None, "", feito["order_code"], "x" * 30, "t" * 30, {"$ne": None}):
        s, _ = publico("POST", "pontos/conta", {"tracking_token": ruim, "pin": PIN, "telefone": OUTRO})
        assert s == 404
    # O telefone vem do pedido, nunca do corpo.
    s, body = publico("POST", "pontos/conta",
                      {"tracking_token": feito["tracking_token"], "pin": PIN, "telefone": OUTRO, "nome": " Ana  B "})
    assert s == 200 and set(body) == {"token", "telefone_mascarado", "nome", "saldo"}
    assert body["nome"] == "Ana B" and FONE not in str(body)
    assert [c["telefone"] for c in db.pontos_contas.docs] == [FONE]
    # Já tem conta: o link do pedido não troca o PIN.
    assert publico("POST", "pontos/conta", {"tracking_token": feito["tracking_token"], "pin": "902146"})[0] == 409


@pytest.mark.parametrize("pin", ["12345", "1234567", "abcdef", "", None, 408215, "111111", "123456", "４０８２１５"])
def test_pin_recusado(db, pin):
    ligar()
    _, feito = pedir()
    assert publico("POST", "pontos/conta", {"tracking_token": feito["tracking_token"], "pin": pin})[0] == 400
    assert db.pontos_contas.docs == []


def test_pin_e_token_so_como_hash_e_nada_no_log(db, caplog):
    caplog.set_level(logging.DEBUG)
    ligar()
    token = conta(db)
    publico("POST", "pontos/entrar", {"telefone": FONE, "pin": "908172"})
    texto = str([db.pontos_contas.docs, db.pontos_sessoes.docs, db.login_attempts.docs])
    assert PIN not in texto and token not in texto
    assert all(x not in caplog.text for x in (PIN, "908172", FONE, token))


def test_log_de_acesso_sem_o_telefone():
    filtros = [f for f in logging.getLogger("uvicorn.access").filters if isinstance(f, fidelidade._SemTelefone)]
    assert filtros
    for rota in (f"/api/fidelidade/contas?telefone={FONE}", "/api/fidelidade/contas?telefone=%2816%29%2099999-0000",
                 f"/api/fidelidade/contas/{FONE}/zerar-pin"):
        rec = logging.LogRecord("uvicorn.access", 20, "", 0, '%s - "%s %s HTTP/%s" %d',
                                ("1.1.1.1:1", "GET", rota, "1.1", 200), None)
        assert filtros[0].filter(rec) and "9999" not in rec.getMessage() and "/fidelidade/contas" in rec.getMessage()


def test_entrar_em_outro_formato_e_sair(db):
    ligar()
    conta(db)
    s, body = publico("POST", "pontos/entrar", {"telefone": "+55 (16) 99999-0000", "pin": PIN})
    assert s == 200
    assert publico("GET", "pontos/eu", token=body["token"])[0] == 200
    assert publico("POST", "pontos/sair", token=body["token"])[0] == 200
    assert publico("GET", "pontos/eu", token=body["token"])[0] == 401


def test_cinco_erros_bloqueiam_15_minutos(db, monkeypatch):
    ligar()
    conta(db)
    for _ in range(5):
        assert publico("POST", "pontos/entrar", {"telefone": FONE, "pin": "908172"})[0] == 401
    s, body = publico("POST", "pontos/entrar", {"telefone": "+5516999990000", "pin": PIN})  # certo, mas bloqueado
    assert s == 429 and "15 min" in body["detail"]
    assert ficha(db)["bloqueada_ate"]
    agora = datetime.now(timezone.utc)
    monkeypatch.setattr(fidelidade, "_agora", lambda: agora + timedelta(minutes=14))
    assert publico("POST", "pontos/entrar", {"telefone": FONE, "pin": PIN})[0] == 429
    monkeypatch.setattr(fidelidade, "_agora", lambda: agora + timedelta(minutes=15, seconds=5))
    assert publico("POST", "pontos/entrar", {"telefone": FONE, "pin": PIN})[0] == 200
    assert ficha(db)["bloqueada_ate"] is None


def test_erros_simultaneos_nao_furam_o_bloqueio(db):
    ligar()
    conta(db)
    r = juntos(*(fidelidade._entrar_com_pin({"telefone": FONE, "pin": f"90817{i}"}) for i in range(9)))
    assert sorted(x.status_code for x in r) == [401] * 5 + [429] * 4


def test_telefone_sem_conta_responde_igual(db):
    ligar()
    conta(db)
    erros = [publico("POST", "pontos/entrar", {"telefone": f, "pin": "908172"}) for f in (FONE, OUTRO)]
    assert erros[0] == erros[1]
    for _ in range(4):
        publico("POST", "pontos/entrar", {"telefone": OUTRO, "pin": "908172"})
    assert publico("POST", "pontos/entrar", {"telefone": OUTRO, "pin": "908172"})[0] == 429


def test_sessao_expirada(db, monkeypatch):
    ligar()
    token = conta(db, saldo=100)
    r = recompensa()
    agora = datetime.now(timezone.utc)
    monkeypatch.setattr(fidelidade, "_agora", lambda: agora + timedelta(days=29, hours=23))
    assert publico("GET", "pontos/eu", token=token)[0] == 200
    monkeypatch.setattr(fidelidade, "_agora", lambda: agora + timedelta(days=30, seconds=5))
    assert publico("GET", "pontos/eu", token=token)[0] == 401
    assert pedir(token=token, recompensa_id=r["id"])[0] == 401
    assert ficha(db)["saldo"] == 100 and len(db.orders.docs) == 1


def test_limite_de_tentativas_por_ip(db):
    ligar()
    rotas = [("cupom/validar", {"codigo": "X", "subtotal": 1}, 30), ("pontos/conta", {"pin": PIN}, 10),
             ("pontos/cadastro", {"pin": PIN}, 10), ("pontos/entrar", {"telefone": "x"}, 30)]
    for rota, body, limite in rotas:
        for _ in range(limite):
            assert publico("POST", rota, body, de="198.51.100.9")[0] != 429
        assert publico("POST", rota, body, de="198.51.100.9")[0] == 429


def test_eu_traz_telefone_e_ultimo_endereco_so_da_propria_conta(db):
    ligar()
    token = conta(db)  # o pedido que criou a conta já vale
    eu = publico("GET", "pontos/eu", token=token)[1]
    assert eu["telefone"] == FONE and eu["ultimo_endereco"] == {"address": "Rua A, 1", "delivery_zone_id": "z"}
    assert pedir(address="Rua de Outra Pessoa, 9")[0] == 200  # mesmo telefone, sem a sessão
    assert publico("GET", "pontos/eu", token=token)[1]["ultimo_endereco"]["address"] == "Rua A, 1"
    assert pedir(token=token, address="Rua B, 2 — fundos")[0] == 200
    assert pedir(token=token, delivery_type="retirada", address=None, delivery_zone_id=None)[0] == 200
    assert publico("GET", "pontos/eu", token=token)[1]["ultimo_endereco"]["address"] == "Rua B, 2 — fundos"
    # Quem se cadastra com o telefone de uma conta que já existe não deixa o endereço dele nela.
    intruso = cadastrar(FONE)[1]["token"]
    pendente = publico("GET", "pontos/eu", token=intruso)[1]
    assert pendente["ultimo_endereco"] is None
    assert pedir(token=intruso, address="Rua do Intruso, 3")[0] == 200
    assert publico("GET", "pontos/eu", token=token)[1]["ultimo_endereco"]["address"] == "Rua B, 2 — fundos"
    # As outras respostas seguem só com o telefone mascarado.
    assert FONE not in str(publico("POST", "pontos/entrar", {"telefone": FONE, "pin": PIN})[1])


def test_pin_zerado_nao_mostra_o_endereco_antigo(db):
    ligar()
    conta(db)
    assert gestor("POST", f"contas/{FONE}/zerar-pin")[0] == 200
    s, feito = pedir(delivery_type="retirada", address=None, delivery_zone_id=None)
    s, body = publico("POST", "pontos/conta", {"tracking_token": feito["tracking_token"], "pin": "804715", "nome": "Outra"})
    assert s == 200, body
    assert publico("GET", "pontos/eu", token=body["token"])[1]["ultimo_endereco"] is None


def test_zerar_pin_exige_outro_pedido(db):
    ligar()
    token = conta(db, saldo=70)
    velho = db.orders.docs[0]["tracking_token"]
    assert gestor("POST", f"contas/{FONE}/zerar-pin")[0] == 200
    assert publico("GET", "pontos/eu", token=token)[0] == 401
    assert publico("POST", "pontos/entrar", {"telefone": FONE, "pin": PIN})[0] == 401
    assert publico("POST", "pontos/conta", {"tracking_token": velho, "pin": "902146"})[0] == 409
    _, novo = pedir()
    s, body = publico("POST", "pontos/conta", {"tracking_token": novo["tracking_token"], "pin": "902146"})
    assert s == 200 and body["saldo"] == 70 and body["nome"] == "Ana"
    assert gestor("POST", f"contas/{OUTRO}/zerar-pin")[0] == 404


# ---------- cadastro pela aba Pontos (sem pedido) ----------

def cadastrar(fone=FONE, pin="902146", nome="Bia"):
    return publico("POST", "pontos/cadastro", {"telefone": fone, "pin": pin, "nome": nome})


def test_cadastro_fica_pendente_e_o_primeiro_pedido_confirma(db):
    ligar()
    s, body = cadastrar("(16) 99999-0000")
    assert s == 200 and body["confirmada"] is False and body["saldo"] == 0 and FONE not in str(body)
    assert db.pontos_contas.docs == [] and "902146" not in str(db.pontos_cadastros.docs)
    token = body["token"]
    assert publico("GET", "pontos/eu", token=token)[1]["confirmada"] is False
    s, feito = pedir(token=token)
    assert s == 200
    s, eu = publico("GET", "pontos/eu", token=token)
    assert s == 200 and "confirmada" not in eu and eu["nome"] == "Bia"
    assert db.pontos_cadastros.docs == []
    fechar(db, feito["order_id"])
    assert saldo(token) == 39  # o próprio pedido que confirmou já vale pontos
    assert publico("POST", "pontos/entrar", {"telefone": FONE, "pin": "902146"})[1]["saldo"] == 39


def test_cadastro_nao_revela_quem_tem_conta_nem_mexe_nela(db):
    ligar()
    conta(db, saldo=70)
    antes = copy.deepcopy(ficha(db))
    com, sem = cadastrar(FONE), cadastrar(OUTRO)
    assert com[0] == sem[0] == 200 and set(com[1]) == set(sem[1])
    assert {k: com[1][k] for k in ("nome", "saldo", "confirmada")} == {k: sem[1][k] for k in ("nome", "saldo", "confirmada")}
    for r in (com, sem):
        s, eu = publico("GET", "pontos/eu", token=r[1]["token"])
        assert (s, eu["saldo"], eu["extrato"], eu["confirmada"]) == (200, 0, [], False)
    # Entrar com o PIN do cadastro também não mostra o saldo da conta que já existia.
    assert publico("POST", "pontos/entrar", {"telefone": FONE, "pin": "902146"})[1]["saldo"] == 0
    assert ficha(db) == antes


def test_pedido_com_telefone_que_ja_tinha_conta_nao_troca_o_pin(db):
    ligar()
    conta(db, saldo=70)
    token = cadastrar()[1]["token"]
    assert pedir(token=token)[0] == 200
    assert publico("GET", "pontos/eu", token=token)[0] == 401
    assert publico("POST", "pontos/entrar", {"telefone": FONE, "pin": "902146"})[0] == 401
    assert publico("POST", "pontos/entrar", {"telefone": FONE, "pin": PIN})[1]["saldo"] == 70


def test_pedidos_simultaneos_confirmam_uma_vez_e_mantem_a_sessao(db):
    ligar()
    token = cadastrar()[1]["token"]
    r = juntos(*(pedir_async(token=token) for _ in range(5)))
    assert not [x for x in r if isinstance(x, Exception)]
    assert len(db.pontos_contas.docs) == 1 and db.pontos_cadastros.docs == []
    assert saldo(token) == 0


def test_pedido_com_outro_telefone_nao_confirma(db):
    ligar()
    token = cadastrar()[1]["token"]
    assert pedir(token=token, fone=OUTRO)[0] == 200
    assert db.pontos_contas.docs == []
    assert publico("GET", "pontos/eu", token=token)[1]["confirmada"] is False


def test_cadastro_pendente_nao_troca_pontos(db):
    ligar()
    r = recompensa()
    token = cadastrar()[1]["token"]
    assert pedir(token=token, recompensa_id=r["id"])[0] == 409
    assert db.orders.docs == []


def test_cadastro_alheio_nao_da_tentativas_extras_no_pin_da_conta(db):
    ligar()
    conta(db)
    cadastrar()  # quem ataca conhece este PIN
    for pin in ("908172", "908173", "902146", "908174", "902146"):
        publico("POST", "pontos/entrar", {"telefone": FONE, "pin": pin})
    assert publico("POST", "pontos/entrar", {"telefone": FONE, "pin": "902146"})[0] == 429


def test_falha_ao_confirmar_nao_derruba_o_pedido(db, monkeypatch):
    ligar()
    token = cadastrar()[1]["token"]

    async def quebra(*a, **k):
        raise RuntimeError("banco")
    monkeypatch.setattr(fidelidade, "_gravar_conta", quebra)
    assert pedir(token=token)[0] == 200 and len(db.orders.docs) == 1


@pytest.mark.parametrize("troca", [{"nome": " "}, {"nome": None}, {"telefone": "999990000"}, {"telefone": None},
                                   {"pin": "1234"}, {"pin": "123456"}, {"pin": 902146}, {"pin": {"$ne": None}}])
def test_cadastro_recusa_dados_ruins(db, troca):
    ligar()
    corpo_ = {"nome": "Bia", "telefone": FONE, "pin": "902146", **troca}
    assert publico("POST", "pontos/cadastro", corpo_)[0] == 400
    assert db.pontos_cadastros.docs == []


def test_cadastro_com_os_pontos_desligados(db):
    assert cadastrar()[0] == 409


def test_pontos_antigos_so_entram_depois_do_primeiro_pedido_entregue(db):
    _, antigo = pedir()  # pontos desligados: não conta nunca
    ligar()
    _, valendo = pedir()
    for p in (antigo, valendo):
        fechar(db, p["order_id"])
    token = cadastrar()[1]["token"]
    assert publico("GET", "pontos/eu", token=token)[1]["saldo"] == 0
    _, primeiro = pedir(token=token)
    juntos(*(fidelidade.varrer_tudo() for _ in range(3)))
    assert saldo(token) == 0  # conta criada, mas nada entregue ainda
    fechar(db, primeiro["order_id"])
    juntos(*(fidelidade.varrer_tudo() for _ in range(3)))
    assert saldo(token) == 78  # o primeiro + o antigo, uma vez cada
    assert len(db.pontos_lancamentos.docs) == 2


@pytest.mark.parametrize("fim", [{"status": "cancelled"}, {"payment_status": "not_received"}])
def test_pedido_falso_nao_libera_os_pontos_de_outra_pessoa(db, fim):
    ligar()
    _, da_vitima = pedir()
    fechar(db, da_vitima["order_id"])
    token = cadastrar()[1]["token"]
    _, falso = pedir(token=token)
    fechar(db, falso["order_id"])
    pedido_db(db, falso["order_id"]).update(fim)
    assert saldo(token) == 0
    _, real = pedir(token=token)
    fechar(db, real["order_id"])
    assert saldo(token) == 78


def test_pedido_sem_a_sessao_da_conta_nao_libera_os_antigos(db):
    """O dono verdadeiro do telefone segue pedindo sem saber da conta que outra pessoa criou."""
    ligar()
    _, antigo = pedir()
    fechar(db, antigo["order_id"])
    token = cadastrar()[1]["token"]
    pedir(token=token)
    _, do_dono = pedir()
    fechar(db, do_dono["order_id"])
    assert saldo(token) == 39  # só o próprio pedido; o antigo segue esperando


def test_conta_criada_na_confirmacao_segue_a_mesma_regra(db):
    ligar()
    _, antigo = pedir()
    fechar(db, antigo["order_id"])
    _, novo = pedir()
    token = publico("POST", "pontos/conta", {"tracking_token": novo["tracking_token"], "pin": PIN})[1]["token"]
    assert saldo(token) == 0
    fechar(db, novo["order_id"])
    assert saldo(token) == 78


def test_conta_de_antes_da_regra_continua_creditando(db):
    ligar()
    _, antigo = pedir()
    fechar(db, antigo["order_id"])
    token = conta(db)
    ficha(db).pop("pedido_origem")
    assert saldo(token) == 39


# ---------- ganho ----------

def test_credito_uma_vez_mesmo_com_varredura_simultanea(db):
    ligar()
    token = conta(db)
    _, feito = pedir(("p-davi", 1))  # 39,90 de produto + 5,10 de entrega
    assert saldo(token) == 0  # ainda não fechou
    fechar(db, feito["order_id"])
    juntos(*(fidelidade._varrer_conta(FONE) for _ in range(6)), *(fidelidade.varrer_tudo() for _ in range(3)))
    assert ficha(db)["saldo"] == 39
    assert saldo(token) == 39
    assert [(x["tipo"], x["pontos"]) for x in db.pontos_lancamentos.docs] == [("ganho", 39)]
    _, eu = publico("GET", "pontos/eu", token=token)
    assert eu["extrato"][0] == {"tipo": "ganho", "pontos": 39, "em": eu["extrato"][0]["em"],
                                "descricao": f"Pedido {feito['order_code']}"}


def test_queda_entre_extrato_e_saldo_se_corrige(db):
    ligar()
    token = conta(db)
    _, feito = pedir(("p-davi", 1))
    fechar(db, feito["order_id"])
    db.pontos_lancamentos.docs.append({"id": "l", "telefone": FONE, "order_id": feito["order_id"], "tipo": "ganho",
                                       "pontos": 39, "descricao": "x", "em": "2026-12-25T00:00:00+00:00"})
    assert saldo(token) == 39 and saldo(token) == 39


def test_so_pedido_do_site_feito_com_os_pontos_ligados(db):
    antes = pedir(("p-davi", 1))[1]
    ligar(pontos_por_real=1)
    token = conta(db)
    fechar(db, antes["order_id"])
    base = {"customer_phone": FONE, "is_closed": True, "status": "delivered", "source": "online",
            "created_at": "2026-12-25T22:00:00+00:00", "fidelidade": {"pontos_por_real": 1},
            "items": [{"unit_price": 100.0, "quantity": 1, "status": "delivered"}]}
    db.orders.docs.extend([
        {**base, "id": "a", "origin": "ifood", "platform": "ifood"},
        {**base, "id": "b", "origin": "web", "platform": "99food"},
        {**base, "id": "c", "origin": "web", "external_source": "nostfood"},
        {**base, "id": "d", "origin": "web", "is_comp": True},
        {**base, "id": "e", "origin": "web", "status": "cancelled"}])
    assert saldo(token) == 0 and db.pontos_lancamentos.docs == []


def test_item_cancelado_nao_da_ponto_e_centavos_para_baixo(db):
    ligar()
    token = conta(db)
    _, feito = pedir(("p-coca", 2), ("p-davi", 1))
    pedido_db(db, feito["order_id"])["items"][1]["status"] = "cancelled"
    fechar(db, feito["order_id"])
    assert saldo(token) == 15  # 15,10


def test_pedido_creditado_e_depois_cancelado_estorna_uma_vez(db):
    ligar()
    token = conta(db)
    _, feito = pedir(("p-davi", 1))
    fechar(db, feito["order_id"])
    assert saldo(token) == 39
    fechar(db, feito["order_id"], "cancelled")
    juntos(*(fidelidade._varrer_conta(FONE) for _ in range(4)))
    assert saldo(token) == 0


# ---------- troca ----------

def test_troca_vira_item_normal_do_pedido(db):
    ligar()
    token = conta(db, saldo=130)
    r = recompensa("p-davi", 120, 20)
    s, body = pedir(("p-coca", 1), token=token, recompensa_id=r["id"])
    assert s == 200, body
    assert (body["pontos_usados"], body["subtotal"], body["total"]) == (120, 27.55, 32.65)
    order = pedido_db(db, body["order_id"])
    item = order["items"][1]
    assert item["promo_id"] == f"pontos:{r['id']}" and item["promo_name"] == "Troca de 120 pontos"
    assert (item["unit_price"], item["promo_price"], item["promo_original_price"]) == (20.0, 20.0, 39.9)
    assert item["sent_to_kitchen_at"] and item["status"] == "pending"
    assert order["item_promo_total"] == 19.9
    assert ficha(db)["saldo"] == 10
    certos(db)
    fechar(db, body["order_id"])
    assert saldo(token) == 37  # 10 + 27 do que foi pago


def test_cupom_nao_mexe_na_troca_do_mesmo_pedido(db):
    ligar()
    cupom()
    token = conta(db, saldo=200)
    r = recompensa("p-davi", 120, 20)
    s, body = pedir(("p-coca", 2), token=token, recompensa_id=r["id"], cupom="NATAL10")
    assert s == 200 and body["desconto_cupom"] == 1.52 and body["subtotal"] == 33.58
    certos(db)


def test_recompensa_gratis_de_item_de_balcao(db):
    ligar()
    token = conta(db, saldo=50)
    r = recompensa("p-agua", 50)
    s, body = pedir(("p-davi", 1), token=token, recompensa_id=r["id"])
    assert s == 200 and body["subtotal"] == 39.9
    agua = pedido_db(db, body["order_id"])["items"][1]
    assert agua["unit_price"] == 0 and agua["counter_item"] and agua["status"] == "delivered"
    certos(db)


def test_troca_recusada_nao_gasta_nada(db):
    ligar()
    cupom()
    token = conta(db, saldo=79)
    r = recompensa()
    assert pedir(recompensa_id=r["id"])[0] == 401  # sem sessão
    assert pedir(token=token, recompensa_id=r["id"], fone=OUTRO)[0] == 400  # outro telefone
    assert pedir(token=token, recompensa_id="nao-existe")[0] == 400
    s, body = pedir(token=token, recompensa_id=r["id"], cupom="NATAL10")
    assert s == 400 and "79 pontos" in body["detail"]
    ficha(db)["saldo"] = 80
    db.products.docs[2]["site_price"] = 0.0
    assert pedir(("p-agua", 1), token=token, recompensa_id=r["id"])[0] == 400  # nenhum item pago
    db.products.docs[1]["is_available"] = False
    assert pedir(token=token, recompensa_id=r["id"])[0] == 400  # acabou
    assert ficha(db)["saldo"] == 80 and db.pontos_lancamentos.docs == [] and db.cupons_usos.docs == []
    assert len(db.orders.docs) == 1


def test_duas_trocas_ao_mesmo_tempo_com_saldo_para_uma(db):
    ligar()
    cupom()
    token = conta(db, saldo=100)
    r = recompensa()
    respostas = juntos(*(pedir_async(token=token, recompensa_id=r["id"]) for _ in range(2)))
    assert sum(isinstance(x, dict) for x in respostas) == 1
    assert [x.status_code for x in respostas if isinstance(x, HTTPException)] == [409]
    assert ficha(db)["saldo"] == 20 and len(db.orders.docs) == 2  # o da conta e um da troca
    assert [x["tipo"] for x in db.pontos_lancamentos.docs] == ["troca"]


@pytest.mark.parametrize("onde", ["orders", "numero"])
def test_falha_ao_gravar_devolve_pontos_e_cupom(db, monkeypatch, onde):
    ligar()
    cupom(limite_total=1)
    token = conta(db, saldo=100)
    r = recompensa()

    async def falha(*a, **k):
        raise RuntimeError("banco caiu")
    with monkeypatch.context() as m:
        if onde == "orders":
            m.setattr(db.orders, "insert_one", falha)
        else:
            m.setattr(server.order_numbers, "assign", falha)
        with pytest.raises(RuntimeError):
            pedir(token=token, recompensa_id=r["id"], cupom="NATAL10")
    assert ficha(db)["saldo"] == 100 and db.cupons_usos.docs == [] and db.cupons.docs[0]["usos"] == 0
    asyncio.run(fidelidade.varrer_tudo())
    assert saldo(token) == 100
    s, body = pedir(token=token, recompensa_id=r["id"], cupom="NATAL10")
    assert s == 200 and saldo(token) == 20


def test_erro_na_volta_com_pedido_gravado_nao_devolve(db, monkeypatch):
    ligar()
    token = conta(db, saldo=100)
    r = recompensa()
    gravar = db.orders.insert_one

    async def grava_e_falha(doc, **k):
        await gravar(doc)
        raise RuntimeError("a rede caiu na resposta")
    monkeypatch.setattr(db.orders, "insert_one", grava_e_falha)
    with pytest.raises(RuntimeError):
        pedir(token=token, recompensa_id=r["id"])
    assert ficha(db)["saldo"] == 20 and len(db.orders.docs) == 2


def test_servidor_caiu_antes_de_gravar_a_varredura_devolve(db, monkeypatch):
    ligar()
    cupom()
    token = conta(db, saldo=100)
    ben = {"telefone": FONE, "desconto": 1, "pontos_por_real": 1, "cupom": dict(db.cupons.docs[0]),
           "recompensa": {"id": "r", "pontos": 80, "dinheiro": 0, "nome": "Coca"}}
    asyncio.run(fidelidade.reservar(ben, {"id": "sumiu", "order_code": "EM-9"}))
    assert saldo(token) == 20 and len(db.cupons_usos.docs) == 1  # pode estar sendo gravado agora
    agora = datetime.now(timezone.utc)
    monkeypatch.setattr(fidelidade, "_agora", lambda: agora + timedelta(minutes=11))
    asyncio.run(fidelidade.varrer_tudo())
    assert ficha(db)["saldo"] == 100 and db.cupons_usos.docs == [] and db.cupons.docs[0]["usos"] == 0


def test_cancelamento_devolve_uma_vez(db):
    ligar()
    token = conta(db, saldo=100)
    r = recompensa()
    _, feito = pedir(token=token, recompensa_id=r["id"])
    assert saldo(token) == 20
    assert cancelar(feito["order_id"])[0] == 200
    juntos(*(fidelidade._varrer_conta(FONE) for _ in range(6)), *(fidelidade.varrer_tudo() for _ in range(2)))
    assert saldo(token) == 100
    assert sorted(x["tipo"] for x in db.pontos_lancamentos.docs) == ["devolucao", "troca"]


def test_cancelar_so_o_item_da_troca_devolve(db):
    ligar()
    token = conta(db, saldo=100)
    r = recompensa()
    _, feito = pedir(token=token, recompensa_id=r["id"])
    item = pedido_db(db, feito["order_id"])["items"][1]
    s, body = call("PATCH", f"/api/orders/{feito['order_id']}/item/{item['id']}/cancel", token_for("adm"),
                   {"reason": "acabou", "quantity": 1})
    assert s == 200, body
    certos(db)
    assert saldo(token) == 100 and saldo(token) == 100


def test_totais_certos_depois_de_cancelar_um_item(db):
    ligar()
    cupom(percentual=15)
    token = conta(db, saldo=200)
    r = recompensa("p-davi", 120, 20)
    _, feito = pedir(("p-coca", 3), ("p-samuel", 1, {"choices": {"g": ["bacon"]}}), token=token,
                     recompensa_id=r["id"], cupom="NATAL10")
    certos(db)
    order = pedido_db(db, feito["order_id"])
    order["items"][0]["status"] = "cancelled"
    # 35,55 - 15% (5,33) = 30,22; + 20 da troca + 5,10 de entrega
    t = billing.totals(order)
    assert (t["subtotal"], t["total"], t["item_promo_total"], t["service_fee"]) == (50.22, 55.32, 25.23, 0)


# ---------- vitrine e Gestor ----------

def test_vitrine_so_com_o_que_pode_sair(db):
    ligar()
    cupom()
    cupom(codigo="VELHO", inicio="2026-01-01", fim="2026-01-02")
    recompensa("p-davi", 120, 20)
    coca = recompensa()
    recompensa("p-agua", 50, ativo=False)
    _, body = publico("GET", "fidelidade")
    assert body["cupons"] == [{"codigo": "NATAL10", "titulo": "10% no site", "percentual": 10, "minimo": 0,
                               "fim": "2026-12-31"}]
    assert [r["pontos"] for r in body["recompensas"]] == [80, 120]
    assert body["recompensas"][1] == {"id": body["recompensas"][1]["id"], "nome": "O Rei Davi", "pontos": 120,
                                      "image_url": "https://exemplo/davi.webp", "dinheiro": 20.0, "preco": 39.9}
    db.products.docs[1]["site_visible"] = False
    assert [r["pontos"] for r in publico("GET", "fidelidade")[1]["recompensas"]] == [120]
    linha = next(r for r in gestor("GET", "recompensas")[1] if r["id"] == coca["id"])
    assert "loja online" in linha["problema"]


@pytest.mark.parametrize("extra", [
    {"codigo": "AB"}, {"codigo": "NATAL 10"}, {"codigo": "NATÃO"}, {"codigo": "A" * 21}, {"titulo": ""},
    {"percentual": 0}, {"percentual": 91}, {"percentual": 10.5}, {"percentual": True}, {"minimo": -1},
    {"inicio": "25/12/2026"}, {"fim": "2026-12-24"}, {"limite_total": 0}, {"ativo": "sim"}])
def test_cupom_invalido(db, extra):
    s, body = gestor("POST", "cupons", {"codigo": "NATAL10", "titulo": "T", "percentual": 10, "inicio": "2026-12-25",
                                        "fim": "2026-12-31", **extra})
    assert s == 400 and isinstance(body["detail"], str)


def test_codigo_unico_e_usos_nao_vem_da_tela(db):
    c = cupom()
    assert gestor("POST", "cupons", {**c, "codigo": "Natal10"})[0] == 409
    s, body = gestor("PUT", f"cupons/{c['id']}", {"percentual": 20, "usos": 99, "id": "outro"})
    assert s == 200 and (body["percentual"], body["usos"], body["id"]) == (20, 0, c["id"])


@pytest.mark.parametrize("extra", [
    {"pontos": 9}, {"pontos": 501}, {"dinheiro": -1}, {"dinheiro": 7.55}, {"product_id": "x"},
    {"product_id": "p-elias", "pontos": 350}])
def test_recompensa_invalida(db, extra):
    assert gestor("POST", "recompensas", {"product_id": "p-coca", "pontos": 80, "dinheiro": 0, "ativo": True,
                                          **extra})[0] == 400


def test_exemplos_inativos_e_sem_repetir(db):
    s, body = gestor("POST", "exemplos")
    assert s == 200
    assert [(c["nome"], c["pontos"]) for c in body["criadas"]] == [
        ("Água", 50), ("Coca-Cola 350ml", 80), ("O Rei Davi", 250), ("Elias", 350), ("O Rei Davi", 500)]
    assert [i["nome"] for i in body["ignoradas"]] == ["Batata individual", "Amós"]
    assert not any(r["ativo"] for r in db.pontos_recompensas.docs)
    assert gestor("POST", "exemplos")[1]["criadas"] == [] and len(db.pontos_recompensas.docs) == 5


def test_nao_liga_sem_os_indices_unicos(db, monkeypatch):
    async def falha(*a, **k):
        raise RuntimeError("sem permissão")
    monkeypatch.setattr(db.pontos_lancamentos, "create_index", falha)
    assert gestor("PUT", "config", {"pontos_ativo": True})[0] == 503
    assert gestor("GET", "config")[1] == {"cupons_ativo": False, "pontos_ativo": False, "pontos_por_real": 1}


def test_contas_no_gestor_sem_pin(db):
    ligar()
    conta(db, saldo=12)
    s, body = gestor("GET", "contas?telefone=(16)%2099999-0000")
    assert s == 200 and body["contas"][0]["telefone"] == FONE and body["contas"][0]["saldo"] == 12
    assert "pin_hash" not in str(body)
    assert gestor("GET", f"contas?telefone={OUTRO}") == (200, {"contas": []})


@pytest.mark.parametrize("metodo,rota", [
    ("GET", "config"), ("PUT", "config"), ("GET", "cupons"), ("POST", "cupons"), ("PUT", "cupons/x"),
    ("GET", "recompensas"), ("POST", "recompensas"), ("PUT", "recompensas/x"), ("POST", "exemplos"),
    ("GET", "contas?telefone=16999990000"), ("POST", "contas/16999990000/zerar-pin")])
def test_gestor_so_com_cardapio(db, metodo, rota):
    # Cupons e pontos ficam no Cardápio, como as Promoções (decisão de 27/12/2026): o gerente abre.
    db.users.docs.append({"id": "ger2", "name": "Sem cardápio", "email": "g2@x", "role": "admin", "is_active": True,
                          "retirados": ["cardapio"]})
    assert call(metodo, f"/api/fidelidade/{rota}")[0] in (401, 403)
    assert call(metodo, f"/api/fidelidade/{rota}", token_for("cx"))[0] == 403
    assert call(metodo, f"/api/fidelidade/{rota}", token_for("ger2"))[0] == 403
    assert call(metodo, f"/api/fidelidade/{rota}", token_for("ger"), {})[0] != 403
