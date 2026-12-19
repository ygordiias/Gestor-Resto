"""Lote da cozinha: cada envio de itens tem o próprio horário.

O cronômetro do KDS (cor e som de atrasado) conta de `sent_to_kitchen_at`, gravado pelo servidor
no momento do envio, e não da abertura da mesa/comanda nem do horário do app de delivery. Itens
mandados juntos têm o mesmo horário: é ele que forma o lote nas telas (frontend/src/lib/kitchenBatches.js).

Item antigo, sem o campo: usa `created_at` do item e, na falta dele, o do pedido, marcado como
estimado. Nada é reescrito no banco.
"""
from datetime import datetime, timezone
from typing import Iterable, Optional

FIELD = "sent_to_kitchen_at"


def stamp(items: Iterable[dict], now_iso: Optional[str] = None) -> None:
    """Marca os itens de um envio com o mesmo horário. Balcão não vai para o KDS e fica sem."""
    now_iso = now_iso or datetime.now(timezone.utc).isoformat()
    for item in items:
        if not item.get("counter_item"):
            item[FIELD] = now_iso


def sent_at(order: dict, item: dict) -> tuple:
    """(horário do envio, é estimado?) para relatórios de tempo: a mesma regra das telas."""
    if item.get(FIELD):
        return item[FIELD], False
    return item.get("created_at") or order.get("created_at"), True
