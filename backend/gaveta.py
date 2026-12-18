"""Contagem da gaveta no fechamento do caixa.

O operador informa o dinheiro contado; o sistema mostra a diferença para o esperado e exige
justificativa quando houver diferença. Tudo fica no relatório e no histórico do caixa.
"""
CONTADO_MAX_CENTAVOS = 10_000_000_00  # R$ 10 milhões: acima disso é erro de digitação
JUSTIFICATIVA_MIN = 5
JUSTIFICATIVA_MAX = 500


class GavetaError(ValueError):
    pass


def contado_em_centavos(valor) -> int:
    """Dinheiro contado (número ou texto "123,45"); obrigatório e não negativo."""
    if valor is None or valor == "" or isinstance(valor, bool):
        raise GavetaError("Informe o dinheiro contado na gaveta")
    if isinstance(valor, str):
        valor = valor.strip().replace("R$", "").strip()
        valor = valor.replace(".", "").replace(",", ".") if "," in valor else valor
    try:
        centavos = round(float(valor) * 100)
    except (TypeError, ValueError):
        raise GavetaError("Dinheiro contado inválido")
    if centavos < 0 or centavos > CONTADO_MAX_CENTAVOS or centavos != centavos:
        raise GavetaError("Dinheiro contado inválido")
    return centavos


def fmt(centavos: int) -> str:
    sinal = "-" if centavos < 0 else ""
    reais, cent = divmod(abs(centavos), 100)
    return f"{sinal}R$ {reais:,}".replace(",", ".") + f",{cent:02d}"


def conferir(contado: int, esperado: int, justificativa) -> dict:
    """Campos da contagem para o relatório; diferença sem justificativa é recusada."""
    diferenca = contado - esperado
    texto = " ".join(justificativa.split())[:JUSTIFICATIVA_MAX] if isinstance(justificativa, str) else ""
    if diferenca and len(texto) < JUSTIFICATIVA_MIN:
        tipo = "sobra" if diferenca > 0 else "falta"
        raise GavetaError(f"Há {tipo} de {fmt(abs(diferenca))} na gaveta: escreva a justificativa")
    return {
        "counted_cash": round(contado / 100, 2),
        "cash_difference": round(diferenca / 100, 2),
        "difference_justification": texto if diferenca else (texto or None),
    }


def linha_historico(reg: dict) -> dict:
    rep = reg.get("closing_report") or {}
    dez = rep.get("service_fee_removed") or {}
    pend = rep.get("delivery_change_pending") or {}
    return {
        "id": reg.get("id"), "opened_at": reg.get("opened_at"), "closed_at": reg.get("closed_at"),
        "opened_by": reg.get("opened_by"), "closed_by": reg.get("closed_by"),
        "total_sales": rep.get("total_sales", reg.get("total_sales")),
        "expected_cash": rep.get("expected_cash", reg.get("final_amount")),
        "counted_cash": rep.get("counted_cash"), "cash_difference": rep.get("cash_difference"),
        "difference_justification": rep.get("difference_justification"),
        "service_fee_removed_total": dez.get("total", 0), "service_fee_removed_count": dez.get("count", 0),
        "delivery_change_pending_count": pend.get("count", 0),
    }
