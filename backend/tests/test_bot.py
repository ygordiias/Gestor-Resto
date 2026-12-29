"""Fase 5: atendente virtual do EMAÚS (backend/bot).

- Origem do nome do lanche SEMPRE pelo referencias_cardapio.json (regra fixa).
- As 8 perguntas do dono para Jonas, Sansão, Noé e Keto; "o X é de quê?" é
  pergunta de ingrediente e não pode virar resposta de origem do nome.
- Nomes sem acento, minúsculos, com erro leve e com parênteses.
- Preço, ingredientes e horário vêm do banco; nunca inventar.
- Rotas só admin; lanches do cardápio sem referência aparecem no status.
Teste OFFLINE (banco falso em memória, sem servidor, sem rede e sem IA).
Rodar: cd backend && python -m pytest tests/test_bot.py
"""
import json
import logging
import re
from datetime import datetime, timedelta, timezone

import pytest

from _fake_mongo import FakeDB
from _offline_app import call, server, token_for
from bot import cerebro, ia, nomes

# PR 3: Configurações, entrega, bot e cadastro de mesas são do superadmin.
ADMIN = {"id": "u-admin", "name": "Admin Bia", "email": "admin@x", "role": "superadmin", "is_active": True}
CAIXA = {"id": "u-caixa", "name": "Caixa Ana", "email": "caixa@x", "role": "cashier", "is_active": True}

CATEGORIAS = [
    {"id": "c-hamb", "name": "Hambúrgueres", "type": "food"},
    {"id": "c-esp", "name": "Especiais", "type": "food"},
    {"id": "c-beb", "name": "Bebidas", "type": "drink"},
    {"id": "c-porc", "name": "Porções", "type": "food"},
]
PRODUTOS = [
    {"id": "p-jonas", "name": "Jonas", "description": "pão brioche, blend 160 g, cheddar e bacon", "price": 34.9,
     "type": "food", "category_id": "c-hamb", "is_available": True},
    {"id": "p-sansao", "name": "Sansão", "description": "dois blends de 160 g, cheddar e cebola caramelizada",
     "price": 42.0, "type": "food", "category_id": "c-hamb", "is_available": True},
    {"id": "p-noe", "name": "Noé (vegano)", "description": "hambúrguer de grão-de-bico e maionese verde", "price": 36.0,
     "type": "food", "category_id": "c-esp", "is_available": True},
    {"id": "p-keto", "name": "Keto", "description": "blend 160 g no pão de folhas", "price": 38.0,
     "type": "food", "category_id": "c-esp", "is_available": True},
    {"id": "p-mateus", "name": "Mateus (tilápia)", "description": "", "price": 39.0,
     "type": "food", "category_id": "c-esp", "is_available": True},
    {"id": "p-elias", "name": "Elias", "description": "blend com pimenta", "price": 35.0,
     "type": "food", "category_id": "c-hamb", "is_available": False},
    {"id": "p-zaqueu", "name": "Zaqueu", "description": "blend 120 g", "price": 29.0,
     "type": "food", "category_id": "c-hamb", "is_available": True},
    {"id": "p-suco", "name": "Suco de laranja", "price": 9.0, "type": "drink", "category_id": "c-beb"},
    {"id": "p-batata", "name": "Batata frita", "price": 18.0, "type": "food", "category_id": "c-porc"},
]

REFERENCIA = {"Jonas": "Jonas 1–3", "Sansão": "Juízes 13–16", "Noé": "Gênesis 6–9"}

PERGUNTAS_ORIGEM = [
    "por que o lanche chama {n}?",
    "pq chama {n}",
    "de onde vem o nome {n}?",
    "quem foi {n}?",
    "o que significa o {n} do cardápio?",
    "esse nome {n} é da bíblia?",
    "me explica o nome do lanche {n}",
]
PERGUNTA_INGREDIENTE = "o {n} é de quê?"


def contexto(**extra):
    base = dict(produtos=[dict(p) for p in PRODUTOS], categorias_lanche={"c-hamb", "c-esp"},
                horario="18:00 - 23:00", aberto=True, link_loja="https://emaus.exemplo/cardapio")
    base.update(extra)
    return cerebro.Contexto(**base)


def primeira_frase(texto):
    return re.split(r"(?<=[.!?])\s", texto, maxsplit=1)[0]


def perguntar(mensagem, **kw):
    return cerebro.responder(mensagem, kw.pop("ctx", None) or contexto(), **kw)


# ------------------------------------------------------------------ arquivos
def test_json_tem_uma_entrada_por_lanche_da_lista_fixa():
    refs = nomes.referencias()
    assert [r["nome"] for r in refs] == nomes.LANCHES, "lanche da lista fixa sem entrada no JSON (ou fora de ordem)"
    for r in refs:
        assert set(r) >= {"nome", "origem_do_nome", "referencia", "resumo", "gancho", "revisado"}
        assert r["resumo"] and r["gancho"]
        assert r["revisado"] is False or r["revisado"] is True
    keto = nomes.referencia_de("Keto")
    assert keto["referencia"] is None and keto["origem_do_nome"] is None
    assert all(r["referencia"] and r["origem_do_nome"] for r in refs if r["nome"] != "Keto")


def test_persona_existe_com_as_regras_principais():
    persona = (nomes.PASTA / "persona_emaus.md").read_text(encoding="utf-8")
    for trecho in ("Paz do Senhor", "Nunca inventar", "Nunca pedir dados de cartão", "0% álcool",
                   "Batata de bonificação só em pedidos diretos"):
        assert trecho in persona


# ------------------------------------------------------------------ origem do nome (as 32 perguntas)
@pytest.mark.parametrize("nome", ["Jonas", "Sansão", "Noé"])
@pytest.mark.parametrize("modelo", PERGUNTAS_ORIGEM)
def test_pergunta_de_origem_responde_na_primeira_frase(nome, modelo):
    r = perguntar(modelo.format(n=nome))
    frase = primeira_frase(r["texto"])
    assert r["intencao"] == "origem_nome" and r["lanche"] == nome
    assert nome in frase and REFERENCIA[nome] in frase
    assert nomes.referencia_de(nome)["resumo"].rstrip(".")[1:] in frase  # o resumo está na 1ª frase
    assert "Quer ver os ingredientes" in r["texto"]  # oferta só depois


@pytest.mark.parametrize("modelo", PERGUNTAS_ORIGEM)
def test_keto_e_low_carb_e_o_nome_nao_vem_da_biblia(modelo):
    r = perguntar(modelo.format(n="Keto"))
    frase = primeira_frase(r["texto"])
    assert r["intencao"] == "origem_nome" and r["lanche"] == "Keto"
    assert "Keto" in frase and "low carb" in frase and "não vem da Bíblia" in frase
    assert not re.search(r"\d+[–-]\d+|Gênesis|Êxodo|Juízes|Reis|Samuel", r["texto"])  # nenhuma referência inventada


@pytest.mark.parametrize("nome", ["Jonas", "Sansão", "Noé", "Keto"])
def test_o_x_e_de_que_e_pergunta_de_ingrediente(nome):
    r = perguntar(PERGUNTA_INGREDIENTE.format(n=nome))
    assert r["intencao"] == "ingredientes"
    assert "leva:" in r["texto"]
    ref = nomes.referencia_de(nome)
    assert "Bíblia" not in r["texto"] and (not ref["referencia"] or ref["referencia"] not in r["texto"])
    assert ref["resumo"].rstrip(".")[1:] not in r["texto"]


def test_ingrediente_e_preco_vem_do_banco():
    r = perguntar("o jonas é de quê?")
    assert r["texto"].startswith("O Jonas leva: pão brioche, blend 160 g, cheddar e bacon.")
    assert "R$ 34,90" in r["texto"] and "https://emaus.exemplo/cardapio" in r["texto"]
    assert perguntar("o noé (vegano) é de quê?")["lanche"] == "Noé (vegano)"
    assert "R$ 42,00" in perguntar("quanto custa o sansão?")["texto"]


def test_ingrediente_sem_descricao_e_produto_indisponivel_nao_inventam():
    assert "Vou confirmar os ingredientes do Mateus (tilápia)" in perguntar("o mateus é de quê?")["texto"]
    assert "indisponível hoje" in perguntar("o elias é de quê?")["texto"]


# ------------------------------------------------------------------ escrita do nome
@pytest.mark.parametrize("mensagem,lanche", [
    ("por que chama sansao", "Sansão"), ("POR QUE CHAMA SANSÃO?", "Sansão"), ("pq chama sanssao", "Sansão"),
    ("quem foi gideao?", "Gideão"), ("quem foi moises", "Moisés"), ("quem foi noe", "Noé"),
    ("de onde vem o nome Noé (vegano)?", "Noé"), ("quem foi matheus?", "Mateus"),
    ("por que chama salomao rei", "Salomão Rei"), ("quem foi o salomão príncipe?", "Salomão Príncipe"),
])
def test_nome_sem_acento_maiusculo_ou_com_erro_leve(mensagem, lanche):
    r = perguntar(mensagem)
    assert r["intencao"] == "origem_nome" and r["lanche"] == lanche
    assert nomes.referencia_de(lanche)["referencia"] in primeira_frase(r["texto"])


def test_so_salomao_explica_as_duas_versoes():
    r = perguntar("por que o lanche chama salomão?")
    assert r["intencao"] == "origem_nome"
    assert "1 Reis 3 e 10" in r["texto"] and "1 Reis 1–3" in r["texto"]


@pytest.mark.parametrize("mensagem", [
    "vocês vão estar abertos amanhã?", "este fim de semana tem promoção?", "quanto tempo pra estar pronto",
])
def test_palavras_parecidas_nao_viram_lanche(mensagem):
    assert perguntar(mensagem)["lanche"] is None


def test_lanche_inexistente_oferece_o_cardapio():
    r = perguntar("por que o lanche chama Barrabás?")
    assert r["intencao"] == "lanche_nao_encontrado"
    assert "Não encontrei um lanche chamado Barrabas" in r["texto"] and "cardápio" in r["texto"]


def test_lanche_do_cardapio_sem_referencia_nao_inventa_historia():
    r = perguntar("por que chama zaqueu?")
    assert r["intencao"] == "origem_nome" and r["lanche"] == "Zaqueu"
    assert "Ainda não tenho a história do nome do Zaqueu" in r["texto"]
    assert "Bíblia" not in r["texto"]


def test_referencia_nao_revisada_responde_e_avisa_no_log(caplog):
    with caplog.at_level(logging.WARNING, logger="bot"):
        r = perguntar("por que chama jonas?")
    assert "Jonas 1–3" in r["texto"]
    assert "referência ainda não revisada pelo dono: Jonas" in caplog.text


def test_referencia_revisada_nao_avisa(caplog, monkeypatch):
    refs = tuple({**r, "revisado": r["nome"] == "Jonas" or r["revisado"]} for r in nomes._arquivo_referencias())
    monkeypatch.setattr(nomes, "_arquivo_referencias", lambda: refs)
    with caplog.at_level(logging.WARNING, logger="bot"):
        perguntar("por que chama jonas?")
    assert "não revisada" not in caplog.text


# ------------------------------------------------------------------ demais regras
def test_saudacao_com_nome_e_tratamento_so_quando_informado():
    assert perguntar("oi", cliente={"nome": "Ana Souza"})["texto"].startswith("Paz do Senhor, Ana! 🙏")
    assert perguntar("oi", cliente={"nome": "Ana", "tratamento": "irma"})["texto"].startswith("Paz do Senhor, irmã Ana!")
    assert perguntar("boa noite")["texto"].startswith("Paz do Senhor! Seja bem-vindo(a) ao EMAÚS 🙏")
    assert "irm" not in perguntar("oi", cliente={"nome": "Maria"})["texto"]  # nunca adivinha pelo nome


def test_primeira_mensagem_do_dia_saudacao_vem_antes_mas_nao_na_origem_do_nome():
    r = perguntar("qual o horário?", cliente={"nome": "Ana"}, saudar=True)
    assert r["texto"].startswith("Paz do Senhor, Ana! 🙏 Nosso horário é 18:00 - 23:00.")
    r = perguntar("por que chama jonas?", cliente={"nome": "Ana"}, saudar=True)
    assert r["texto"].startswith("O lanche Jonas leva o nome do profeta Jonas (Jonas 1–3)")


def test_horario_vem_do_gestor_e_sem_horario_nao_inventa():
    assert "18:00 - 23:00" in perguntar("que horas vocês abrem?")["texto"]
    assert "fechados" in perguntar("vocês estão abertos?", ctx=contexto(aberto=False))["texto"]
    assert "Vou confirmar o horário" in perguntar("que horas abre?", ctx=contexto(horario=None))["texto"]


def test_cardapio_so_com_lanches_disponiveis_e_link():
    texto = perguntar("me manda o cardápio")["texto"]
    assert "• Jonas: R$ 34,90" in texto and "• Keto: R$ 38,00" in texto
    assert "Elias" not in texto and "Batata" not in texto and "Suco" not in texto
    assert texto.endswith("Pode pedir pelo nosso site: https://emaus.exemplo/cardapio")


def test_link_vazio_diz_peca_pelo_site_sem_link():
    texto = perguntar("quero fazer um pedido", ctx=contexto(link_loja=None))["texto"]
    assert "Pode pedir pelo nosso site." in texto and "http" not in texto


def test_recomendacao_usa_gancho_e_preco_do_banco():
    r = perguntar("qual lanche vocês recomendam?")
    assert r["intencao"] == "recomendacao" and r["lanche"] == "Sansão"
    assert "forte que nem o nome" in r["texto"] and "R$ 42,00" in r["texto"]


def test_bebidas_zero_alcool_como_diferencial():
    r = perguntar("vocês vendem cerveja?")
    assert "0% álcool" in r["texto"] and "diferencial" in r["texto"] and "Suco de laranja" in r["texto"]


def test_batata_de_bonificacao_so_em_pedido_direto():
    assert "pelo site ou pelo WhatsApp" in perguntar("a batata vem de brinde?")["texto"]


@pytest.mark.parametrize("mensagem", [
    "quero fazer uma reclamação", "preciso cancelar meu pedido", "quero reembolso",
    "tenho alergia a amendoim, posso comer o jonas?", "quero falar com um atendente",
])
def test_casos_de_atendente_humano(mensagem):
    r = perguntar(mensagem)
    assert r["intencao"] == "humano" and r["encaminhar_humano"] is True


def test_nunca_pede_nem_aceita_dados_de_cartao():
    r = perguntar("meu cartão é 4111 1111 1111 1111")
    assert r["intencao"] == "cartao" and "nunca" in r["texto"]
    assert "cvv" not in perguntar("me manda o cardápio")["texto"].lower()


def test_oracao_responde_com_carinho_e_oferece_atendente():
    r = perguntar("ore por mim, estou triste")
    assert r["intencao"] == "acolhimento" and "atendente" in r["texto"]


def test_fora_do_escopo_oferece_cardapio_ou_atendente():
    r = perguntar("qual a capital da França?")
    assert r["intencao"] == "fora_do_escopo"
    assert "cardápio" in r["texto"] and "atendente" in r["texto"]


# ------------------------------------------------------------------ IA desligada
def test_ia_desligada_sem_chave_ou_sem_interruptor(monkeypatch):
    import asyncio
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert ia.chave_configurada() is False
    assert asyncio.run(ia.responder("oi", contexto(), ativa=True)) is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "chave-de-teste")
    assert asyncio.run(ia.responder("oi", contexto(), ativa=False)) is None
    assert ia.modelo() == "claude-opus-5-5"


# ------------------------------------------------------------------ rotas
@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA)]
    fake.categories.docs += [dict(c) for c in CATEGORIAS]
    fake.products.docs += [dict(p) for p in PRODUTOS]
    fake.settings.docs.append({"_id": "public_config", "hours": "18:00 - 23:00", "open": True})
    monkeypatch.setattr(server, "db", fake)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return fake


def admin(method, path, body=None):
    return call(method, path, token_for(ADMIN["id"]), body)


def test_rotas_so_admin(db):
    tok = token_for(CAIXA["id"])
    assert call("POST", "/api/bot/conversar", tok, {"mensagem": "oi"})[0] == 403
    assert call("GET", "/api/bot/status", tok)[0] == 403
    assert call("GET", "/api/bot/config", tok)[0] == 403
    assert call("PUT", "/api/bot/config", tok, {"categorias_lanche": []})[0] == 403


def test_config_padrao_marca_hamburgueres_e_especiais(db):
    status, data = admin("GET", "/api/bot/config")
    assert status == 200
    assert set(data["categorias_lanche"]) == {"c-hamb", "c-esp"} and data["padrao"] is True
    assert data["link_loja"] is None and data["ia_ativa"] is False
    assert data["ia"] == {"chave_configurada": False, "modelo": "claude-opus-5-5"}


def test_salvar_config_valida_link_e_categorias(db):
    assert admin("PUT", "/api/bot/config", {"link_loja": "emaus.com", "categorias_lanche": []})[0] == 422
    assert admin("PUT", "/api/bot/config", {"categorias_lanche": ["nao-existe"]})[0] == 422
    status, data = admin("PUT", "/api/bot/config", {"link_loja": " https://emaus.exemplo/loja ",
                                                     "categorias_lanche": ["c-hamb"], "ia_ativa": True})
    assert status == 200
    assert data["link_loja"] == "https://emaus.exemplo/loja" and data["categorias_lanche"] == ["c-hamb"]
    assert data["padrao"] is False and data["ia_ativa"] is True


def test_status_lista_lanches_sem_referencia_e_nao_revisadas(db, caplog):
    with caplog.at_level(logging.WARNING, logger="bot"):
        status, data = admin("GET", "/api/bot/status")
    assert status == 200
    assert data["lanches_sem_referencia"] == ["Zaqueu"]          # porções e bebidas não contam
    assert "Jonas" not in data["referencias_fora_do_cardapio"]
    assert "Davi" in data["referencias_fora_do_cardapio"]
    assert len(data["referencias_nao_revisadas"]) == 17
    assert "sem referência no bot: Zaqueu" in caplog.text


def test_conversar_usa_banco_saudacao_uma_vez_por_dia_e_guarda_sem_dados_pessoais(db):
    body = {"mensagem": "qual o horário?", "nome": "Ana", "telefone": "(16) 99999-0000"}
    status, r1 = admin("POST", "/api/bot/conversar", body)
    assert status == 200 and r1["texto"].startswith("Paz do Senhor, Ana! 🙏 Nosso horário é 18:00 - 23:00.")
    assert r1["ia"] is False
    _, r2 = admin("POST", "/api/bot/conversar", body)
    assert r2["texto"].startswith("Nosso horário")  # mesma pessoa, mesmo dia: não saúda de novo
    salvo = json.dumps(db.bot_conversas.docs + db.bot_sessoes.docs, default=str)
    assert "16999990000" not in salvo and "99999-0000" not in salvo
    assert "Ana" not in salvo.replace("Admin Bia", "").replace("Caixa Ana", "")
    assert "Paz do Senhor, {nome}!" in db.bot_conversas.docs[0]["resposta"]
    _, r3 = admin("POST", "/api/bot/conversar", {"mensagem": "pq chama jonas"})
    assert r3["intencao"] == "origem_nome" and "Jonas 1–3" in r3["texto"]


# ------------------------------------------------------------------ exclusão lógica (PR #18)
EXCLUIDOS = {"p-jonas", "p-sansao", "p-zaqueu", "p-suco"}  # com referência, a recomendada, sem referência, bebida
PERGUNTAS_EXCLUIDO = [
    "me manda o cardápio", "quais lanches vocês têm?", "o que você recomenda?", "qual o mais pedido?",
    "quais bebidas tem?", "quanto custa o jonas?", "o jonas é de quê?", "quais os ingredientes do sansão?",
    "por que o lanche chama Jonas?", "pq chama sansao", "quem foi zaqueu?", "o zaqueu é de quê?",
    "quanto é o zaqueu", "tem suco de laranja?",
]


def contexto_com_excluidos():
    produtos = [dict(p, deleted=p["id"] in EXCLUIDOS) for p in PRODUTOS]
    return contexto(produtos=produtos)


@pytest.mark.parametrize("mensagem", PERGUNTAS_EXCLUIDO)
def test_produto_excluido_nao_aparece_em_nenhuma_resposta(mensagem):
    r = perguntar(mensagem, ctx=contexto_com_excluidos())
    for nome in ("Jonas", "Sansão", "Sansao", "Zaqueu", "Suco de laranja", "34,90", "42,00", "29,00"):
        assert nome.lower() not in r["texto"].lower(), (mensagem, r["texto"])
    assert r["lanche"] not in ("Jonas", "Sansão", "Zaqueu")


def test_produto_excluido_origem_vira_nao_encontrado_e_os_outros_seguem():
    ctx = contexto_com_excluidos()
    r = perguntar("por que o lanche chama Jonas?", ctx=ctx)
    assert r["intencao"] == "lanche_nao_encontrado"
    r = perguntar("por que o lanche chama Noé?", ctx=ctx)
    assert r["intencao"] == "origem_nome" and "Gênesis 6–9" in r["texto"]
    assert "Noé (vegano)" in perguntar("me manda o cardápio", ctx=ctx)["texto"]
    assert all(not p.get("deleted") for p in ctx.produtos)


def test_produto_excluido_com_outro_ativo_do_mesmo_nome_continua():
    produtos = [dict(p) for p in PRODUTOS] + [dict(PRODUTOS[0], id="p-jonas-velho", deleted=True)]
    r = perguntar("por que o lanche chama Jonas?", ctx=contexto(produtos=produtos))
    assert r["intencao"] == "origem_nome" and "Jonas 1–3" in r["texto"]


def test_produto_excluido_fora_do_texto_da_ia():
    from bot import ia
    texto = ia._dados_do_gestor(contexto_com_excluidos())
    assert "Jonas" not in texto and "Zaqueu" not in texto and "Noé (vegano)" in texto


def test_rotas_ignoram_produto_excluido(db):
    for p in db.products.docs:
        if p["id"] in EXCLUIDOS:
            p.update(deleted=True, deleted_at="2026-12-08T10:00:00+00:00", deleted_by="Admin Bia")
    _, data = admin("GET", "/api/bot/status")
    assert data["lanches_sem_referencia"] == []                       # Zaqueu excluído sai do quadro
    assert "Jonas" in data["referencias_fora_do_cardapio"]           # Jonas excluído = fora do cardápio
    _, r = admin("POST", "/api/bot/conversar", {"mensagem": "me manda o cardápio"})
    assert "Jonas" not in r["texto"] and "Zaqueu" not in r["texto"] and "Keto" in r["texto"]
    _, r = admin("POST", "/api/bot/conversar", {"mensagem": "pq chama jonas"})
    assert r["intencao"] == "lanche_nao_encontrado" and "Jonas" not in r["texto"]


# ------------------------------------------------------------------ links, reserva, pagamento e álcool
def test_links_do_site_a_partir_de_um_campo_so():
    from bot import rotas
    assert rotas.links_do_site("https://emaus.exemplo") == ("https://emaus.exemplo/pedir", "https://emaus.exemplo/reservar")
    assert rotas.links_do_site("https://emaus.exemplo/pedir") == ("https://emaus.exemplo/pedir",
                                                                  "https://emaus.exemplo/reservar")
    # Sem link salvo ou com a página inicial de um dos nossos domínios: o domínio do cliente.
    nosso = ("https://emausburguer.com.br/cardapio", "https://emausburguer.com.br/reservar")
    for salvo in (None, "", "https://emausburguer.com.br", "https://emausburguer.com.br/cardapio",
                  "https://gestorresto.com.br/pedir", "https://www.emausburguer.com.br/pedir/"):
        assert rotas.links_do_site(salvo) == nosso


LINKS = dict(link_loja="https://emaus.exemplo/pedir", link_reservas="https://emaus.exemplo/reservar")


@pytest.mark.parametrize("mensagem", ["quero reservar uma mesa", "tem mesa para 6 hoje?", "como faço uma reserva?"])
def test_reserva_manda_o_link_e_nao_confirma(mensagem):
    r = perguntar(mensagem, ctx=contexto(**LINKS))
    assert r["intencao"] == "reserva" and "https://emaus.exemplo/reservar" in r["texto"]
    assert "só vale depois que a equipe confirmar" in r["texto"]
    assert "http" not in perguntar(mensagem, ctx=contexto(link_loja=None))["texto"]


def test_pedido_manda_o_link_e_fechado_avisa_quando_abre():
    r = perguntar("quero fazer um pedido", ctx=contexto(**LINKS))
    assert "https://emaus.exemplo/pedir\n" in r["texto"] and "confirmado por lá" in r["texto"]
    r = perguntar("quero fazer um pedido", ctx=contexto(aberto=False, quando="abre hoje às 18:00", **LINKS))
    assert "estamos fechados 🙏 A casa abre hoje às 18:00." in r["texto"] and "/pedir" in r["texto"]


@pytest.mark.parametrize("mensagem,intencao", [
    ("já paguei o pix, segue o comprovante", "pagamento"), ("posso pagar no pix?", "pagamento"),
    ("pode confirmar meu pagamento?", "confirmacao"), ("confirma a minha reserva por favor", "confirmacao"),
    ("confirma meu pedido?", "confirmacao"),
])
def test_bot_nunca_confirma_pedido_pagamento_ou_reserva(mensagem, intencao):
    r = perguntar(mensagem, ctx=contexto(**LINKS))
    assert r["intencao"] == intencao and "*atendente*" in r["texto"]
    assert re.search(r"não (recebo nem confirmo|consigo confirmar)", r["texto"])


def test_bebida_alcoolica_nunca_e_oferecida():
    extras = [{"id": "b1", "name": "Cerveja Pilsen", "price": 10, "type": "drink", "category_id": "c-beb"},
              {"id": "b2", "name": "Cerveja zero álcool", "price": 10, "type": "drink", "category_id": "c-beb"}]
    ctx = contexto(produtos=[dict(p) for p in PRODUTOS] + extras)
    for mensagem in ("tem cerveja?", "vocês têm caipirinha?", "quais bebidas tem?"):
        texto = perguntar(mensagem, ctx=ctx)["texto"]
        assert "0% álcool" in texto and "Pilsen" not in texto and "Cerveja zero álcool" in texto


def test_pedir_uma_pessoa_nao_e_tratado_como_reclamacao():
    for mensagem in ("atendente", "quero falar com a equipe", "prefiro falar com um humano"):
        r = perguntar(mensagem)
        assert r["encaminhar_humano"] is True and "Sinto muito" not in r["texto"]
    assert "Sinto muito" in perguntar("meu pedido veio errado, quero um atendente")["texto"]


# ------------------------------------------------------------------ promoção de Natal (carta e foto)
SP = timezone(timedelta(hours=-3))
NATAL = datetime(2026, 12, 25, 20, 0, tzinfo=SP)
JANEIRO = datetime(2027, 1, 5, 20, 0, tzinfo=SP)
FEVEREIRO = datetime(2027, 2, 1, 20, 0, tzinfo=SP)

PERGUNTAS_PROMO = [
    "como funciona a carta?", "ganhei uma carta dourada", "recebi um cartão dourado, o que é?", "tenho um voucher",
    "o QR da carta abre um site, tá certo?", "li o qr code e agora?", "como ganho o drink grátis?",
    "é verdade que ganha um drink?", "drink com 50% de desconto?", "tirei uma foto na loja, e agora?",
    "se eu postar marcando vocês e marcar o emaus ganho o que?", "tem que marcar a localização?",
    "que horas posso retirar o drink da carta?", "sou o Pedro e recebi uma carta", "posso dar a carta de presente?",
    "qual a validade da carta?",
]


@pytest.mark.parametrize("mensagem", PERGUNTAS_PROMO)
def test_promocao_responde_com_as_regras(mensagem):
    r = perguntar(mensagem, ctx=contexto(agora=JANEIRO))
    assert r["intencao"] == "promocao" and r["encaminhar_humano"] is False
    for trecho in ("25/12/2026 a 15/01/2027", "1 drink sem álcool à sua escolha", "carta original", "1 por CPF",
                   "presente", "não troca por dinheiro", "localização", "marque o EMAÚS", "mostre à equipe", "na hora",
                   "além do da carta", "https://emaus.exemplo/cardapio"):
        assert trecho in r["texto"], trecho
    assert "50%" not in r["texto"]


def test_promocao_50_por_cento_so_em_25_12_no_relogio_de_sao_paulo():
    def texto(agora):
        return perguntar("como funciona a carta?", ctx=contexto(agora=agora))["texto"]
    assert "50% de desconto" in texto(NATAL) and "com ou sem carta" in texto(NATAL)
    # 25/12 às 23:30 em São Paulo já é 26/12 em UTC.
    assert "50%" in texto(datetime(2026, 12, 26, 2, 30, tzinfo=timezone.utc))
    assert "50%" not in texto(datetime(2026, 12, 26, 3, 0, tzinfo=timezone.utc))


def test_promocao_so_no_periodo():
    antes = perguntar("como funciona a carta?", ctx=contexto(agora=datetime(2026, 12, 24, 23, 59, tzinfo=SP)))
    assert "começa em 25/12/2026" in antes["texto"] and "50%" not in antes["texto"]
    ultima_noite = perguntar("como funciona a carta?", ctx=contexto(agora=datetime(2027, 1, 16, 0, 30, tzinfo=SP)))
    assert "Traga a carta original" in ultima_noite["texto"]
    depois = perguntar("como funciona a carta?", ctx=contexto(agora=FEVEREIRO))
    assert "terminou em 15/01/2027" in depois["texto"] and "Traga" not in depois["texto"]


def test_promocao_mesmo_periodo_do_modulo_das_cartas():
    import cartas_emaus
    assert (cerebro.PROMO_INICIO, cerebro.PROMO_FIM) == (cartas_emaus.INICIO, cartas_emaus.FIM)


def test_promocao_horario_do_gestor_e_sem_link_configurado():
    assert "Horário: 18:00 - 23:00." in perguntar("carta", ctx=contexto(agora=JANEIRO))["texto"]
    texto = perguntar("carta", ctx=contexto(agora=JANEIRO, horario=None, link_loja=None))["texto"]
    assert "terça a quinta, das 19h à 0h; sexta a domingo, das 19h à 1h; segunda só delivery, das 19h à 0h" in texto and "http" not in texto


def test_tem_promocao_sem_dizer_qual_so_no_periodo():
    assert perguntar("tem promoção hoje?", ctx=contexto(agora=JANEIRO))["intencao"] == "promocao"
    assert perguntar("tem alguma promoção?", ctx=contexto(agora=FEVEREIRO))["intencao"] == "cupons"


@pytest.mark.parametrize("agora", [NATAL, JANEIRO, FEVEREIRO])
@pytest.mark.parametrize("mensagem,intencao", [
    ("quais drinks vocês têm?", "bebidas"), ("tem carta de drinks?", "bebidas"), ("me manda o cardápio", "cardapio"),
    ("vocês abrem dia 25?", "horario"), ("que horas abre?", "horario"), ("cadê meu pedido?", "status_pedido"),
    ("quero falar com um atendente sobre a carta", "humano"), ("tenho uma reclamação da carta", "humano"),
    ("não aceitaram minha carta", "humano"), ("meu pedido veio sem a carta", "humano"),
    ("não recebi a carta", "humano"), ("quero marcar uma mesa pra 4", "reserva"),
    ("qual a localização de vocês?", "endereco"), ("me manda foto do lanche Jonas", "ingredientes"),
    ("aceita cartão?", "pagamento"), ("manda o qr code do pix", "pagamento"), ("quem foi Pedro?", "origem_nome"),
    ("tem batata na promoção?", "batata"), ("quero fazer um pedido", "pedido"),
])
def test_promocao_nao_atrapalha_o_que_ja_funcionava(mensagem, intencao, agora):
    assert perguntar(mensagem, ctx=contexto(agora=agora))["intencao"] == intencao
