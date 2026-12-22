"""Identificação das contas: usuário curto (ex.: ana.emaus) ou e-mail, sem diferenciar maiúsculas.

- `username`: gravado já em minúsculas, sem acento. Formato: letras e números separados
  por ponto, de 3 a 40 caracteres (ana.emaus, joao.silva.emaus, ana2.emaus).
- `email_key`: o e-mail em minúsculas, para achar a conta sem depender de como o e-mail
  foi digitado no cadastro. Contas antigas sem `email_key` ainda são achadas (seção
  `find_by_login`), e `scripts/migrar_usuarios.py --aplicar` preenche o campo.
- E-mail é opcional: o cadastro precisa de usuário ou de e-mail.
"""
import re
import unicodedata
from typing import Optional

SUFIXO = "emaus"
MAX_USERNAME = 40
_USERNAME_RE = re.compile(r"^[a-z0-9]+(\.[a-z0-9]+)*$")
# Contas antigas sem email_key: na falta do índice, compara em memória (são poucas contas).
LEGADO_LIMITE = 1000


class ContaError(ValueError):
    """Erro de validação; a mensagem vai para o usuário."""


def _sem_acento(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in base if not unicodedata.combining(c))


def chave(texto) -> str:
    """O que a pessoa digitou no campo "Usuário", pronto para comparar."""
    return _sem_acento(texto.strip()).lower() if isinstance(texto, str) else ""


def email_key(email) -> Optional[str]:
    email = email.strip().lower() if isinstance(email, str) else ""
    return email or None


def normalizar_username(valor) -> Optional[str]:
    """Usuário limpo e conferido, ou None se veio vazio. Inválido: ContaError."""
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ContaError("Usuário inválido")
    nome = chave(valor)
    if not nome:
        return None
    if "@" in nome:
        raise ContaError("O usuário não pode ter @ (use o campo de e-mail)")
    if not 3 <= len(nome) <= MAX_USERNAME or not _USERNAME_RE.match(nome):
        raise ContaError(
            f"Usuário inválido: de 3 a {MAX_USERNAME} letras ou números, separados por ponto (ex.: ana.{SUFIXO})")
    return nome


def normalizar_email(valor) -> Optional[str]:
    """E-mail limpo, ou None se veio vazio. Inválido: ContaError."""
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ContaError("E-mail inválido")
    email = valor.strip()
    if not email:
        return None
    if "@" not in email or len(email) > 254 or " " in email:
        raise ContaError("E-mail inválido")
    return email


def sugerir(nome: str, ocupados) -> str:
    """Usuário sugerido a partir do nome: primeiro nome + .emaus; repetido: ana2.emaus, ana3.emaus…"""
    partes = re.findall(r"[a-z0-9]+", chave(nome))
    base = (partes[0] if partes else "usuario")[:MAX_USERNAME - len(SUFIXO) - 4]
    if len(base) < 2:
        base = (base + "usuario")[:7]
    ocupados = {chave(o) for o in ocupados if o}
    candidato = f"{base}.{SUFIXO}"
    n = 2
    while candidato in ocupados:
        candidato = f"{base}{n}.{SUFIXO}"
        n += 1
    return candidato


async def find_by_login(db, login, projection=None) -> Optional[dict]:
    """Conta pelo usuário curto ou pelo e-mail, sem diferenciar maiúsculas."""
    projection = projection or {"_id": 0}
    key = chave(login)
    if not key:
        return None
    if "@" not in key:
        return await db.users.find_one({"username": key}, projection)
    user = await db.users.find_one({"email_key": key}, projection)
    if user:
        return user
    # Contas anteriores ao campo email_key (antes de rodar migrar_usuarios.py).
    user = await db.users.find_one({"email": {"$in": [login.strip(), key]}}, projection)
    if user:
        return user
    legado = await db.users.find({"email_key": {"$exists": False}}, {"_id": 0, "id": 1, "email": 1}).to_list(LEGADO_LIMITE)
    achado = next((u for u in legado if email_key(u.get("email")) == key), None)
    return await db.users.find_one({"id": achado["id"]}, projection) if achado else None


async def conferir_unicos(db, username: Optional[str], email: Optional[str], ignorar_id: Optional[str] = None) -> None:
    """Usuário e e-mail não podem repetir em outra conta. E-mail vazio não conta."""
    outro = {"id": {"$ne": ignorar_id}} if ignorar_id else {}
    if username and await db.users.find_one({"username": username, **outro}, {"_id": 0, "id": 1}):
        raise ContaError("Usuário já usado por outra conta")
    if email:
        dono = await find_by_login(db, email, {"_id": 0, "id": 1})
        if dono and dono.get("id") != ignorar_id:
            raise ContaError("E-mail já usado por outra conta")
