"""Tirar os 10% de serviço de uma comanda do salão (sem chamar gerente, com motivo).

Quem tira, quando, a comanda, o valor e o motivo ficam no pedido (`service_fee_removal`) e no
histórico `service_fee_removals`, que alimenta a lista "10% retirados" do fechamento do caixa.
Enquanto a comanda não fecha, dá para devolver os 10% (`restored_at` no histórico).
Só presencial: online, delivery e NostFood não têm 10% (order_billing.is_salon).
"""
import uuid
from datetime import datetime, timezone

import order_billing as billing

MOTIVOS = {
    "cliente_recusou": "Cliente não quis pagar",
    "demora": "Demora no atendimento",
    "reclamacao": "Reclamação do cliente",
    "funcionario": "Consumo de funcionário",
    "outro": "Outro",
}
TEXTO_MAX = 200


class TaxaError(billing.BillingError):
    pass


def motivo(data) -> dict:
    """{"code", "label", "text"} validado; "outro" exige o texto."""
    data = data if isinstance(data, dict) else {}
    code = data.get("reason_code")
    if code not in MOTIVOS:
        raise TaxaError("Escolha o motivo para tirar os 10%", 422)
    text = data.get("reason_text")
    text = " ".join(text.split())[:TEXTO_MAX] if isinstance(text, str) else ""
    if code == "outro" and not text:
        raise TaxaError("Escreva o motivo (\"Outro\")", 422)
    return {"code": code, "label": MOTIVOS[code], "text": text or None}


def pagamentos_parciais_ativos(order: dict) -> list:
    return [p for p in order.get("partial_payments") or [] if p.get("status") != "reversed"]


def checar_retirada(order: dict) -> None:
    if not billing.is_salon(order):
        raise TaxaError("10% só existe em pedido presencial (delivery e online não cobram)", 400)
    if order.get("is_comp"):
        raise TaxaError("Pedido inteiro já está em cortesia/permuta", 409)
    if order.get("service_fee_removal") or not billing.service_fee_pct(order):
        raise TaxaError("Esta comanda já está sem os 10%", 409)
    if not billing.fee_base_cents(billing.active_items(order)):
        raise TaxaError("Esta comanda não tem 10% a tirar", 409)
    if pagamentos_parciais_ativos(order):
        raise TaxaError("Já houve pagamento parcial: estorne antes de tirar os 10%", 409)


def rotulo_comanda(order: dict) -> str:
    if order.get("table_number") not in (None, ""):
        return f"Mesa {order['table_number']}"
    for campo in ("tab_number", "physical_tab_number", "order_number", "order_code"):
        if order.get(campo) not in (None, ""):
            return f"Comanda {order[campo]}"
    return "Comanda"


def registro(order: dict, valor: float, mot: dict, user: dict, register_id, agora: str = None) -> dict:
    agora = agora or datetime.now(timezone.utc).isoformat()
    return {
        "id": str(uuid.uuid4()), "order_id": order["id"], "order_label": rotulo_comanda(order),
        "amount": round(float(valor or 0), 2), "percentage": billing.service_fee_pct(order),
        "reason_code": mot["code"], "reason_label": mot["label"], "reason_text": mot["text"],
        "removed_by_id": user.get("id"), "removed_by_name": user.get("name"), "removed_at": agora,
        "register_id": register_id, "restored_at": None, "restored_by_name": None,
    }


def resumo_do_caixa(retiradas: list, pedidos_por_id: dict) -> dict:
    """Lista "10% retirados" do fechamento: só as que não foram devolvidas e de pedido não cancelado."""
    itens = []
    for r in retiradas:
        if r.get("restored_at"):
            continue
        pedido = pedidos_por_id.get(r.get("order_id")) or {}
        if pedido.get("status") == "cancelled":
            continue
        motivo_txt = r.get("reason_label") or ""
        if r.get("reason_text"):
            motivo_txt = f"{motivo_txt}: {r['reason_text']}" if r.get("reason_code") != "outro" else r["reason_text"]
        itens.append({"order_id": r.get("order_id"), "order_label": r.get("order_label"),
                      "amount": round(float(r.get("amount") or 0), 2), "by": r.get("removed_by_name"),
                      "at": r.get("removed_at"), "reason": motivo_txt,
                      "order_closed": bool(pedido.get("is_closed"))})
    itens.sort(key=lambda x: x.get("at") or "")
    return {"count": len(itens), "total": round(sum(i["amount"] for i in itens), 2), "items": itens}
