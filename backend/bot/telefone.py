"""Telefone brasileiro: comparar números escritos de jeitos diferentes.

Regra (dono, 08/12/2026): normalizar antes de comparar: só números, com ou sem
+55, com ou sem o 9º dígito do celular. "+55 (16) 99999-0000", "16999990000",
"5516999990000" e "(16) 9999-0000" são o mesmo telefone.

A chave é (DDD, últimos 8 dígitos). Sem DDD, compara só os 8 dígitos.
"""
import re
from typing import Optional, Tuple


def so_numeros(telefone: Optional[str]) -> str:
    return re.sub(r"\D", "", telefone or "")


def chave(telefone: Optional[str]) -> Optional[Tuple[Optional[str], str]]:
    """(DDD ou None, últimos 8 dígitos), ou None se não parece telefone."""
    digitos = so_numeros(telefone).lstrip("0")
    if digitos.startswith("55") and len(digitos) in (12, 13):
        digitos = digitos[2:]
    if len(digitos) in (10, 11):        # DDD + 8 ou 9 dígitos
        return digitos[:2], digitos[-8:]
    if len(digitos) in (8, 9):          # sem DDD
        return None, digitos[-8:]
    return None


def mesmo_telefone(a: Optional[str], b: Optional[str]) -> bool:
    ka, kb = chave(a), chave(b)
    if not ka or not kb or ka[1] != kb[1]:
        return False
    return ka[0] is None or kb[0] is None or ka[0] == kb[0]
