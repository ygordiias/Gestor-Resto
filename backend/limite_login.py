"""Limite de tentativas do login (POST /api/auth/login e /api/login).

Com usuário previsível (ana.emaus), o login aberto na internet precisa de freio:
- conta + IP: 5 tentativas em 15 min; na 5ª errada, essa conta fica bloqueada naquele IP
  por 15 min. Quem está no restaurante não é bloqueado por alguém de fora;
- conta, somando os IPs: 30 em 15 min (ataque espalhado);
- IP, somando as contas: 50 em 15 min. É alto porque o salão inteiro sai pelo mesmo IP.

A tentativa é contada ANTES de conferir a senha (pedidos simultâneos não furam o limite).
Login certo zera a conta e devolve a tentativa ao IP. No banco (coleção `login_attempts`)
ficam só hashes com a SECRET_KEY, nunca o usuário nem o IP, e o TTL apaga tudo depois.
"""
import hashlib
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

JANELA = timedelta(minutes=15)
LIMITE_CONTA_IP = 5
LIMITE_CONTA = 30
LIMITE_IP = 50
MENSAGEM = "Muitas tentativas de entrar. Tente de novo em {min} min."


def _utc(value) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _h(segredo: str, texto: str) -> str:
    return hashlib.sha256(f"{segredo}:{texto}".encode()).hexdigest()[:32]


def chaves(segredo: str, login_key: str, ip: str) -> List[Tuple[str, int]]:
    conta = _h(segredo, f"conta:{login_key}")
    rede = _h(segredo, f"ip:{ip}")
    return [(f"conta_ip:{conta}:{rede}", LIMITE_CONTA_IP), (f"conta:{conta}", LIMITE_CONTA), (f"ip:{rede}", LIMITE_IP)]


async def _contar(db, chave: str, limite: int, agora: datetime) -> Optional[int]:
    """Soma a tentativa. Devolve os minutos de bloqueio se passou do limite, senão None."""
    await db.login_attempts.delete_one({"_id": chave, "expires_at": {"$lte": agora}})
    for _ in range(3):
        try:
            doc = await db.login_attempts.find_one_and_update(
                {"_id": chave}, {"$inc": {"count": 1}, "$setOnInsert": {"expires_at": agora + JANELA}},
                upsert=True, return_document=True)
            break
        except DuplicateKeyError:  # duas primeiras tentativas ao mesmo tempo
            continue
    else:
        raise HTTPException(status_code=503, detail="Não foi possível conferir agora. Tente de novo.")
    usadas = int(doc.get("count") or 0)
    if usadas > limite:
        return max(1, int((_utc(doc["expires_at"]) - agora).total_seconds() // 60) + 1)
    if usadas == limite:  # a última que cabe: o bloqueio conta a partir dela
        await db.login_attempts.update_one({"_id": chave, "count": usadas}, {"$set": {"expires_at": agora + JANELA}})
    return None


async def reservar(db, segredo: str, login_key: str, ip: str, agora: Optional[datetime] = None) -> List[str]:
    """Conta a tentativa nas três chaves. Bloqueado: HTTP 429 (sem dizer se a conta existe)."""
    agora = agora or datetime.now(timezone.utc)
    lista = chaves(segredo, login_key or "-", ip or "-")
    bloqueio = [m for chave, limite in lista if (m := await _contar(db, chave, limite, agora))]
    if bloqueio:
        raise HTTPException(status_code=429, detail=MENSAGEM.format(min=min(max(bloqueio), 15)))
    return [c for c, _ in lista]


async def acertou(db, reservadas: List[str]) -> None:
    """Login certo: zera a conta e devolve a tentativa ao IP."""
    for chave in reservadas:
        if chave.startswith("ip:"):
            await db.login_attempts.update_one({"_id": chave}, {"$inc": {"count": -1}})
        else:
            await db.login_attempts.delete_one({"_id": chave})
