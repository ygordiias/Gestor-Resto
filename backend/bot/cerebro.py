"""Cérebro do atendente virtual do EMAÚS: regras fixas, sem banco e sem IA.

`responder(mensagem, contexto, cliente, saudar)` devolve um dicionário:
  texto, intencao, lanche (nome ou None), encaminhar_humano (bool).

Regras (persona_emaus.md e decisões do dono em 08/12/2026):
- Origem do nome do lanche vem SEMPRE do referencias_cardapio.json, nunca de IA.
  A 1ª frase responde a origem com o resumo e a referência; só depois oferece
  ingredientes ou link. Keto: opção low carb, nome não vem da Bíblia. Lanche que
  não existe: diz que não encontrou e oferece o cardápio. Entrada com
  revisado:false: responde e registra aviso no log.
- "O jonas é de quê?" é pergunta de ingrediente, não de origem do nome.
- Preço, ingredientes, disponibilidade e horário vêm do Gestor (contexto). Sem
  o dado: "vou confirmar com a equipe". Nunca inventar.
- Reclamação, cancelamento, reembolso, alergia, pedido de atendente: humano.
- Nunca pedir dados de cartão.
- O bot NÃO confirma pedido, pagamento nem reserva: manda o link (/pedir, /reservar)
  e quem confirma é o site ou a equipe.
- A casa não vende álcool: bebida alcoólica nunca aparece na lista de bebidas.
- Produto com exclusão lógica (deleted, PR #18) não existe para o bot: some do
  cardápio, preço, recomendação, ingredientes, bebidas e do quadro de
  referências; perguntar pelo nome dele dá "não encontrei esse lanche", sem
  repetir o nome.
- Promoção de Natal (carta e foto na loja), decisões do dono em 24/12/2026: só de
  25/12/2026 a 15/01/2027, no relógio de São Paulo. Quem libera o drink é a equipe,
  na loja: o bot não valida carta nem pede CPF.
"""
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

from reservations import LOCAL_TZ
from . import nomes

logger = logging.getLogger("bot")

SAIDA_SEM_RESPOSTA = ("Não sei te responder isso com certeza 🙏 Posso te mandar o cardápio "
                      "ou chamar um atendente da casa: é só escrever *atendente*.")
CHAMAR_ATENDENTE = "Se precisar, escreva *atendente* que eu chamo alguém da equipe."

# Promoção de Natal: o mesmo período de cartas_emaus.py (o teste confere). O fim cobre a
# noite de 15/01, que na loja termina na madrugada de 16/01.
PROMO_INICIO = datetime(2026, 12, 25, 0, 0, tzinfo=LOCAL_TZ)
PROMO_FIM = datetime(2027, 1, 16, 2, 0, tzinfo=LOCAL_TZ)
PROMO_HORARIO = "terça a quinta, das 19h à 0h; sexta a domingo, das 19h à 1h; segunda só delivery, das 19h à 0h"  # sem horário no Gestor


@dataclass
class Contexto:
    """O que o bot sabe do Gestor nesta conversa (carregado do banco pelas rotas)."""
    produtos: List[dict] = field(default_factory=list)   # name, description, price, is_available, type, category_id
    categorias_lanche: set = field(default_factory=set)  # ids das categorias que contam como lanche
    horario: Optional[str] = None                        # ex. "18:00 - 23:00" ou a semana (bot/funcionamento.py)
    aberto: Optional[bool] = None                        # aberto agora, no relógio de São Paulo
    quando: Optional[str] = None                         # "fecha hoje às 23:30" / "abre amanhã às 18:00"
    link_loja: Optional[str] = None
    link_reservas: Optional[str] = None
    excluidos: List[str] = field(default_factory=list)  # nomes de produtos com exclusão lógica
    agora: Optional[datetime] = None                     # hora da pergunta (vazio = agora)

    def __post_init__(self):
        # Exclusão lógica (deleted): o produto sai de tudo; só o nome fica guardado
        # para o bot não responder a origem dele pela lista fixa de referências.
        ativos = [p for p in self.produtos if not p.get("deleted")]
        self.excluidos = list(self.excluidos) + [p["name"] for p in self.produtos if p.get("deleted") and p.get("name")]
        self.produtos = ativos

    def excluido(self, nome: str) -> bool:
        """Nome de lanche excluído e sem outro produto ativo com o mesmo nome."""
        return (any(nomes.nomes_iguais(e, nome) for e in self.excluidos)
                and not any(nomes.nomes_iguais(p.get("name"), nome) for p in self.produtos))


def _resposta(texto, intencao, lanche=None, humano=False):
    return {"texto": texto, "intencao": intencao, "lanche": lanche, "encaminhar_humano": humano}


def _tem(texto: str, *padroes: str) -> bool:
    return any(re.search(p, texto) for p in padroes)


def _reais(valor) -> str:
    return f"R$ {float(valor or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------------------------------------------------------- intenções
HUMANO = (r"\breclama", r"\bcancel", r"\breembols", r"\bestorn", r"\balergi", r"\bintoleran",
          r"\bveio errado\b", r"\bnao chegou\b", r"\bdemorando\b")
# Só pediu uma pessoa (sem problema relatado): passa para a equipe sem "sinto muito".
ATENDENTE = (r"\batendente\b", r"\bgerente\b", r"\bhumano\b",
             r"\b(falar|conversar) com (alguem|uma pessoa|voces|(a |o )?(equipe|dono|dona|responsavel|pessoal))\b")
CONFIRMAR = (r"\bconfirm\w*\b.*\b(pedido|pagamento|pix|reserva|mesa)\b",
             r"\b(pedido|pagamento|pix|reserva|mesa)\b.*\bconfirm")
PAGAMENTO = (r"\bpix\b", r"\bpaguei\b", r"\bpagar\b", r"\bpagamento", r"\bcomprovante\b",
             r"\baceita\w* (cartao|dinheiro|debito|credito|vale)\b")
RESERVA = (r"\breserv", r"\bguardar (uma )?mesa\b", r"\bmesa (para|pra|p) (\d+|um|uma|dois|duas|tres|quatro|cinco|seis|hoje|amanha)\b")
CARTAO = (r"\bnumero do cartao\b", r"\bcvv\b", r"\bcodigo de seguranca\b", r"\bdados do cartao\b",
          r"\bvalidade do cartao\b")
ORACAO = (r"\bora(r|cao|coes)\b", r"\bore por\b", r"\breza\b", r"\bdesabaf", r"\b(to|estou|tou) (triste|mal|sozinh)",
          r"\bansios", r"\bdepress")
ORIGEM = (r"\b(por que|porque|pq|por q)\b.*\b(chama|nome)\b", r"\bde onde vem\b", r"\borigem\b",
          r"\bsignifica", r"\bquem (foi|e|era)\b", r"\bbiblia", r"\bbiblic", r"\bexplica\w*\b.*\bnome\b",
          r"\bhistoria\b", r"\bnome (do|desse|deste|de|da)\b.*\bvem\b")
INGREDIENTE = (r"\be de que\b", r"\bde que e\b", r"\bingrediente", r"\bo que (tem|vem|leva)\b",
               r"\bfeito (de|com)\b", r"\bleva o que\b", r"\bvem o que\b", r"\bcomo e o\b", r"\bqual (a|o) (carne|pao|molho|queijo)\b")
STATUS_PEDIDO = (r"\bcade (o )?meu pedido\b", r"\bstatus do (meu )?pedido\b", r"\bacompanhar (o )?(meu )?pedido\b",
                 r"\bonde (esta|ta) (o )?meu pedido\b", r"\bmeu pedido\b.*\b(saiu|esta|ta|vem|chega|pronto|ficou)\b",
                 r"\b(ja )?saiu (o )?meu pedido\b")
PRECO = (r"\bquanto\b", r"\bpreco", r"\bvalor\b", r"\bcusta\b")
HORARIO = (r"\bhorario", r"\babrem?\b", r"\babert", r"\bfecha", r"\bfunciona", r"\bque horas\b", r"\bhoje tem\b")
RECOMENDA = (r"\brecomend", r"\bindica", r"\bsugest", r"\bsugere\b", r"\bqual (o )?melhor\b", r"\bo que eu peco\b",
             r"\bqual (voce|vc) (gosta|pediria)\b", r"\bnao sei o que (pedir|escolher)\b")
BEBIDA = (r"\balcool", r"\bcerveja", r"\bchopp?\b", r"\bbebida", r"\bdrink", r"\bvinho\b", r"\bpra beber\b",
          r"\bvodka\b", r"\bwhisky\b", r"\bcaipirinha", r"\bcachaca\b", r"\bgin\b")
_ALCOOLICA = r"\b(cerveja|chopp?|vinho|vodka|whisky|caipirinha|cachaca|gin|licor|espumante)\b"
_SEM_ALCOOL = r"\b(sem alcool|zero|0|0 0)\b"
BATATA = (r"\bbatata",)
PEDIDO = (r"\bpedir\b", r"\bfazer (um )?pedido\b", r"\bencomend", r"\bdelivery\b", r"\bentrega", r"\blink\b",
          r"\bquero (pedir|um|uma|dois|duas|o|a)\b", r"\bcomo (eu )?(peco|compro)\b")
CARDAPIO = (r"\bcardapio\b", r"\bmenu\b", r"\bopcoes\b", r"\bo que (voces|vcs) tem\b", r"\bquais (os )?lanches\b")
DESPEDIDA = (r"\bobrigad", r"\bvaleu\b", r"\btchau\b", r"\bate mais\b", r"\bate logo\b", r"\bate a proxima\b", r"\bfalou\b")
SAUDACAO = (r"^(oi|ola|oie|bom dia|boa tarde|boa noite|e ai|opa|eai|salve|paz)\b",)

# Promoção de Natal. Só "drink", "foto" ou "localização" não basta: "quais drinks tem?" e
# "qual a localização?" não são sobre a promoção.
PROMO = (r"\bcartas?\b(?! de (drink|vinho|bebida|cardapio))", r"\bcart(ao|inha|oes) dourad", r"\bvouchers?\b",
         r"\bvale drinks?\b", r"\bqr\b(?!.*\b(mesa|cardapio|menu|pix|pedido)\b)",
         r"\bdrinks?\b.*\b(grat\w+|de graca|free|ganh\w+|brinde|cortesia|desconto|metade|promo\w*|50(?! reais))\b",
         r"\b(grat\w+|ganh\w+|brinde|cortesia|desconto|metade|promo\w*|50)\b.*\bdrinks?\b",
         r"\b(tir(ar|o|ei|ando)|post(ar|o|ei|ando)|public(ar|o|ei))\b( \w+){0,3} fotos?\b",
         r"\b(post(ar|o|ei|ou|ando|agem)?|stor(y|ies)|fotos?)\b.*\b(marc(ar|o|ei|ando|acao)|ganh\w+|brinde|promo\w*)\b",
         r"\b(post(ar|o|ei|ando)|marc(ar|o|ei|ando))\b.*\blocalizacao\b",
         r"\bmarc(ar|o|ei|ando) (o |a )?(emaus|voces|vcs|instagram|insta|perfil)\b")
# "Tem promoção?" sem dizer qual: só responde durante o período.
PROMO_GERAL = (r"\bpromoc(ao|oes)\b", r"\bpromo\b")
# Problema com a carta ou com o drink é reclamação: vai para a equipe.
PROMO_PROBLEMA = (r"\bnao (me )?(aceit(ou|aram)|quis|quiseram|liber(ou|aram)|deram|recebi|veio|entregaram|funcion\w+)\b",
                  r"\b(recus(ou|aram)|neg(ou|aram)|falt(ou|ando))\b", r"\b(veio|chegou) sem\b")

# Palavras que não são nome de lanche, para "não encontrei o lanche X".
_NAO_E_NOME = set("""o a os as um uma do da de dos das no na esse essa este esta lanche lanches nome
    chama se por que porque pq q quem foi e era de onde vem significa explica explicar me cardapio
    biblia da historia origem seu sua isso ai voces vcs ele ela hamburguer burger""".split())


# ---------------------------------------------------------------- produtos
def _produto(ctx: Contexto, nome: str) -> Optional[dict]:
    return next((p for p in ctx.produtos if nomes.nomes_iguais(p.get("name"), nome)), None)


def _lanches_do_cardapio(ctx: Contexto) -> List[dict]:
    return [p for p in ctx.produtos if p.get("category_id") in ctx.categorias_lanche]


def _nomes_conhecidos(ctx: Contexto) -> List[str]:
    """Lanches da lista fixa + lanches do cardápio (para achar o nome na frase)."""
    vistos = list(nomes.LANCHES)
    for p in _lanches_do_cardapio(ctx):
        if p.get("name") and not any(nomes.nomes_iguais(p["name"], n) for n in vistos):
            vistos.append(p["name"])
    return vistos


def _link(ctx: Contexto) -> str:
    return f"Pode pedir pelo nosso site: {ctx.link_loja}" if ctx.link_loja else "Pode pedir pelo nosso site."


def _nome_exibicao(ctx: Contexto, nome: str) -> str:
    produto = _produto(ctx, nome)
    return (produto or {}).get("name") or nome


# ---------------------------------------------------------------- respostas
def _origem(ctx: Contexto, nome: str) -> dict:
    ref = nomes.referencia_de(nome)
    exibir = _nome_exibicao(ctx, nome)
    if not ref:
        return _resposta(f"Ainda não tenho a história do nome do {exibir} 🙏 Vou confirmar com a equipe. "
                         "Quer ver os ingredientes dele?", "origem_nome", exibir)
    if not ref.get("revisado"):
        logger.warning("[BOT] referência ainda não revisada pelo dono: %s", ref["nome"])
    resumo = ref["resumo"].rstrip(".")
    if not ref.get("referencia"):
        # Keto e afins: nunca inventar história bíblica.
        texto = (f"O {ref['nome']} é a nossa {resumo[0].lower()}{resumo[1:]}, e o nome não vem da Bíblia. "
                 f"{ref['gancho']} Quer ver os ingredientes dele?")
        return _resposta(texto, "origem_nome", ref["nome"])
    texto = (f"O lanche {ref['nome']} leva o nome {ref['origem_do_nome']} ({ref['referencia']}): "
             f"{resumo[0].lower()}{resumo[1:]}. {ref['gancho']} Quer ver os ingredientes dele ou o link para pedir?")
    return _resposta(texto, "origem_nome", ref["nome"])


def _origem_salomao(ctx: Contexto, achados: List[str]) -> dict:
    refs = [nomes.referencia_de(n) for n in achados]
    refs = [r for r in refs if r]
    for r in refs:
        if not r.get("revisado"):
            logger.warning("[BOT] referência ainda não revisada pelo dono: %s", r["nome"])
    partes = " e ".join(f"o {r['nome']} ({r['referencia']})" for r in refs)
    texto = (f"Os lanches de Salomão lembram o rei Salomão, filho de Davi, famoso pela sabedoria que pediu a Deus: "
             f"{partes}. Quer ver os ingredientes de algum deles?")
    return _resposta(texto, "origem_nome", "Salomão")


def _nao_encontrado(texto_norm: str) -> dict:
    candidatos = [p for p in texto_norm.split() if p not in _NAO_E_NOME and len(p) > 2]
    nome = candidatos[-1].capitalize() if candidatos else None
    if nome:
        texto = f"Não encontrei um lanche chamado {nome} no nosso cardápio 🙏 Quer que eu te mande o cardápio de hoje?"
    else:
        texto = "Não encontrei esse lanche no nosso cardápio 🙏 Quer que eu te mande o cardápio de hoje?"
    return _resposta(texto, "lanche_nao_encontrado")


def _ingredientes(ctx: Contexto, nome: str) -> dict:
    produto = _produto(ctx, nome)
    if not produto:
        return _resposta(f"Não encontrei o {nome} no cardápio de hoje 🙏 Quer que eu te mande o cardápio?",
                         "ingredientes", nome)
    exibir = produto["name"]
    if produto.get("is_available") is False:
        return _resposta(f"O {exibir} está indisponível hoje 🙏 Quer uma sugestão parecida?", "ingredientes", exibir)
    descricao = (produto.get("description") or "").strip().rstrip(".")
    if not descricao:
        return _resposta(f"Vou confirmar os ingredientes do {exibir} com a equipe e já te falo 🙏",
                         "ingredientes", exibir)
    return _resposta(f"O {exibir} leva: {descricao}. Sai por {_reais(produto.get('price'))}. {_link(ctx)}",
                     "ingredientes", exibir)


def _preco(ctx: Contexto, nome: str) -> dict:
    produto = _produto(ctx, nome)
    if not produto:
        return _resposta(f"Não encontrei o {nome} no cardápio de hoje 🙏 Quer que eu te mande o cardápio?",
                         "preco", nome)
    if produto.get("is_available") is False:
        return _resposta(f"O {produto['name']} está indisponível hoje 🙏", "preco", produto["name"])
    return _resposta(f"O {produto['name']} sai por {_reais(produto.get('price'))}. {_link(ctx)}",
                     "preco", produto["name"])


def _cardapio(ctx: Contexto) -> dict:
    disponiveis = [p for p in _lanches_do_cardapio(ctx) if p.get("is_available") is not False]
    if not disponiveis:
        return _resposta(f"Vou confirmar o cardápio de hoje com a equipe 🙏 {_link(ctx)}", "cardapio")
    linhas = [f"• {p['name']}: {_reais(p.get('price'))}" for p in sorted(disponiveis, key=lambda p: p["name"])[:25]]
    return _resposta("Nossos lanches de hoje:\n" + "\n".join(linhas) + f"\n{_link(ctx)}", "cardapio")


def _horario(ctx: Contexto) -> dict:
    if not ctx.horario:
        return _resposta("Vou confirmar o horário de hoje com a equipe e já te falo 🙏", "horario")
    if ctx.aberto is False:
        quando = f" A casa {ctx.quando}." if ctx.quando else ""
        return _resposta(f"No momento estamos fechados 🙏{quando} Nosso horário é {ctx.horario}.", "horario")
    if ctx.aberto and ctx.quando:
        return _resposta(f"Estamos abertos agora! A casa {ctx.quando}. Nosso horário é {ctx.horario}. {_link(ctx)}",
                         "horario")
    return _resposta(f"Nosso horário é {ctx.horario}. {_link(ctx)}", "horario")


def _recomendacao(ctx: Contexto) -> dict:
    disponiveis = {nomes.nome_base(p["name"]): p for p in _lanches_do_cardapio(ctx)
                   if p.get("is_available") is not False and p.get("name")}
    for nome in ["Sansão"] + sorted(nomes.LANCHES):
        produto = next((p for p in disponiveis.values() if nomes.nomes_iguais(p["name"], nome)), None)
        ref = nomes.referencia_de(nome)
        if produto and ref:
            return _resposta(f"Se quiser algo marcante, o {produto['name']}: {ref['gancho'][0].lower()}{ref['gancho'][1:]} "
                             f"Sai por {_reais(produto.get('price'))}. Quer que eu te mande o cardápio com os preços de hoje?",
                             "recomendacao", produto["name"])
    return _cardapio(ctx)


def so_pediu_atendente(mensagem: str) -> bool:
    """Pediu uma pessoa sem relatar problema (reclamação, cancelamento, alergia...)."""
    t = nomes.normalizar(mensagem)
    return _tem(t, *ATENDENTE) and not _tem(t, *HUMANO)


def _alcoolica(nome: Optional[str]) -> bool:
    t = nomes.normalizar(nome)
    return bool(re.search(_ALCOOLICA, t)) and not re.search(_SEM_ALCOOL, t)


def _bebidas(ctx: Contexto) -> dict:
    bebidas = [p for p in ctx.produtos if p.get("type") == "drink" and p.get("is_available") is not False
               and p.get("name") and not _alcoolica(p["name"])]
    lista = ", ".join(p["name"] for p in sorted(bebidas, key=lambda p: p["name"])[:10])
    texto = "Aqui as bebidas são 0% álcool, é um diferencial da casa 🙌"
    texto += f" Hoje tem: {lista}." if lista else " Vou confirmar com a equipe o que tem hoje."
    return _resposta(texto, "bebidas")


def _pedido(ctx: Contexto) -> dict:
    if ctx.aberto is False:
        quando = f" A casa {ctx.quando}." if ctx.quando else ""
        return _resposta(f"No momento estamos fechados 🙏{quando} Quando abrirmos, o pedido é feito e confirmado "
                         f"pelo site{': ' + ctx.link_loja if ctx.link_loja else '.'}", "pedido")
    return _resposta(f"Que bom! {_link(ctx)}\nO pedido é feito e confirmado por lá 🙏",
                     "pedido")


def _reserva(ctx: Contexto) -> dict:
    onde = f"aqui: {ctx.link_reservas}" if ctx.link_reservas else "na página de reservas do nosso site"
    return _resposta(f"Que alegria receber você! Para reservar, é só preencher {onde}\n"
                     "A reserva só vale depois que a equipe confirmar 🙏", "reserva")


def _pagamento(ctx: Contexto) -> dict:
    return _resposta("Por aqui eu não recebo nem confirmo pagamento 🙏 A forma de pagamento é escolhida no site, "
                     f"na hora do pedido. {CHAMAR_ATENDENTE}", "pagamento")


def _promocao(ctx: Contexto) -> dict:
    agora = (ctx.agora or datetime.now(LOCAL_TZ)).astimezone(LOCAL_TZ)
    if agora >= PROMO_FIM:
        return _resposta("A promoção da carta e da foto terminou em 15/01/2027 🙏 Obrigado a todos que participaram! "
                         f"{_link(ctx)}", "promocao")
    if agora < PROMO_INICIO:
        return _resposta("A promoção da carta e da foto começa em 25/12/2026 e vai até 15/01/2027 🙏 "
                         f"{CHAMAR_ATENDENTE}", "promocao")
    natal = agora.date() == PROMO_INICIO.date()
    linhas = ["🎁 Promoção do EMAÚS, de 25/12/2026 a 15/01/2027, na loja:"]
    if natal:
        linhas.append("• *Só hoje, 25/12:* drinks com 50% de desconto na loja, com ou sem carta.")
    entrega = ("Vai 1 em cada pedido de hoje, enquanto durarem as 300" if natal
               else "Foram entregues nos pedidos de 25/12, enquanto duraram as 300")
    linhas += [
        f"• *Carta dourada:* vale 1 drink sem álcool à sua escolha. {entrega}. Traga a carta original: 1 por CPF. "
        "Pode dar de presente, mas não troca por dinheiro nem tem segunda via. Mesmo que nela esteja escrito "
        "\"de 1 a 15 de janeiro\", vale desde 25/12.",
        "• *Foto:* tire uma foto na loja, poste com a localização, marque o EMAÚS e mostre à equipe. Ganha 1 drink "
        "sem álcool na hora, 1 por CPF, além do da carta.",
        "Quem confere a carta e libera o drink é a equipe, na loja. Não precisa mandar seu CPF por aqui.",
        f"Horário: {ctx.horario or PROMO_HORARIO}.",
    ]
    if ctx.link_loja:
        linhas.append(f"Para pedir: {ctx.link_loja}")
    return _resposta("\n".join(linhas), "promocao")


def _nao_confirmo(ctx: Contexto) -> dict:
    return _resposta("Eu não consigo confirmar pedido, pagamento nem reserva por aqui 🙏 Quem confirma é a equipe. "
                     f"{CHAMAR_ATENDENTE}", "confirmacao")


def _saudacao_texto(cliente: Optional[dict]) -> str:
    cliente = cliente or {}
    nome = (cliente.get("nome") or "").strip().split(" ")[0]
    tratamento = nomes.normalizar(cliente.get("tratamento"))
    prefixo = {"irmao": "irmão ", "irma": "irmã "}.get(tratamento, "")
    if nome:
        return f"Paz do Senhor, {prefixo}{nome}! 🙏"
    return "Paz do Senhor! Seja bem-vindo(a) ao EMAÚS 🙏"


# ---------------------------------------------------------------- entrada
def responder(mensagem: str, contexto: Contexto, cliente: Optional[dict] = None, saudar: bool = False) -> dict:
    """Responde uma mensagem. `saudar`: 1ª mensagem do dia deste cliente."""
    t = nomes.normalizar(mensagem)
    resposta = _classificar(t, contexto)
    so_saudacao = resposta["intencao"] == "saudacao"
    # Pergunta de origem do nome: a 1ª frase é a resposta (regra do dono), sem saudação antes.
    if (saudar or so_saudacao) and resposta["intencao"] not in ("origem_nome",):
        cumprimento = _saudacao_texto(cliente)
        resposta["texto"] = cumprimento if so_saudacao else f"{cumprimento} {resposta['texto']}"
        if so_saudacao:
            resposta["texto"] += (" Como posso te ajudar? Posso mandar o cardápio, o horário, o link para pedir ou "
                                  "para reservar mesa. Para falar com uma pessoa, escreva *atendente*.")
    return resposta


def _classificar(t: str, ctx: Contexto) -> dict:
    if not t:
        return _resposta(SAIDA_SEM_RESPOSTA, "fora_do_escopo")
    if re.search(r"\b\d{4} ?\d{4} ?\d{4} ?\d{4}\b", t) or _tem(t, *CARTAO):
        return _resposta("Por segurança, nunca peça nem mande dados de cartão por aqui 🙏 "
                         "O pagamento é feito no site ou na entrega.", "cartao")
    if _tem(t, *HUMANO):
        return _resposta("Sinto muito por isso 🙏 Vou chamar um atendente da casa para te ajudar agora.",
                         "humano", humano=True)
    if _tem(t, *ATENDENTE):
        return _resposta("Claro 🙏 Vou chamar um atendente da casa para te ajudar.", "humano", humano=True)
    promo = _tem(t, *PROMO)
    if promo and _tem(t, *PROMO_PROBLEMA):
        return _resposta("Sinto muito por isso 🙏 Vou chamar um atendente da casa para te ajudar agora.",
                         "humano", humano=True)
    if _tem(t, *STATUS_PEDIDO):
        # O texto vem das rotas (precisa do banco e do telefone): bot.rotas.status_do_pedido.
        return _resposta("Vou consultar o seu pedido 🙏", "status_pedido")
    if _tem(t, *ORACAO):
        return _resposta("Fica com Deus, de coração 🙏 Se quiser conversar com alguém da casa, "
                         "é só me dizer que eu chamo um atendente.", "acolhimento")
    for padroes, funcao in ((CONFIRMAR, _nao_confirmo), (RESERVA, _reserva), (PAGAMENTO, _pagamento)):
        if _tem(t, *padroes):
            return funcao(ctx)
    if promo:  # antes dos lanches: "sou o Pedro e ganhei uma carta"
        return _promocao(ctx)

    achados = nomes.achar_na_frase(t, _nomes_conhecidos(ctx))
    pergunta_origem = _tem(t, *ORIGEM)
    pergunta_ingrediente = _tem(t, *INGREDIENTE)
    if achados and all(ctx.excluido(n) for n in achados):
        return _resposta("Não encontrei esse lanche no nosso cardápio 🙏 Quer que eu te mande o cardápio de hoje?",
                         "lanche_nao_encontrado")
    achados = [n for n in achados if not ctx.excluido(n)]
    if achados:
        if pergunta_origem and not pergunta_ingrediente:
            if len(achados) > 1 and all(nomes.nome_base(n).startswith("salomao") for n in achados):
                return _origem_salomao(ctx, achados)
            return _origem(ctx, achados[0])
        if _tem(t, *PRECO):
            return _preco(ctx, achados[0])
        return _ingredientes(ctx, achados[0])
    if pergunta_origem and _tem(t, r"\b(chama|nome|lanche)\b"):
        return _nao_encontrado(t)

    if _tem(t, *PROMO_GERAL) and not _tem(t, *BATATA, *CARDAPIO):
        agora = (ctx.agora or datetime.now(LOCAL_TZ)).astimezone(LOCAL_TZ)
        if PROMO_INICIO <= agora < PROMO_FIM:
            return _promocao(ctx)

    for padroes, funcao in ((HORARIO, _horario), (RECOMENDA, _recomendacao), (BEBIDA, _bebidas)):
        if _tem(t, *padroes):
            return funcao(ctx)
    if _tem(t, *BATATA):
        return _resposta("A batata de bonificação vale para pedidos feitos direto com a gente, pelo site ou pelo "
                         f"WhatsApp 🍟 {_link(ctx)}", "batata")
    if _tem(t, *PRECO) or _tem(t, *CARDAPIO):
        return _cardapio(ctx)
    if _tem(t, *PEDIDO):
        return _pedido(ctx)
    if _tem(t, *DESPEDIDA):
        return _resposta("Deus abençoe! Até a próxima 🙏", "despedida")
    if _tem(t, *SAUDACAO):
        return _resposta("", "saudacao")
    return _resposta(SAIDA_SEM_RESPOSTA, "fora_do_escopo")
