"""Troco do delivery do site pago em dinheiro ("troco para R$ X").

Saída: ao sair para entrega, o troco (troco para − total) sai da gaveta do caixa aberto.
Volta: quando o motoboy volta e o caixa confirma, entra o valor recebido do cliente e o
pedido fecha pago em dinheiro (entra no caixa, não no repasse de plataforma).
Cancelar a comanda com o motoboy na rua devolve o troco para a gaveta do caixa aberto (não houve
recebimento). Enquanto ele não volta, o valor do pedido não muda.
Sem confirmação, o troco fica pendente no fechamento e o "esperado na gaveta" desconta o
troco que saiu. Guardado no pedido em `delivery_cash`:
  {status: "out" | "returned", change_amount, change_for, total, out_at, out_by_name,
   out_register_id, returned_at, returned_by_name, return_register_id, received_amount}
"""
from typing import Optional


class TrocoError(ValueError):
    def __init__(self, msg, status_code=400):
        super().__init__(msg)
        self.status_code = status_code


def cents(v) -> int:
    return round(float(v or 0) * 100)


def elegivel(order: Optional[dict]) -> bool:
    """Pedido do próprio site, para entrega, pago em dinheiro na entrega."""
    return bool(order) and order.get("source") == "online" and order.get("origin") == "web" \
        and not order.get("external_source") and order.get("delivery_type") == "delivery" \
        and order.get("payment_method") == "cash"


def troco_centavos(order: dict) -> int:
    total = cents(order.get("total"))
    para = cents(order.get("change_for")) if order.get("change_for") else 0
    return max(0, para - total)


def recebido_centavos(order: dict) -> int:
    """O que o motoboy traz: o "troco para" (se houver troco) ou o total exato."""
    total = cents(order.get("total"))
    para = cents(order.get("change_for")) if order.get("change_for") else 0
    return para if para > total else total


def checar_saida(order: dict) -> None:
    if not elegivel(order):
        raise TrocoError("Só para pedido do site, para entrega, pago em dinheiro")
    if order.get("is_closed") or order.get("status") == "cancelled":
        raise TrocoError("Pedido já finalizado ou cancelado", 409)
    if order.get("is_comp"):
        raise TrocoError("Pedido marcado como cortesia não tem cobrança na entrega", 409)
    if order.get("delivery_cash"):
        raise TrocoError("A saída para entrega já foi registrada", 409)


def na_rua(order: Optional[dict]) -> bool:
    return ((order or {}).get("delivery_cash") or {}).get("status") == "out"


def checar_mudanca(order: dict) -> None:
    """O troco foi contado pelo total da saída: mudar o valor agora desencontraria a gaveta."""
    if na_rua(order):
        raise TrocoError("O motoboy saiu com o troco deste pedido. Confirme a volta ou cancele a comanda", 409)


def checar_volta(order: dict) -> None:
    dc = order.get("delivery_cash") or {}
    if dc.get("status") != "out":
        raise TrocoError("Registre primeiro a saída para entrega", 409)
    if order.get("is_closed"):
        raise TrocoError("Pedido já finalizado", 409)


def rotulo(order: dict) -> str:
    for campo in ("order_number", "order_code"):
        if order.get(campo) not in (None, ""):
            return f"Pedido {order[campo]}"
    return "Pedido do site"


def ajuste_e_pendentes(register_id: str, pedidos: list) -> tuple:
    """(ajuste em centavos no esperado da gaveta deste caixa, resumo dos trocos pendentes).

    - troco que saiu DESTE caixa e o motoboy ainda não voltou: sai do esperado;
    - troco que saiu de OUTRO caixa e voltou neste: soma (o pagamento já desconta o troco).
    """
    ajuste = 0
    itens = []
    for o in pedidos:
        dc = o.get("delivery_cash") or {}
        troco = cents(dc.get("change_amount"))
        if dc.get("status") == "out":
            itens.append({"order_id": o.get("id"), "label": rotulo(o), "customer": o.get("customer_name"),
                          "change": round(troco / 100, 2), "change_for": dc.get("change_for"),
                          "total": dc.get("total"), "out_at": dc.get("out_at"), "out_by": dc.get("out_by_name")})
            if dc.get("out_register_id") == register_id:
                ajuste -= troco
        elif dc.get("status") == "returned" and dc.get("return_register_id") == register_id \
                and dc.get("out_register_id") != register_id:
            ajuste += troco
    itens.sort(key=lambda i: i.get("out_at") or "")
    return ajuste, {"count": len(itens), "total": round(sum(i["change"] for i in itens), 2), "items": itens}
