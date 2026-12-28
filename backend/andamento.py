"""Andamento do pedido para o cliente (página /pedir/acompanhar) e a saída para entrega.

Etapas: pending (recebido) → preparing (em preparo) → ready (pronto) → out_for_delivery (saiu para
entrega, só entrega) → delivered; ou cancelled. A cozinha muda o status dos ITENS; o do pedido só
muda no fechamento, então enquanto está aberto o andamento vem dos itens (sem os de balcão, como a
lata que o caixa põe na embalagem). Pedido do site só com itens de balcão não tem preparo: já está pronto.

No item, "delivered" quer dizer SERVIDO pelo KDS: numa entrega, o pedido ainda está na loja. Por isso
entrega só mostra "Entregue" depois da volta do motoboy ou do fechamento no caixa.
Saída gravada no pedido: delivery_out_at, delivery_out_by_id, delivery_out_by_name.
"""
from typing import Optional


def e_entrega(order: Optional[dict]) -> bool:
    return (order or {}).get("delivery_type") == "delivery"


def do_site(order: Optional[dict]) -> bool:
    return bool(order) and order.get("source") == "online" and order.get("origin") == "web" \
        and not order.get("external_source")


def saiu(order: Optional[dict]) -> bool:
    # delivery_cash: pedido em dinheiro que saiu antes de existir o delivery_out_at.
    return bool((order or {}).get("delivery_out_at") or (order or {}).get("delivery_cash"))


def etapa(order: dict) -> str:
    if order.get("is_closed") or order.get("status") == "cancelled":
        return order.get("status") or "pending"
    if e_entrega(order) and saiu(order):
        return "out_for_delivery"
    items = [i for i in order.get("items", []) if i.get("status") != "cancelled"]
    prepared = [i for i in items if not i.get("counter_item")]
    if items and not prepared and do_site(order):
        return "ready"
    statuses = {i.get("status") for i in prepared or items}
    if not statuses:
        return order.get("status") or "pending"
    if statuses == {"delivered"} and not e_entrega(order):
        return "delivered"
    if statuses <= {"ready", "delivered"}:
        return "ready"
    return "preparing" if statuses & {"preparing", "ready", "delivered"} else "pending"


def campos_da_saida(user: dict, agora: str) -> dict:
    return {"delivery_out_at": agora, "delivery_out_by_id": user.get("id"), "delivery_out_by_name": user.get("name")}
