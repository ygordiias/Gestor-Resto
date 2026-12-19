"""Lote da cozinha: cada envio de itens tem o próprio horário.

O cronômetro do KDS (cor e som de atrasado) conta de `sent_to_kitchen_at`, gravado pelo servidor
no momento do envio, e não da abertura da mesa/comanda nem do horário do app de delivery. Itens
mandados juntos têm o mesmo horário: é ele que forma o lote nas telas (frontend/src/lib/kitchenBatches.js).

Item antigo, sem o campo: usa `created_at` do item e, na falta dele, o do pedido, marcado como
estimado. Nada é reescrito no banco.

"Pronto": `ready_at`, também do servidor, quando o item fica pronto no KDS. É a base do futuro
relatório de tempo de preparo. Item sem o campo (antigo, de balcão ou baixado pela plataforma)
não foi medido e fica fora da conta.
"""
from datetime import datetime, timezone
from typing import Iterable, Optional

FIELD = "sent_to_kitchen_at"
READY = "ready_at"


def stamp(items: Iterable[dict], now_iso: Optional[str] = None) -> None:
    """Marca os itens de um envio com o mesmo horário. Balcão não vai para o KDS e fica sem."""
    now_iso = now_iso or datetime.now(timezone.utc).isoformat()
    for item in items:
        if not item.get("counter_item"):
            item[FIELD] = now_iso
            item.pop(READY, None)  # nunca vale o que veio na requisição


def mark_status(item: dict, new_status: str, now_iso: Optional[str] = None) -> None:
    """Grava a hora de "pronto" na mudança de status feita no KDS.

    Vale a primeira vez: repetir "pronto" ou entregar depois não muda a hora. Item entregue
    direto, sem passar por "pronto", usa a hora da entrega. Voltar para novo/em preparo apaga a
    hora, porque o item não estava pronto."""
    if item.get("counter_item"):
        return
    if new_status in ("ready", "delivered"):
        item.setdefault(READY, now_iso or datetime.now(timezone.utc).isoformat())
    elif new_status in ("pending", "preparing"):
        item.pop(READY, None)


def batch_ready_at(items: Iterable[dict]) -> Optional[str]:
    """Hora em que o lote ficou pronto: a do último item. None enquanto falta algum (ou sem medição)."""
    times = [i.get(READY) for i in items if i.get("status") != "cancelled"]
    return max(times) if times and all(times) else None


def sent_at(order: dict, item: dict) -> tuple:
    """(horário do envio, é estimado?) para relatórios de tempo: a mesma regra das telas."""
    if item.get(FIELD):
        return item[FIELD], False
    return item.get("created_at") or order.get("created_at"), True
