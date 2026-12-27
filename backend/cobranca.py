"""Forma de pagamento do pedido do site e o aviso de cobrança para a equipe (Caixa, comanda, motoboy).

O cliente escolhe ONLINE (só Pix, atrás de chave) ou NA ENTREGA/RETIRADA: crédito, débito, voucher (com a
bandeira) ou dinheiro. Não há cartão online. "pix" é o Pix na hora, com QR na maquininha, e continua
existindo com o Pix online ligado. "card" é de páginas antigas: aceito, mas o site não oferece mais.

O valor a cobrar é sempre calculado aqui: total menos o que já foi pago (order_billing.remaining_cents).
O aviso é sempre TEXTO completo: a equipe não depende de cor.
"""
import os
from typing import Optional

import order_billing as billing

PIX_ONLINE = "pix_online"
BANDEIRAS = {"alelo": "Alelo", "pluxee": "Pluxee/Sodexo", "vr": "VR", "ticket": "Ticket"}
FORMAS = {"credit": "Cartão de crédito", "debit": "Cartão de débito", "voucher": "Voucher", "cash": "Dinheiro",
          "pix": "Pix", "card": "Cartão", PIX_ONLINE: "Pix online"}
# Vira True só quando a Parte 2 (cobrança no Mercado Pago) existir: sem ela, a chave ligada por engano
# faria pedido "Pix online" sem QR Code.
PIX_ONLINE_PRONTO = False


class PagamentoError(ValueError):
    """Escolha inválida; a mensagem vai para o cliente."""


def pix_online_ligado() -> bool:
    return PIX_ONLINE_PRONTO and os.environ.get("PIX_ONLINE_ENABLED", "").strip().lower() == "true"


def conferir_escolha(forma, bandeira) -> Optional[str]:
    """Valida a forma escolhida no site. Devolve a bandeira do voucher (ou None)."""
    if forma == PIX_ONLINE and not pix_online_ligado():
        raise PagamentoError("O Pix pelo site não está disponível agora. Escolha outra forma de pagamento.")
    if forma not in FORMAS:
        raise PagamentoError("Escolha a forma de pagamento")
    if forma != "voucher":
        return None
    if bandeira not in BANDEIRAS:
        raise PagamentoError("Escolha a bandeira do voucher: Alelo, Pluxee/Sodexo, VR ou Ticket")
    return bandeira


def nome_da_forma(order: dict) -> str:
    forma = order.get("payment_method")
    if forma == "voucher":
        return f"Voucher {BANDEIRAS.get(order.get('voucher_brand'), '')}".strip()
    return FORMAS.get(forma) or "Não informada"


def _troco(order: dict, falta: int) -> tuple:
    para = billing.cents(order.get("change_for")) if order.get("change_for") else 0
    return (para, para - falta) if para > falta else (0, 0)


def aviso(order: dict) -> dict:
    """{"text", "amount", "collect"}: o que a equipe faz com o dinheiro deste pedido."""
    falta = max(0, billing.remaining_cents(order))
    forma, valor = order.get("payment_method"), billing.brl(falta)

    def sair(texto, cobrar=True):
        return {"text": texto, "amount": falta / 100 if cobrar else 0.0, "collect": cobrar}
    if order.get("status") == "cancelled":
        return sair("PEDIDO CANCELADO — NÃO COBRAR", False)
    if order.get("is_comp"):
        return sair("CORTESIA — NÃO COBRAR NADA DO CLIENTE", False)
    if falta == 0 or order.get("payment_status") == "paid" and order.get("is_closed"):
        return sair("PAGO VIA PIX — NÃO COBRAR NADA DO CLIENTE" if forma == PIX_ONLINE
                    else "PAGO — NÃO COBRAR NADA DO CLIENTE", False)
    if forma == PIX_ONLINE:
        if order.get("payment_status") == "paid":  # item somado depois do Pix
            return sair(f"COBRAR {valor} — diferença do pedido (o resto já foi pago via Pix)")
        if order.get("payment_status") == "expired":
            return sair(f"PIX VENCIDO — cobrar {valor} na entrega ou cancelar")
        return sair("PIX PENDENTE — aguardando pagamento", False)
    if forma == "cash":
        para, troco = _troco(order, falta)
        return sair(f"COBRAR {valor} — dinheiro, " + (
            f"levar troco para {billing.brl(para)} (troco {billing.brl(troco)})" if troco else "sem troco"))
    if forma == "voucher":
        return sair(f"COBRAR {valor} — voucher {BANDEIRAS.get(order.get('voucher_brand'), '(perguntar a bandeira)')}")
    detalhe = {"credit": "crédito na maquininha", "debit": "débito na maquininha", "pix": "Pix na maquininha",
               "card": "cartão na maquininha (perguntar crédito ou débito)"}.get(forma, "perguntar a forma de pagamento")
    return sair(f"COBRAR {valor} — {detalhe}")


def para_cliente(order: dict) -> str:
    """Linha "Pagamento" da página do pedido."""
    nome, a = nome_da_forma(order), aviso(order)
    if order.get("payment_method") == PIX_ONLINE:
        if order.get("payment_status") == "paid":
            return "Pix online · pagamento confirmado"
        return "Pix online · " + ("vencido" if order.get("payment_status") == "expired" else "aguardando pagamento")
    if not a["collect"]:
        return "Pago" if a["text"].startswith("PAGO") else nome
    texto = f"{nome}, na {'entrega' if order.get('delivery_type') == 'delivery' else 'retirada'}"
    para, troco = _troco(order, billing.cents(a["amount"])) if order.get("payment_method") == "cash" else (0, 0)
    return texto + (f" · troco para {billing.brl(para)} (troco {billing.brl(troco)})" if troco else "")


# ---------------------------------------------------------------- acerto do motoboy
ORDEM = ("cash", "credit", "debit", "voucher", "pix", "card", PIX_ONLINE)
METODOS = {"cash": "Dinheiro", "credit": "Crédito", "debit": "Débito", "voucher": "Voucher", "pix": "Pix na hora",
           "card": "Cartão (sem tipo)", PIX_ONLINE: "Pix online"}


def _linha(soma: dict, forma, bandeira, valor: int) -> None:
    chave = (forma, bandeira if forma == "voucher" else None)
    item = soma.setdefault(chave, [0, 0])
    item[0] += 1
    item[1] += valor


def _linhas(soma: dict) -> list:
    ordem = {f: i for i, f in enumerate(ORDEM)}
    return [{"method": f, "brand": b, "label": f"{METODOS.get(f, f)} {BANDEIRAS.get(b, '')}".strip(),
             "orders": n, "amount": billing.money(v)}
            for (f, b), (n, v) in sorted(soma.items(), key=lambda x: (ordem.get(x[0][0], 99), x[0][1] or ""))]


def a_receber(orders: list) -> list:
    """Uma linha por forma (voucher: por bandeira) do que está com o motoboy."""
    soma = {}
    for o in orders:
        a = aviso(o)
        if a["collect"]:
            _linha(soma, o.get("payment_method"), o.get("voucher_brand"), billing.cents(a["amount"]))
    return _linhas(soma)


def recebido(orders: list, payments: list) -> list:
    """Uma linha por forma do que já voltou, pelo pagamento registrado; dinheiro sem o troco."""
    soma, por_id = {}, {o["id"]: o for o in orders}
    pagos = {}
    for p in payments:
        pagos.setdefault(p["order_id"], []).append(p)
    for oid, lista in pagos.items():
        o = por_id[oid]
        troco = max(0, sum(billing.cents(p["amount"]) for p in lista) - billing.cents(o.get("total")))
        for p in lista:
            valor = billing.cents(p["amount"])
            if p["method"] == "cash":
                valor, troco = valor - min(valor, troco), max(0, troco - valor)
            marca = o.get("voucher_brand") if o.get("payment_method") == "voucher" else None
            _linha(soma, p["method"], marca, valor)
    return _linhas(soma)
