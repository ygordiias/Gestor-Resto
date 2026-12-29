"""Bot: preço de um lanche, cupons, endereço, vegano, entrega por bairro e nomes com subtítulo.

Os nomes, a descrição e os bairros são escritos como no Gestor (com subtítulo, sem acento).
Teste OFFLINE (banco falso em memória). Rodar: cd backend && python -m pytest tests/test_bot_melhorias.py
"""
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for
from bot import bairros, cerebro, nomes, rotas

ADMIN = {"id": "u-admin", "name": "Admin Bia", "email": "admin@x", "role": "superadmin", "is_active": True}
CARDAPIO = "https://emausburguer.com.br/cardapio"
JOSUE = ("Feito para quem gosta de lanche de respeito. São 2 hambúrgueres bovinos de 100g, cobertos com cheddar derretido e "
         "cebola caramelizada, trazendo uma mistura intensa entre sabor e suavidade. Alface, tomate e nosso molho especial.")


def lanche(i, nome, preco, descricao="", **extra):
    return {"id": i, "name": nome, "price": preco, "description": descricao, "type": "food", "category_id": "c-hamb",
            "is_available": True, **extra}


PRODUTOS = [
    lanche("josue", "Josue - O Conquistador Corajoso", 50.0, JOSUE, site_price=56.9),
    lanche("daniel", "Daniel - O Escolhido da Fe", 46.9),
    lanche("sansao", "Sansao - A Forca Bruta", 59.9, "Um verdadeiro gigante!"),
    lanche("rei", "Salomao - O Rei do Sabor", 52.9), lanche("principe", "Salomao - O Principe do Sabor", 56.9),
    lanche("davi", "O Rei Davi", 41.9), lanche("abraao", 'Abraão: O "pai da fé', 46.9),
    lanche("pedro", "Pedro Impetuoso", 69.9), lanche("moises", "Moises - O Libertador", 49.9),
    lanche("noe", "NOÉ - Vegano", 47.9, "Hambúrguer vegano artesanal feito com grão-de-bico e shimeji."),
    lanche("amos", "Amós", 27.9), lanche("combo", "Combo Amós", 49.5, "1 Amós + batata + refrigerante"),
    lanche("jonas", "Jonas", 74.9, "Hambúrguer de salmão grelhado."),
]
BAIRROS = [{"id": str(i), "name": n, "fee": f, "is_active": a} for i, (n, f, a) in enumerate([
    ("Centro", 8.5, True), ("Jardim Paulista", 9.0, True), ("Vila Nery", 8.0, True), ("Parque Fehr", 10.0, True),
    ("Cidade Aracy", 15.0, True), ("Vila Boa Vista", 11.0, True), ("Vila Boa Vista II", 12.0, True),
    ("Arnon de Mello (São Carlos V)", 13.0, True), ("Chácara Paraíso", 8.5, True), ("Jardim Paraíso", 9.5, True),
    ("Parque Santa Felícia Jardim", 9.75, True), ("Jardim São Carlos", 8.5, True), ("Vila Laura", 7.0, True), ("Jardim Fechado", 5.0, False)])]
HOJE = datetime.now(timezone(timedelta(hours=-3))).date()


def cupom(codigo, percentual, minimo=0.0, ativo=True, inicio=-5, fim=30, **extra):
    return {"id": codigo, "codigo": codigo, "titulo": "título", "percentual": percentual, "minimo": minimo, "ativo": ativo,
            "inicio": (HOJE + timedelta(days=inicio)).isoformat(), "fim": (HOJE + timedelta(days=fim)).isoformat(),
            "limite_total": None, "usos": 0, **extra}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs.append(dict(ADMIN))
    fake.categories.docs.append({"id": "c-hamb", "name": "Hambúrgueres", "type": "food"})
    fake.products.docs += [dict(p) for p in PRODUTOS]
    fake.delivery_zones.docs += [dict(b) for b in BAIRROS]
    fake.settings.docs += [{"_id": "public_config", "address": "AV SÃO CARLOS, 2948"}, {"_id": "fidelidade", "cupons_ativo": True}]
    fake.cupons.docs += [
        cupom("BEMVINDO15", 15, 50.0), cupom("VOLTE5", 12.5, fim=10), cupom("DESLIGADO", 90, ativo=False),
        cupom("VENCIDO", 80, fim=-1), cupom("FUTURO", 70, inicio=2), cupom("ESGOTADO", 60, limite_total=3, usos=3)]
    monkeypatch.setattr(server, "db", fake)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return fake


def perguntar(mensagem):
    status, r = call("POST", "/api/bot/conversar", token_for(ADMIN["id"]), {"mensagem": mensagem})
    assert status == 200
    return r


# ------------------------------------------------------------------ 1. preço de um lanche
@pytest.mark.parametrize("mensagem", ["quanto custa o Josué?", "QUANTO É O JOSUE", "qual o preço do josué?", "valor do Josue"])
def test_preco_responde_so_o_lanche_citado(db, mensagem):
    r = perguntar(mensagem)
    assert r["intencao"] == "preco" and r["lanche"] == "Josue - O Conquistador Corajoso"
    assert "R$ 56,90" in r["texto"]  # o preço do site (o do salão é 50,00)
    assert "São 2 hambúrgueres bovinos" in r["texto"] and "molho especial" not in r["texto"]  # descrição curta
    assert r["texto"].endswith(CARDAPIO)
    assert "Jonas" not in r["texto"] and "Nossos lanches" not in r["texto"]


def test_preco_com_promocao_do_site_valendo_agora(db):
    db.promotions.docs.append({
        "id": "p1", "name": "Semana do Josué", "is_active": True, "channels": ["cardapio"], "discount_type": "percent",
        "discount_value": 10, "start_date": "2020-01-01", "end_date": "2099-12-31", "product_ids": ["josue"], "category_ids": [], "scope": "products"})
    esperado = rotas.promotions.best_for(db.promotions.docs, {**PRODUTOS[0]}, 5690, "cardapio", rotas.promotions.now_local())
    assert esperado and esperado[1] == 5121
    assert "R$ 51,21" in perguntar("quanto custa o josué?")["texto"]


def test_preco_de_salomao_traz_os_dois_e_combo_nao_traz_o_lanche(db):
    texto = perguntar("quanto custa o salomão?")["texto"]
    assert "R$ 52,90" in texto and "R$ 56,90" in texto and "Josue" not in texto
    assert "R$ 56,90" not in perguntar("quanto custa o salomão rei?")["texto"]
    texto = perguntar("quanto custa o combo amós?")["texto"]
    assert "R$ 49,50" in texto and "R$ 27,90" not in texto
    assert "R$ 27,90" in perguntar("quanto custa o amós?")["texto"]


def test_preco_de_lanche_indisponivel_e_cardapio_inteiro_so_sem_lanche(db):
    db.products.docs[0]["is_available"] = False
    texto = perguntar("quanto custa o josué?")["texto"]
    assert "indisponível hoje" in texto and "R$" not in texto
    assert perguntar("quais os preços?")["intencao"] == "cardapio"


def test_nome_repetido_vale_o_lanche_que_aparece_no_site(db):
    db.products.docs.insert(0, lanche("josue-salao", "Josué", 10.0, site_visible=False))
    assert "R$ 56,90" in perguntar("quanto custa o josué?")["texto"]


def test_descricao_curta_corta_em_pausa_ou_palavra():
    assert cerebro._curta("Pão, carne e queijo.") == "Pão, carne e queijo."
    assert cerebro._curta(None) == ""
    curta = cerebro._curta("palavra " * 60)
    assert len(curta) <= 181 and curta.endswith("palavra…")


# ------------------------------------------------------------------ 2. cupons
@pytest.mark.parametrize("mensagem", ["tem cupom?", "vocês têm cupons?", "tem algum desconto?", "tem promoção?"])
def test_cupons_ativos_vem_do_banco(db, mensagem):
    r = perguntar(mensagem)
    fim = HOJE + timedelta(days=30)
    assert r["intencao"] == "cupons"
    assert f"*BEMVINDO15*: 15% de desconto a partir de R$ 50,00, até {fim:%d/%m/%Y}" in r["texto"]
    assert "*VOLTE5*: 12,5% de desconto, sem pedido mínimo" in r["texto"]
    for fora in ("DESLIGADO", "VENCIDO", "FUTURO", "ESGOTADO"):
        assert fora not in r["texto"]


def test_cupons_sao_os_mesmos_do_site(db):
    _, site = call("GET", "/api/public/fidelidade")
    assert [c["codigo"] for c in site["cupons"]] == ["VOLTE5", "BEMVINDO15"]
    texto = perguntar("tem cupom?")["texto"]
    assert texto.index("VOLTE5") < texto.index("BEMVINDO15")


def test_sem_cupom_ou_com_os_cupons_desligados_nao_inventa(db):
    db.settings.docs[1]["cupons_ativo"] = False
    r = perguntar("tem cupom?")
    assert r["intencao"] == "cupons" and "não temos cupom ativo" in r["texto"] and "%" not in r["texto"]


def test_problema_com_cupom_vai_para_a_equipe(db):
    assert perguntar("meu cupom não funcionou")["encaminhar_humano"] is True


# ------------------------------------------------------------------ 3. endereço
@pytest.mark.parametrize("mensagem", ["qual o endereço?", "onde fica?", "onde vocês ficam?", "qual a localização?", "como chego aí?"])
def test_endereco_da_configuracao_com_mapa(db, mensagem):
    r = perguntar(mensagem)
    assert r["intencao"] == "endereco" and "AV SÃO CARLOS, 2948" in r["texto"]
    link = r["texto"].split("Google Maps: ")[1]
    assert link.startswith("https://www.google.com/maps/search/?api=1&query=")
    assert parse_qs(urlsplit(link).query)["query"] == ["AV SÃO CARLOS, 2948, São Carlos - SP"]


def test_endereco_e_o_mesmo_do_site_e_vazio_nao_inventa(db):
    _, config = call("GET", "/api/public/config")
    assert config["address"] in perguntar("qual o endereço?")["texto"]
    db.settings.docs[0]["address"] = " "
    texto = perguntar("qual o endereço?")["texto"]
    assert "Vou confirmar o endereço" in texto and "maps" not in texto


def test_endereco_do_cliente_nao_e_o_da_loja(db):
    assert perguntar("quero mudar o endereço da entrega")["intencao"] != "endereco"


# ------------------------------------------------------------------ 4. vegano
@pytest.mark.parametrize("mensagem", ["tem opção vegana?", "sou vegetariano, o que tem?", "tem lanche sem carne?", "o noé é vegano?"])
def test_vegano_indica_o_noe(db, mensagem):
    r = perguntar(mensagem)
    assert r["intencao"] == "vegano" and r["lanche"] == "NOÉ - Vegano"
    assert "R$ 47,90" in r["texto"] and "grão-de-bico" in r["texto"] and CARDAPIO in r["texto"]
    assert "Jonas" not in r["texto"] and "não está marcado" not in r["texto"]


def test_lanche_comum_nao_vira_vegano_e_sem_opcao_nao_inventa(db):
    texto = perguntar("o jonas é vegano?")["texto"]
    assert "O Jonas não está marcado como vegano no cardápio" in texto and "NOÉ - Vegano" in texto
    noe = next(p for p in db.products.docs if p["id"] == "noe")
    noe["is_available"] = False
    assert "indisponível hoje" in perguntar("tem opção vegana?")["texto"]
    noe["deleted"] = True
    assert "Vou confirmar com a equipe" in perguntar("tem opção vegana?")["texto"]


# ------------------------------------------------------------------ 5. entrega por bairro
@pytest.mark.parametrize("mensagem,bairro,taxa", [
    ("entregam no Jardim Paulista?", "Jardim Paulista", "9,00"), ("entregam no jd. paulista", "Jardim Paulista", "9,00"),
    ("entrega na Vl. Nery hoje?", "Vila Nery", "8,00"), ("vocês entregam no pq fehr?", "Parque Fehr", "10,00"),
    ("qual a taxa pro centro?", "Centro", "8,50"), ("moro no nery, vocês entregam?", "Vila Nery", "8,00"),
    ("entregam na vila boa vista 2?", "Vila Boa Vista II", "12,00"), ("entregam no arnon de mello?", "Arnon de Mello", "13,00"),
    ("entregam na cidade araci?", "Cidade Aracy", "15,00"), ("quero um jonas, entrega na vila nery?", "Vila Nery", "8,00"),
])
def test_entrega_no_bairro_responde_sim_e_a_taxa(db, mensagem, bairro, taxa):
    r = perguntar(mensagem)
    assert r["intencao"] == "entrega"
    assert r["texto"].startswith(f"Sim, entregamos! {bairro}") and f"taxa de R$ {taxa}" in r["texto"]


@pytest.mark.parametrize("mensagem,lugar", [
    ("entregam em Ibaté?", "Ibaté"), ("vocês entregam no jardim xis hoje?", "Jardim Xis"),
    ("entregam no jardim fechado?", "Jardim Fechado"),  # cadastrado, mas inativo
])
def test_bairro_fora_da_lista_ainda_nao_entregamos(db, mensagem, lugar):
    r = perguntar(mensagem)
    assert r["intencao"] == "entrega" and f"Ainda não entregamos em {lugar}" in r["texto"] and "R$" not in r["texto"]


def test_nome_parecido_ou_de_varios_bairros_pergunta_em_vez_de_afirmar(db):
    texto = perguntar("entregam no paraíso?")["texto"]
    assert "Chácara Paraíso: taxa de R$ 8,50" in texto and "Jardim Paraíso: taxa de R$ 9,50" in texto
    assert perguntar("entregam no santa felícia?")["texto"].startswith("Seria Parque Santa Felícia Jardim?")
    for mensagem in ("entregam na vila paulista?", "entregam na cidade aracy 2?"):
        texto = perguntar(mensagem)["texto"]
        assert texto.startswith("Seria ") and "Sim, entregamos" not in texto


def test_entrega_sem_bairro_desligada_e_pedido_minimo(db):
    for mensagem in ("quanto é a taxa de entrega?", "entregam em São Carlos?"):  # a cidade, não o Jardim São Carlos
        assert "Me diga qual é o seu" in perguntar(mensagem)["texto"]
    db.settings.docs.append({"_id": "delivery", "enabled": True, "min_order": 30.0})
    assert "pedido mínimo é R$ 30,00" in perguntar("entregam no centro?")["texto"]
    db.settings.docs[-1]["enabled"] = False
    texto = perguntar("entregam no centro?")["texto"]
    assert "não estamos fazendo entrega" in texto and "Sim" not in texto


def test_frases_que_nao_sao_sobre_bairro(db):
    assert perguntar("quero pedir um delivery")["intencao"] == "pedido"
    assert perguntar("posso pagar na entrega no cartão?")["intencao"] == "pagamento"
    assert perguntar("cadê meu pedido? já saiu para entrega no centro?")["intencao"] == "status_pedido"
    assert bairros.achar("meu nome é Laura, vocês entregam?", BAIRROS) == []  # Vila Laura


# ------------------------------------------------------------------ 6. nomes com subtítulo
@pytest.mark.parametrize("cadastro,referencia", [
    ("Sansao - A Forca Bruta", "Sansão"), ("Moises - O Libertador", "Moisés"), ('Abraão: O "pai da fé', "Abraão"),
    ("NOÉ - Vegano", "Noé"), ("Elias – O Profeta Flamejante", "Elias"), ("Salomao - O Rei do Sabor", "Salomão Rei"),
    ("Salomao - O Principe do Sabor", "Salomão Príncipe"), ("O Rei Davi", "Davi"), ("Pedro Impetuoso", "Pedro"),
])
def test_referencia_pelo_nome_principal(cadastro, referencia):
    assert nomes.referencia_de(cadastro)["nome"] == referencia


@pytest.mark.parametrize("cadastro", [
    "Josue - O Conquistador Corajoso", "Daniel - O Escolhido da Fe", "Combo Amós", "Bauru especial de frango", "Salomao",
    "Coragem - A Rainha Ester",
])
def test_sem_entrada_na_lista_continua_sem_referencia(cadastro):
    assert nomes.referencia_de(cadastro) is None


def test_josue_e_o_mesmo_nome_com_ou_sem_acento_e_subtitulo():
    assert nomes.nomes_iguais("Josue - O Conquistador Corajoso", "Josué")
    assert nomes.nome_base("Bela Vista São-Carlense") == "bela vista sao carlense"  # hífen no meio não separa


def test_quadro_so_lista_quem_nao_esta_no_json(db):
    _, r = call("GET", "/api/bot/status", token_for(ADMIN["id"]))
    assert r["lanches_sem_referencia"] == ["Combo Amós", "Daniel - O Escolhido da Fe", "Josue - O Conquistador Corajoso"]


def test_origem_do_nome_nao_inventa(db):
    assert "1 Samuel 17" in perguntar("por que chama O Rei Davi?")["texto"]
    assert "Juízes 13–16" in perguntar("quem foi sansão?")["texto"]
    texto = perguntar("por que chama Josué?")["texto"]
    assert "Ainda não tenho a história do nome" in texto and "Bíblia" not in texto


# ------------------------------------------------------------------ WhatsApp segue desligado
def test_whatsapp_continua_desligado_por_padrao(monkeypatch):
    from whatsapp import meta
    monkeypatch.delenv("WHATSAPP_BOT_ENABLED", raising=False)
    assert meta.ligado() is False
