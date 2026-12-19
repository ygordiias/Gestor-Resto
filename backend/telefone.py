"""Telefone brasileiro: validação do pedido online e máscara para logs. Sem banco aqui."""
import re

MSG_OBRIGATORIO = "Informe seu WhatsApp ou telefone com DDD, ex.: (16) 99999-9999"
MSG_INVALIDO = "Confira o telefone: use o DDD e o número, ex.: (16) 99999-9999"

# DDDs em uso no Brasil (a mesma lista está em frontend/src/lib/telefone.js).
DDDS = frozenset(
    "11 12 13 14 15 16 17 18 19 21 22 24 27 28 31 32 33 34 35 37 38 41 42 43 44 45 46 47 48 49 51 53 54 55 "
    "61 62 63 64 65 66 67 68 69 71 73 74 75 77 79 81 82 83 84 85 86 87 88 89 91 92 93 94 95 96 97 98 99".split())
# Celular: 9 dígitos começando com 9. Fixo: 8 dígitos começando de 2 a 5.
_NUMERO = re.compile(r"9\d{8}|[2-5]\d{7}")


def normalizar(valor) -> str:
    """Só os dígitos, com DDD e sem o 55. ValueError com a mensagem para o cliente."""
    digitos = re.sub(r"\D", "", valor, flags=re.ASCII) if isinstance(valor, str) else ""
    if not digitos:
        raise ValueError(MSG_OBRIGATORIO)
    if len(digitos) in (12, 13) and digitos.startswith("55"):
        digitos = digitos[2:]
    if digitos[:2] not in DDDS or not _NUMERO.fullmatch(digitos[2:]):
        raise ValueError(MSG_INVALIDO)
    return digitos


def mascarar(valor) -> str:
    """Para logs: "(16) 9****-8683". O que não parece telefone vira só "****"."""
    digitos = re.sub(r"\D", "", str(valor or ""))
    if len(digitos) in (12, 13) and digitos.startswith("55"):
        digitos = digitos[2:]
    if len(digitos) == 11:
        return f"({digitos[:2]}) {digitos[2]}****-{digitos[-4:]}"
    if len(digitos) == 10:
        return f"({digitos[:2]}) ****-{digitos[-4:]}"
    return "****"
