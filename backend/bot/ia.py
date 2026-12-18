"""Conversa geral pela API do Claude: DESLIGADA por padrão.

Só é usada quando nenhuma regra fixa cobre a mensagem (intenção
"fora_do_escopo") e só se as duas condições valerem:
  1. ANTHROPIC_API_KEY no .env do backend;
  2. "IA ligada" na tela do bot (settings "bot".ia_ativa).
Origem do nome, preço, horário e passagem para humano NUNCA passam por aqui.

Para ligar: `pip install anthropic` no backend (não está no requirements.txt
de propósito, para não mudar o deploy enquanto a IA estiver desligada),
ANTHROPIC_API_KEY no .env e o interruptor na tela. Modelo: BOT_CLAUDE_MODEL
(padrão claude-opus-5-5). Qualquer falha devolve None e o bot responde pela
regra ("posso te mandar o cardápio ou chamar um atendente").
"""
import logging
import os
from typing import Optional

from . import nomes
from .cerebro import Contexto

logger = logging.getLogger("bot")

MODELO_PADRAO = "claude-opus-5-5"
PERSONA = (nomes.PASTA / "persona_emaus.md").read_text(encoding="utf-8")
REGRAS_IA = """
Você está no WhatsApp do EMAÚS. Responda em português do Brasil, em no máximo 3 frases curtas.
Use SOMENTE os dados do Gestor abaixo para preço, ingredientes, disponibilidade e horário.
Se o dado não estiver aqui, diga que vai confirmar com a equipe. Nunca invente.
Não conte histórias bíblicas dos lanches: isso é respondido por outra parte do sistema.
Nunca confirme pedido, pagamento nem reserva: pedido é pelo link da loja e reserva pelo link das reservas.
A casa não vende bebida alcoólica: nunca ofereça.
Nunca peça dados de cartão. Reclamação, cancelamento, reembolso ou alergia: diga que vai chamar um atendente.
"""


def chave_configurada() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


def modelo() -> str:
    return os.environ.get("BOT_CLAUDE_MODEL", "").strip() or MODELO_PADRAO


def _dados_do_gestor(ctx: Contexto) -> str:
    linhas = [f"Horário: {ctx.horario or 'não informado'}"
              + ("" if ctx.aberto is None else (" (aberto agora)" if ctx.aberto else " (fechado agora)"))
              + (f"; {ctx.quando}" if ctx.quando else ""),
              f"Link da loja: {ctx.link_loja or 'não informado (diga: peça pelo nosso site)'}",
              f"Link das reservas: {ctx.link_reservas or 'não informado'}",
              "Cardápio (nome | preço | disponível | descrição):"]
    for p in sorted(ctx.produtos, key=lambda p: p.get("name") or ""):
        linhas.append(f"- {p.get('name')} | R$ {float(p.get('price') or 0):.2f} | "
                      f"{'sim' if p.get('is_available') is not False else 'não'} | {p.get('description') or ''}")
    return "\n".join(linhas)


async def responder(mensagem: str, ctx: Contexto, ativa: bool) -> Optional[str]:
    """Texto da IA, ou None (desligada, sem chave, sem SDK, recusa ou erro)."""
    if not (ativa and chave_configurada()):
        return None
    try:
        import anthropic
    except ImportError:
        logger.warning("[BOT] IA ligada, mas o pacote anthropic não está instalado; respondendo pela regra")
        return None
    client = anthropic.AsyncAnthropic(timeout=30.0)
    try:
        resposta = await client.beta.messages.create(
            model=modelo(),
            max_tokens=2048,
            output_config={"effort": "low"},
            # Recusa do modelo principal: a API refaz no modelo de reserva padrão.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=[
                {"type": "text", "text": PERSONA + REGRAS_IA, "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": _dados_do_gestor(ctx)},
            ],
            messages=[{"role": "user", "content": mensagem}],
        )
    except anthropic.RateLimitError:
        logger.warning("[BOT] IA: limite de uso atingido; respondendo pela regra")
        return None
    except anthropic.APIStatusError as exc:
        logger.warning("[BOT] IA: erro %s da API; respondendo pela regra", exc.status_code)
        return None
    except anthropic.APIConnectionError:
        logger.warning("[BOT] IA: sem conexão com a API; respondendo pela regra")
        return None
    if resposta.stop_reason == "refusal":
        return None
    texto = " ".join(b.text for b in resposta.content if b.type == "text").strip()
    return texto or None
