"""Juntar comandas e mover pedidos entre mesas (Fase 3.4). Regras puras, sem banco.

Regras (definidas pelo dono em 06/12/2026):
- Juntar comandas e juntar mesas: só caixa e admin. Transferir mesa (cliente
  mudou de lugar): caixa, admin e garçom.
- Juntar comanda com pagamento parcial: os pagamentos vão junto para a comanda
  de destino, cada um marcando de onde veio.
- Taxas diferentes (uma com 10% e outra sem): bloqueia até igualar.
- O Nº do pedido que vale é o da comanda de destino. A comanda de origem sai da
  coleção `orders` (não conta em venda, fechamento nem relatório) e fica
  arquivada inteira em `merged_orders`.
"""
import order_billing as billing


class MoveError(billing.BillingError):
    pass


def label(order: dict) -> str:
    parts = []
    if order.get("tab_number") is not None:
        parts.append(f"comanda {order['tab_number']}")
    if order.get("table_number") is not None:
        parts.append(f"mesa {order['table_number']}")
    if order.get("order_number") is not None:
        parts.append(f"Nº {order['order_number']}")
    return " · ".join(parts) or "pedido"


def fee_label(order: dict) -> str:
    pct = billing.service_fee_pct(order)
    return "sem taxa" if not pct else f"com {pct:g}%"


def check_mergeable(source: dict, target: dict) -> None:
    if source["id"] == target["id"]:
        raise MoveError("Escolha outra comanda para juntar", 400)
    for order in (source, target):
        if order.get("is_closed"):
            raise MoveError(f"A {label(order)} já está fechada", 409)
        if order.get("status") == "cancelled":
            raise MoveError(f"A {label(order)} está cancelada", 409)
        if not billing.is_salon(order):
            raise MoveError("Só dá para juntar comandas do salão (mesa, comanda ou balcão)", 409)
        if billing.cents(order.get("discount")):
            raise MoveError(f"A {label(order)} tem desconto no pedido inteiro: retire antes de juntar", 409)
    if billing.service_fee_pct(source) != billing.service_fee_pct(target):
        raise MoveError(
            f"Taxas diferentes: {label(source)} {fee_label(source)} e {label(target)} {fee_label(target)}. "
            "Iguale a taxa nas duas antes de juntar.", 409)


def merge(source: dict, target: dict, user: dict, now_iso: str) -> dict:
    """Junta `source` em `target` (os dois já conferidos). Devolve o target novo."""
    origin = {"order_id": source["id"], "order_number": source.get("order_number"),
              "tab_number": source.get("tab_number"), "table_number": source.get("table_number")}
    merged = dict(target)
    merged["items"] = list(target.get("items") or []) + [
        {**item, "moved_from": origin} for item in source.get("items") or []]
    merged["partial_payments"] = list(target.get("partial_payments") or []) + [
        {**p, "moved_from": origin} for p in source.get("partial_payments") or []]
    merged["paid_amount"] = billing.money(billing.paid_cents(target) + billing.paid_cents(source))
    merged.update(billing.totals(merged))
    merged["merged_orders"] = list(target.get("merged_orders") or []) + [{
        **origin, "merged_at": now_iso, "merged_by_id": user.get("id"), "merged_by_name": user.get("name"),
        "items": len(source.get("items") or []), "total": source.get("total"),
        "paid_amount": source.get("paid_amount", 0),
    }]
    merged.pop("split_plan", None)  # o que falta pagar mudou: dividir de novo
    if not merged.get("waiter_id") and source.get("waiter_id"):
        merged["waiter_id"], merged["waiter_name"] = source["waiter_id"], source.get("waiter_name")
    return merged


def table_move_plan(source_orders: list, target_orders: list, *, merge_tables: bool) -> dict:
    """Como os pedidos abertos da mesa de origem vão para a de destino.

    Devolve {"move": [ids que só trocam de mesa], "merge": [(id_origem, id_destino)]}.
    Uma mesa não mistura comanda física com pedido sem comanda (regra do lançamento).
    """
    if not source_orders:
        raise MoveError("A mesa de origem não tem pedidos abertos", 409)
    if target_orders and not merge_tables:
        raise MoveError("A mesa de destino está ocupada: use Juntar mesas (caixa)", 409)
    src_tabs = [o for o in source_orders if o.get("tab_number") is not None]
    src_plain = [o for o in source_orders if o.get("tab_number") is None]
    dst_tabs = [o for o in target_orders if o.get("tab_number") is not None]
    dst_plain = [o for o in target_orders if o.get("tab_number") is None]
    if (src_tabs and dst_plain) or (src_plain and dst_tabs):
        raise MoveError("Uma mesa usa comandas físicas e a outra não: junte as comandas uma a uma", 409)
    plan = {"move": [o["id"] for o in src_tabs], "merge": []}
    if src_plain and dst_plain:
        for o in src_plain:
            check_mergeable(o, dst_plain[0])
            plan["merge"].append((o["id"], dst_plain[0]["id"]))
    else:
        plan["move"] += [o["id"] for o in src_plain]
    return plan
