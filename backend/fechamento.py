"""Quem fechou o pedido, o aviso de "já fechado" e o status dos itens no fechamento.

- Todo fechamento grava `closed_by_id` e `closed_by_name`. Pedido antigo não tem o nome: vale o
  de quem recebeu o pagamento final ou confirmou a volta do motoboy.
- Fechar o pedido entrega os itens. Antes só o pedido virava "delivered": o item ficava como a
  cozinha deixou ("preparing") e, como pedido fechado some do KDS, ninguém mais podia marcar
  (caso EM-0011, 30/12/2026). O status que a cozinha tinha deixado fica em `status_before_close`.
"""
from datetime import datetime, timezone
from typing import Optional

from order_numbers import SAO_PAULO

NOME_DA_PLATAFORMA = {"nostfood": "NostFood"}


def por(user: dict) -> dict:
    """Campos de quem fechou, para gravar junto com is_closed."""
    return {"closed_by_id": user.get("id"), "closed_by_name": user.get("name")}


def quem_fechou(order: dict) -> Optional[str]:
    if order.get("status") == "cancelled":
        nome = order.get("cancelled_by_name")
        return NOME_DA_PLATAFORMA.get(nome, nome)
    if order.get("closed_by_name"):
        return order["closed_by_name"]
    if (order.get("delivery_cash") or {}).get("returned_by_name"):
        return order["delivery_cash"]["returned_by_name"]
    if (order.get("not_received") or {}).get("by_name"):
        return order["not_received"]["by_name"]
    finais = [p for p in order.get("partial_payments") or [] if p.get("kind") == "final"]
    return finais[-1].get("created_by_name") if finais else None


def _local(quando) -> Optional[datetime]:
    if isinstance(quando, str):
        try:
            quando = datetime.fromisoformat(quando.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(quando, datetime):
        return None
    return (quando if quando.tzinfo else quando.replace(tzinfo=timezone.utc)).astimezone(SAO_PAULO)


def ja_fechado(order: dict, agora: Optional[datetime] = None) -> str:
    """"Já fechado por Carla às 21:43" (com a data, se não foi hoje)."""
    texto = "Já cancelado" if order.get("status") == "cancelled" else "Já fechado"
    nome = quem_fechou(order)
    if nome:
        texto += f" por {nome}"
    hora = _local(order.get("closed_at"))
    if hora:
        if hora.date() != _local(agora or datetime.now(timezone.utc)).date():
            texto += f" em {hora:%d/%m}"
        texto += f" às {hora:%H:%M}"
    return texto


def entregar_itens(items: list) -> list:
    """Marca como entregues os itens que saíram com o pedido (muda a própria lista e a devolve).

    Não grava `ready_at`: a cozinha não marcou "pronto", então o tempo de preparo não foi medido."""
    for item in items or []:
        if item.get("status") not in ("delivered", "cancelled"):
            item["status_before_close"] = item.get("status")
            item["status"] = "delivered"
    return items
