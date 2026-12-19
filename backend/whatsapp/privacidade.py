"""LGPD: guardar só o mínimo da conversa do WhatsApp.

- Do nome do perfil fica só o primeiro nome.
- Número de cartão e CPF escritos pelo cliente não vão para o banco.
"""
import re
from typing import Optional

_CARTAO = re.compile(r"(?<!\d)\d(?:[ .-]?\d){13,18}(?!\d)")
_CPF = re.compile(r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")
# Sem a pontuação completa: só sai se vier depois da palavra CPF ou se os dígitos verificadores baterem.
_CPF_SOLTO = re.compile(r"(?i)(\bcpf\b\D{0,12})?(?<!\d)(\d{3}[ .]?\d{3}[ .]?\d{3}[ .-]?\d{2})(?!\d)")


def _luhn(digitos: str) -> bool:
    soma = 0
    for i, d in enumerate(reversed(digitos)):
        n = int(d) * (2 if i % 2 else 1)
        soma += n - 9 if n > 9 else n
    return soma % 10 == 0


def _cpf_valido(digitos: str) -> bool:
    if len(set(digitos)) == 1:
        return False
    for n in (9, 10):
        resto = sum(int(d) * (n + 1 - i) for i, d in enumerate(digitos[:n])) * 10 % 11 % 10
        if resto != int(digitos[n]):
            return False
    return True


def _tira_cpf_solto(m) -> str:
    if m.group(1) or _cpf_valido(re.sub(r"\D", "", m.group(2))):
        return (m.group(1) or "") + "[CPF removido]"
    return m.group()


def texto_minimo(texto: Optional[str]) -> Optional[str]:
    """Texto que pode ser guardado: cartão (14 a 19 dígitos válidos) e CPF, com ou sem pontos, saem."""
    if not texto:
        return texto
    texto = _CARTAO.sub(lambda m: "[cartão removido]" if _luhn(re.sub(r"\D", "", m.group())) else m.group(), texto)
    return _CPF_SOLTO.sub(_tira_cpf_solto, _CPF.sub("[CPF removido]", texto))


def primeiro_nome(nome: Optional[str]) -> Optional[str]:
    partes = (nome or "").split()
    return partes[0][:40] if partes else None
