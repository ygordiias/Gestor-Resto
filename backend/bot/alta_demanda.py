"""Modo alta demanda: respostas prontas para "cadê meu pedido?" em dia de movimento.

Liga e desliga na tela Bot EMAÚS (settings._id = "bot", campo `alta_demanda`). Ligado:
- "tá demorando", "não chegou", "está atrasado" deixam de calar o bot: ele consulta o pedido
  no Gestor e responde com o texto pronto da etapa. Cancelamento, reembolso, alergia, item
  errado ou faltando continuam indo direto para uma pessoa.
- O pedido é achado pelo telefone (site, WhatsApp, iFood e 99) ou pelo número que o cliente manda.
- Vai para a fila da equipe quando o pedido passou de LIMITE_HUMANO, consta como entregue ou
  cancelado, o cliente perguntou VEZES_HUMANO vezes ou o pedido não foi achado duas vezes.
- O texto nunca inventa: não promete horário e não esconde o atraso.

Os textos ficam todos em RESPOSTAS. {pedido} vira "Seu pedido 99 #252012".
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

import andamento
from . import nomes

LIMITE_ATRASO = timedelta(minutes=45)   # meta do delivery: depois disso o texto pede desculpas
LIMITE_HUMANO = timedelta(minutes=90)   # depois disso a equipe também é chamada
VEZES_HUMANO = 3

# Duas versões por etapa: quem pergunta de novo não recebe a mesma frase.
RESPOSTAS = {
    "pending": (
        "{pedido} já está com a gente, na fila da cozinha 🙏 Hoje o movimento está bem acima do normal, "
        "por isso leva um pouco mais. Assim que sair para entrega, eu te aviso por aqui.",
        "Acabei de conferir: {pedido_min} continua na fila da cozinha e não foi esquecido 🙏 "
        "Eu te aviso assim que ele sair.",
    ),
    "preparing": (
        "{pedido} está sendo preparado agora 🍔 Hoje o movimento está bem acima do normal, por isso leva "
        "um pouco mais. Assim que sair para entrega, eu te aviso por aqui.",
        "Acabei de conferir: {pedido_min} está em preparo na cozinha 🍔 Eu te aviso assim que ele sair.",
    ),
    "ready": (
        "{pedido} já está pronto, esperando o motoboy 🛵 Hoje temos muitas entregas ao mesmo tempo. "
        "Assim que ele sair, eu te aviso por aqui.",
        "Acabei de conferir: {pedido_min} está pronto e é aguardar a saída do motoboy 🛵 Eu te aviso assim que ele sair.",
    ),
    "ready_pickup": (
        "{pedido} está pronto, pode vir retirar no balcão 🙌",
    ),
    "out_for_delivery": (
        "{pedido} já saiu para entrega 🛵 O motoboy está a caminho. Obrigado pela paciência 🙏",
        "Acabei de conferir: {pedido_min} está com o motoboy, a caminho 🛵",
    ),
    "left_kitchen": (
        "{pedido} já saiu da nossa cozinha 🛵 Se demorar a chegar, escreva *atendente* que a equipe confere.",
    ),
}
DESCULPA = "Sei que está demorando mais do que deveria, e pedimos desculpas por isso. "
CHAMEI_EQUIPE = " Também já chamei uma pessoa da equipe para olhar o seu pedido de perto."
ENTREGUE = "Aqui {pedido_min} consta como entregue. Se não chegou até você, fique tranquilo: já chamei uma pessoa da equipe para verificar 🙏"
CANCELADO = "Aqui {pedido_min} consta como cancelado. Já chamei uma pessoa da equipe para te explicar 🙏"
PEDIR_NUMERO = ("Quero ver isso agora para você 🙏 Não encontrei pedido com este número de telefone. Me manda o "
                "*número do pedido*? Na 99 e no iFood ele aparece no app (ex.: 252012).")
NAO_ACHEI = "Não consegui localizar o seu pedido por aqui 🙏 Já chamei uma pessoa da equipe para te ajudar."
MOVIMENTO = "\n\nHoje o movimento está alto: a entrega pode levar um pouco mais que o normal 🙏"

AVISO_SAIU = "Boa notícia! {pedido} acabou de sair para entrega 🛵 Obrigado pela paciência, Deus abençoe 🙏"
AVISO_RETIRAR = "Boa notícia! {pedido} está pronto, pode vir retirar no balcão 🙌"

# Isto é sempre com uma pessoa, mesmo em dia cheio.
_SEMPRE_HUMANO = (
    r"\breclama", r"\bcancel", r"\breembols", r"\bestorn", r"\balergi", r"\bintoleran", r"\bprocon\b",
    r"\bdinheiro de volta\b", r"\b(veio|chegou|vieram|mandaram|entregaram)\b.*\b(errad\w+|fri[oa]s?|trocad\w+|sem|faltando|cru|abert\w+)\b",
    r"\b(pedido|lanche) errado\b", r"\bfalt(ou|aram|ando)\b(?! muito)",
    r"\bnao (chegou|veio|vieram) (a|o|as|os|minha|meu|minhas|meus) (?!pedidos?\b|lanches?\b|comida\b|entrega\b|motoboy\b|combos?\b)\w+")
_ESPERA = (
    r"\bdemor(a|ando|ado|ou|ada)\b", r"\batras(o|ou|ado|ada|ando)\b", r"\bnao cheg(ou|a)\b", r"\bcade\b", r"\besperando\b",
    r"\bfalta muito\b", r"\b(ja )?saiu\b", r"\bta vindo\b", r"\besta vindo\b", r"\b(previsao|status|andamento)\b",
    r"\b(meu|do|o) (pedido|lanche|combo)\b.*\b(vai|vem|chega|pronto|saiu|ta|esta|cade|preparo|previsao|andamento)\b",
    r"\bonde (esta|ta) (o )?(meu )?(pedido|lanche|motoboy)\b", r"\bmotoboy\b", r"\besqueceram\b")
# Pergunta de quem ainda vai pedir: "demora muito a entrega no Centro?", "vocês demoram?".
_ANTES_DE_PEDIR = (r"^(em |mais ou menos )?quanto tempo( demora)?( pra| para)?( chegar| entregar)?$", r"\bse eu pedir\b", r"\bpra pedir\b", r"\bquero pedir\b", r"\bfazer (um )?pedido\b", r"\bbairro\b",
                   r"\bdemora\b.*\b(entrega|entregar|pra|para)\b")
_QUANTO_TEMPO = (r"\bquanto tempo\b", r"\bque horas\b.*\bcheg", r"\bdemora\b", r"\bprevisao\b")
_ENCHIMENTO = r"(?:(?:o|meu|e|eh|numero|n|pedido|codigo|da|do|99|ifood|aqui|esse|este|segue|em|wa) )*"


def _tem(texto: str, padroes) -> bool:
    return any(re.search(p, texto) for p in padroes)


def codigo_na_frase(mensagem: Optional[str]) -> Optional[str]:
    """Número do pedido escrito pelo cliente: "252012" ou "EM-0042". Telefone e CEP não contam."""
    t = nomes.normalizar(mensagem)
    do_site = re.search(r"\b(em|wa) ?(\d{3,5})\b", t)
    if do_site:
        return f"{do_site.group(1).upper()}-{do_site.group(2)}"
    achado = re.search(r"(?<!\d )\b\d{4,6}\b(?! \d)", t)
    return achado.group(0) if achado else None


def so_o_codigo(mensagem: Optional[str]) -> bool:
    """A mensagem é só o número do pedido, como resposta ao PEDIR_NUMERO."""
    return bool(re.fullmatch(_ENCHIMENTO + r"\d{4,6}", nomes.normalizar(mensagem)))


def fala_do_pedido(mensagem: Optional[str]) -> bool:
    """O cliente quer saber de um pedido já feito (e não cancelar, trocar ou reclamar de item)."""
    t = nomes.normalizar(mensagem)
    if _tem(t, _SEMPRE_HUMANO):
        return False
    if so_o_codigo(mensagem):
        return True
    return _tem(t, _ESPERA) and not _tem(t, _ANTES_DE_PEDIR)


def pergunta_de_tempo(mensagem: Optional[str]) -> bool:
    """"Quanto tempo demora?": só é sobre o pedido se houver um em andamento."""
    t = nomes.normalizar(mensagem)
    return _tem(t, _QUANTO_TEMPO) and not _tem(t, _SEMPRE_HUMANO)


# ---------------------------------------------------------------- pedido
_NF_SAIU = {"saiu_entrega", "saiu_para_entrega", "dispatched", "enviado", "out_for_delivery", "em_entrega"}
_NF_ENTREGUE = {"entregue", "delivered", "concluido", "finalizado"}
_NF_CANCELADO = {"cancelado", "cancelada", "cancelled", "canceled", "rejeitado", "rejeitada", "rejected"}
ESPERANDO = ("pending", "preparing", "ready")


def etapa(pedido: dict) -> str:
    """Etapa para o cliente. O status do pedido só muda no fechamento: antes, vale o dos itens.

    99 e iFood: a saída e a entrega vêm da NostFood. Pedido fechado no caixa sem essa
    informação só diz que saiu da cozinha: não dá para afirmar que chegou.
    """
    if pedido.get("status") == "cancelled":
        return "cancelled"
    if pedido.get("external_source"):
        remoto = pedido.get("nostfood_status")
        if remoto in _NF_CANCELADO:
            return "cancelled"
        if remoto in _NF_ENTREGUE:
            return "delivered"
        if remoto in _NF_SAIU:
            return "out_for_delivery"
        if pedido.get("is_closed"):
            return "left_kitchen"
    if not any(i.get("status") for i in pedido.get("items") or []):
        return pedido.get("status") or "pending"
    return andamento.etapa(pedido)


def rotulo(pedido: dict) -> str:
    if pedido.get("external_display_code"):
        app = {"99food": "da 99 ", "ifood": "do iFood "}.get(pedido.get("external_origin_platform") or "", "")
        return f"Seu pedido {app}nº {pedido['external_display_code']}"
    codigo, numero = pedido.get("order_code"), pedido.get("order_number")
    return "Seu pedido" + (f" {codigo}" if codigo else "") + (f" (Nº {numero})" if numero is not None else "")


def _preencher(modelo: str, pedido: dict) -> str:
    nome = rotulo(pedido)
    return modelo.format(pedido=nome, pedido_min=nome[0].lower() + nome[1:])


def espera(pedido: dict, agora: datetime) -> timedelta:
    try:
        feito = datetime.fromisoformat(str(pedido.get("created_at")).replace("Z", "+00:00"))
    except ValueError:
        return timedelta(0)
    if feito.tzinfo is None:
        feito = feito.replace(tzinfo=timezone.utc)
    return agora - feito


def responder(pedido: Optional[dict], vez: int, agora: Optional[datetime] = None) -> dict:
    """{texto, humano, avisar}. `vez`: 1 na primeira pergunta deste cliente sobre este pedido.

    humano: entra na fila da equipe. avisar: o bot prometeu avisar quando sair.
    """
    if not pedido:
        return {"texto": NAO_ACHEI if vez >= 2 else PEDIR_NUMERO, "humano": vez >= 2, "avisar": False}
    fase = etapa(pedido)
    if fase in ("delivered", "cancelled"):
        return {"texto": _preencher(ENTREGUE if fase == "delivered" else CANCELADO, pedido), "humano": True, "avisar": False}
    if fase == "ready" and not andamento.e_entrega(pedido):
        fase = "ready_pickup"
    versoes = RESPOSTAS.get(fase) or RESPOSTAS["pending"]
    texto = _preencher(versoes[(max(vez, 1) - 1) % len(versoes)], pedido)
    if not andamento.e_entrega(pedido):
        texto = texto.replace("sair para entrega", "ficar pronto").replace("que ele sair", "que ficar pronto")
    demora = espera(pedido, agora or datetime.now(timezone.utc))
    humano = fase != "ready_pickup" and (demora >= LIMITE_HUMANO or vez >= VEZES_HUMANO)
    if fase in ESPERANDO and demora >= LIMITE_ATRASO:
        texto = DESCULPA + texto
    if humano:
        texto += CHAMEI_EQUIPE
    return {"texto": texto, "humano": humano, "avisar": fase in ESPERANDO}


def aviso_de_saida(pedido: dict) -> Optional[str]:
    """Texto do aviso prometido, ou None enquanto não há o que avisar."""
    fase = etapa(pedido)
    if fase == "out_for_delivery":
        return _preencher(AVISO_SAIU, pedido)
    if fase == "ready" and not andamento.e_entrega(pedido):
        return _preencher(AVISO_RETIRAR, pedido)
    return None
