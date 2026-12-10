"""Pontos de aviso das reservas (ex.: WhatsApp para o operador e para o cliente).

Hoje só registram no log, sem dados pessoais: as telas da equipe já recebem
o evento `reservations_updated` pelo Socket.IO. Depois do PR do WhatsApp
oficial (#21), o envio entra aqui, sem mexer nas rotas.

Nunca levantam erro: falha no aviso não pode impedir a reserva.
"""
import logging

logger = logging.getLogger(__name__)


async def on_new_pending(reservation: dict) -> None:
    """Pedido novo da página pública (status pendente)."""
    try:
        logger.info("[RESERVA] novo pedido pendente para %s %s (%s pessoas)",
                    reservation.get("date"), reservation.get("time"), reservation.get("people"))
    except Exception:  # pragma: no cover
        pass


async def on_status_change(reservation: dict, old_status: str, new_status: str) -> None:
    """Aprovada, recusada, chegou, cancelada ou não compareceu."""
    try:
        logger.info("[RESERVA] %s: %s -> %s", reservation.get("id"), old_status, new_status)
    except Exception:  # pragma: no cover
        pass
