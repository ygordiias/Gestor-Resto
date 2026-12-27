"""Gancho do WhatsApp: "seu pedido está pronto". DESLIGADO por padrão (WHATSAPP_AVISO_PRONTO).

Só envia com as duas chaves ligadas: WHATSAPP_BOT_ENABLED (o bot) e WHATSAPP_AVISO_PRONTO (este aviso).
Regra da Meta: texto livre só até 24 h depois da última mensagem DO CLIENTE. Por isso o aviso vai só para
quem já conversou com o bot nesse prazo; fora dele é preciso um modelo aprovado (plano de entregas, M6).

Nunca levanta erro: falha no aviso não pode travar o KDS. O log não tem telefone nem nome.
"""
import asyncio
import logging
import os
from datetime import datetime, timezone

import andamento
from bot import telefone as tel
from whatsapp import atendimento, meta

logger = logging.getLogger(__name__)
_em_andamento = set()


def ligado() -> bool:
    return meta.ligado() and os.environ.get("WHATSAPP_AVISO_PRONTO", "").strip().lower() == "true"


def texto(order: dict) -> str:
    fim = "e vai sair para a entrega" if andamento.e_entrega(order) else "Pode vir retirar no balcão"
    juncao = " " if andamento.e_entrega(order) else ". "
    return f"Paz! Seu pedido {order.get('order_code') or ''} está pronto{juncao}{fim} 🙏".replace("  ", " ")


async def _conversa_na_janela(db, telefone: str, agora: datetime):
    desde = (agora - atendimento.JANELA_META).isoformat()
    conversas = await db.whatsapp_conversas.find(
        {"ultima_msg_cliente_at": {"$gte": desde}, "simulada": {"$ne": True}}, {"_id": 0}).to_list(None)
    return next((c for c in conversas if tel.mesmo_telefone(c.get("wa_id"), telefone)), None)


async def avisar_pronto(db, order: dict) -> str:
    """Devolve "desligado", "sem_conversa", "repetido", "erro" ou o status do envio."""
    if not ligado():
        return "desligado"
    try:
        agora = datetime.now(timezone.utc)
        conversa = await _conversa_na_janela(db, order.get("customer_phone"), agora)
        if not conversa:
            return "sem_conversa"
        # Uma vez por pedido, mesmo que a cozinha desmarque e marque PRONTO de novo.
        marcado = await db.orders.update_one({"id": order["id"], "ready_notice_at": None},
                                             {"$set": {"ready_notice_at": agora.isoformat()}})
        if marcado.modified_count != 1:
            return "repetido"
        msg = await atendimento._enviar(db, conversa, texto(order), "bot", agora, intencao="pedido_pronto")
        logger.info("[AVISO] pedido %s pronto: %s", order.get("order_code"), msg["status"])
        return msg["status"]
    except Exception as exc:  # noqa: BLE001 - o aviso é extra
        logger.warning("[AVISO] pedido pronto não avisado (%s)", type(exc).__name__)
        return "erro"


def ao_mudar(db, antes: str, order: dict) -> None:
    """Chamado pelo KDS depois de gravar. Só pedido do site que acabou de ficar pronto."""
    if not ligado() or not andamento.do_site(order) or antes == "ready" or andamento.etapa(order) != "ready":
        return
    tarefa = asyncio.create_task(avisar_pronto(db, order))  # em segundo plano: a Meta pode demorar
    _em_andamento.add(tarefa)
    tarefa.add_done_callback(_em_andamento.discard)
