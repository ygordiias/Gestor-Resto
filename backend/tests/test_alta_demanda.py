"""Modo alta demanda do bot: respostas prontas, busca pelo número e aviso de saída. Tudo offline."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from _offline_app import server
from bot import alta_demanda as alta
from test_whatsapp import (ADMIN, WA, como, conversa, db, ligado, payload_texto, webhook)  # noqa: F401
from whatsapp import atendimento


@pytest.fixture
def cheio(ligado, db):
    db.settings.docs.append({"_id": "bot", "alta_demanda": True})
    return ligado


def pedido(db, minutos=20, item="preparing", codigo="252012", telefone="+55 16999990000", **extra):
    doc = {"id": f"o-{codigo}", "source": "online", "origin": "nostfood", "external_source": "nostfood",
           "external_origin_platform": "99food", "external_display_code": codigo, "nostfood_status": "em_preparo",
           "status": "pending", "is_closed": False, "delivery_type": "delivery", "customer_phone": telefone,
           "address": "Rua Secreta, 1", "items": [{"product_name": "Jonas", "status": item}],
           "created_at": (datetime.now(timezone.utc) - timedelta(minutes=minutos)).isoformat(), **extra}
    db.orders.docs.append(doc)
    return doc


_n = iter(range(10**6))


def dizer(texto, wa=WA):
    webhook(payload_texto(texto, wa_id=wa, msg_id=f"wamid.a{next(_n)}"))


def ultimo(enviados):
    return enviados[-1]["text"]["body"]


@pytest.mark.parametrize("frase", [
    "meu pedido está demorando", "cadê meu lanche?", "não chegou ainda", "já faz 1 hora que to esperando",
    "meu pedido tá atrasado", "já saiu?", "falta muito?", "252012", "pedido 252012", "o motoboy já saiu?"])
def test_quem_espera_recebe_o_status_e_o_bot_nao_se_cala(cheio, db, frase):
    pedido(db)
    dizer(frase)
    assert "da 99 nº 252012 está sendo preparado" in ultimo(cheio)
    assert "Rua" not in ultimo(cheio) and "Jonas" not in ultimo(cheio)
    assert conversa(db)["modo"] == "bot"


@pytest.mark.parametrize("frase", [
    "quero cancelar, tá demorando", "veio errado", "faltou a batata", "não chegou a coca", "chegou frio",
    "quero meu dinheiro de volta", "tenho alergia a camarão"])
def test_problema_de_verdade_continua_com_uma_pessoa(cheio, db, frase):
    assert not alta.fala_do_pedido(frase)


@pytest.mark.parametrize("frase", ["quanto custa o Jonas?", "quero fazer um pedido", "me manda o cardápio",
                                   "demora muito a entrega no centro?", "oi", "meu telefone é 99999-0000"])
def test_outros_assuntos_nao_viram_consulta(frase):
    assert not alta.fala_do_pedido(frase)


def test_quanto_tempo_so_e_do_pedido_para_quem_tem_pedido(cheio, db):
    dizer("quanto tempo demora?")
    assert "número do pedido" not in ultimo(cheio)
    pedido(db)
    dizer("quanto tempo demora?")
    assert "252012" in ultimo(cheio)


@pytest.mark.parametrize("campos,trecho", [
    ({"item": "pending"}, "na fila da cozinha"), ({"item": "ready"}, "esperando o motoboy"),
    ({"nostfood_status": "saiu_entrega"}, "já saiu para entrega"),
    ({"is_closed": True, "status": "delivered", "nostfood_status": "aprovado"}, "já saiu da nossa cozinha")])
def test_texto_de_cada_etapa(cheio, db, campos, trecho):
    pedido(db, **campos)
    dizer("cadê meu pedido?")
    assert trecho in ultimo(cheio)


def test_atraso_pede_desculpas_e_depois_chama_a_equipe(cheio, db):
    p = pedido(db, minutos=50)
    dizer("cadê meu pedido?")
    assert "pedimos desculpas" in ultimo(cheio) and conversa(db)["modo"] == "bot"
    p["created_at"] = (datetime.now(timezone.utc) - timedelta(minutes=95)).isoformat()
    dizer("cadê meu pedido?")
    assert "chamei uma pessoa da equipe" in ultimo(cheio)
    assert conversa(db)["modo"] == "humano" and conversa(db)["aguardando"] is True
    antes = len(cheio)
    dizer("cadê meu pedido?")              # na fila, sem ninguém: ainda informa
    assert len(cheio) == antes + 1
    dizer("alô?")                          # outro assunto: calado, é com a equipe
    assert len(cheio) == antes + 1
    como(ADMIN, "POST", f"/api/whatsapp/conversas/{conversa(db)['id']}/assumir")
    dizer("cadê meu pedido?")              # alguém assumiu: calado
    assert len(cheio) == antes + 1


def test_texto_varia_e_terceira_pergunta_chama_a_equipe(cheio, db):
    pedido(db)
    dizer("cadê meu pedido?")
    primeiro = ultimo(cheio)
    dizer("cadê meu pedido?")
    assert ultimo(cheio) not in primeiro and conversa(db)["modo"] == "bot"
    dizer("cadê meu pedido?")
    assert conversa(db)["modo"] == "humano"


@pytest.mark.parametrize("campos,trecho", [
    ({"nostfood_status": "entregue", "is_closed": True, "status": "delivered"}, "consta como entregue"),
    ({"status": "cancelled", "is_closed": True}, "consta como cancelado")])
def test_entregue_ou_cancelado_vai_para_a_equipe(cheio, db, campos, trecho):
    pedido(db, **campos)
    dizer("não chegou meu pedido")
    assert trecho in ultimo(cheio) and conversa(db)["modo"] == "humano"


def test_sem_telefone_pede_o_numero_e_acha(cheio, db):
    pedido(db, telefone="0800 123 4567")
    dizer("cadê meu pedido?")
    assert "número do pedido" in ultimo(cheio) and conversa(db)["modo"] == "bot"
    dizer("é o 252012")
    assert "está sendo preparado" in ultimo(cheio)


def test_nao_achou_duas_vezes_chama_a_equipe(cheio, db):
    dizer("cadê meu pedido?")
    dizer("999999")
    assert ultimo(cheio) == alta.NAO_ACHEI and conversa(db)["modo"] == "humano"


def test_avisa_uma_vez_quando_sai(cheio, db):
    p = pedido(db)
    dizer("cadê meu pedido?")
    assert asyncio.run(atendimento.avisar_saidas(server)) == 0
    p["nostfood_status"] = "saiu_entrega"
    assert asyncio.run(atendimento.avisar_saidas(server)) == 1
    assert "acabou de sair para entrega" in ultimo(cheio)
    assert asyncio.run(atendimento.avisar_saidas(server)) == 0


def test_pedido_do_site_avisa_pela_saida_do_gestor(cheio, db):
    p = pedido(db, origin="web", external_source=None, external_display_code=None, nostfood_status=None,
               order_code="EM-0042")
    dizer("cadê meu pedido?")
    p["delivery_out_at"] = datetime.now(timezone.utc).isoformat()
    assert asyncio.run(atendimento.avisar_saidas(server)) == 1 and "EM-0042" in ultimo(cheio)


def test_retirada_nao_fala_em_entrega(cheio, db):
    pedido(db, delivery_type="pickup")
    dizer("cadê meu pedido?")
    assert "entrega" not in ultimo(cheio) and "ficar pronto" in ultimo(cheio)


def test_desligado_atraso_segue_para_a_equipe_e_status_usa_os_itens(ligado, db):
    pedido(db)
    dizer("cadê meu pedido?")
    assert "está em preparo" in ultimo(ligado)
    dizer("meu pedido está demorando")
    assert conversa(db)["modo"] == "humano"


def test_liga_e_desliga_pela_tela(db):
    corpo = {"link_loja": None, "categorias_lanche": [], "ia_ativa": False}
    assert como(ADMIN, "PUT", "/api/bot/config", {**corpo, "alta_demanda": True})[1]["alta_demanda"] is True
    assert como(ADMIN, "PUT", "/api/bot/config", corpo)[1]["alta_demanda"] is True   # sem o campo, não muda
    assert como(ADMIN, "PUT", "/api/bot/config", {**corpo, "alta_demanda": False})[1]["alta_demanda"] is False
