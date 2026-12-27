"""Sessão que se renova sozinha, para todos os perfis (antes: só Cozinha, Bar e Churrasqueira).

No login, além do token de acesso (vence em 12 h), vem um token de renovação:
  - é um valor aleatório; no banco (coleção `sessions`) fica só o hash SHA-256;
  - cada uso em POST /api/auth/refresh troca o token por um novo e empurra o
    vencimento para 30 dias depois. Enquanto a tela estiver aberta, ela se renova;
    parada por 30 dias, vence e pede login;
  - o token anterior ainda vale por GRACE_SECONDS depois da troca. Se a resposta
    se perder na rede, a tela repete com o token antigo e recebe um par novo, em vez
    de cair no login. Passado esse tempo, o antigo é recusado. No aparelho fixo
    (aparelhos.py) a folga é maior, porque o backend pode cair logo depois da troca
    e ninguém está ali para digitar código: o anterior vale até o aparelho usar o
    token novo pela primeira vez (confirmar_uso) ou por DEVICE_GRACE, o que vier
    primeiro. Desconectar o aparelho recusa os dois na hora.

Para derrubar as sessões de um usuário ("Desconectar telas", troca de senha ou
desativação), o servidor aumenta `users.token_version` e revoga as sessões dele:
os tokens de acesso antigos passam a dar 401 (o `tv` deles não bate mais) e a
renovação é recusada.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

# Telas fixas: hoje só usado para saber quem é tela de setor; todos renovam.
KIOSK_ROLES = ("kitchen", "bar", "grill")
ACCESS_TOKEN_MINUTES = 12 * 60
KIOSK_ACCESS_TOKEN_MINUTES = ACCESS_TOKEN_MINUTES  # nome antigo
REFRESH_IDLE_DAYS = 30
GRACE_SECONDS = 60
DEVICE_GRACE = timedelta(hours=24)
PREFIXO_APARELHO = "device:"  # o mesmo de aparelhos.PREFIXO


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _utc(value) -> Optional[datetime]:
    """O MongoDB devolve datas sem fuso (em UTC)."""
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def is_kiosk(user: dict) -> bool:
    return (user or {}).get("role") in KIOSK_ROLES


def token_version(user: dict) -> int:
    try:
        return int((user or {}).get("token_version") or 0)
    except (TypeError, ValueError):
        return 0


async def create(db, user: dict, now: Optional[datetime] = None, idle_days: int = REFRESH_IDLE_DAYS) -> str:
    """Abre uma sessão para o usuário e devolve o token de renovação (só agora).
    `idle_days`: quantos dias parada até vencer (aparelho fixo: aparelhos.SESSAO_DIAS)."""
    now = now or datetime.now(timezone.utc)
    token = secrets.token_urlsafe(48)
    await db.sessions.insert_one({
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "token_hash": _hash(token),
        "token_version": token_version(user),
        "created_at": now,
        "last_used_at": now,
        "expires_at": now + timedelta(days=idle_days),
        "idle_days": idle_days,
        "revoked_at": None,
    })
    return token


def _anterior_ainda_vale(session: dict, now: datetime) -> bool:
    aparelho = str(session.get("user_id") or "").startswith(PREFIXO_APARELHO)
    folga = DEVICE_GRACE if aparelho else timedelta(seconds=GRACE_SECONDS)
    trocado = _utc(session.get("rotated_at"))
    return bool(trocado) and trocado >= now - folga


def id_de_uso(refresh_token: str) -> str:
    """Liga o token de acesso à troca em que ele nasceu, sem revelar o token de renovação."""
    return _hash("uso:" + refresh_token)[:32]


async def confirmar_uso(db, user_id: str, uso_id: str) -> None:
    """O token novo chegou e foi usado: o anterior deixa de valer na hora."""
    await db.sessions.update_one({"user_id": user_id, "uso_id": uso_id, "revoked_at": None}, {"$unset": {"prev_hash": ""}})


async def rotate(db, token: str, now: Optional[datetime] = None, repetir: bool = True) -> Tuple[Optional[dict], Optional[str]]:
    """Troca o token de renovação por um novo. Devolve (sessão, token novo) ou (None, None).

    O token logo anterior também é aceito (resposta perdida na rede): ver _anterior_ainda_vale."""
    if not isinstance(token, str) or not token:
        return None, None
    now = now or datetime.now(timezone.utc)
    old_hash = _hash(token)
    session = await db.sessions.find_one({"token_hash": old_hash, "revoked_at": None}, {"_id": 0})
    if session:
        change = {"prev_hash": old_hash, "rotated_at": now}
    else:
        session = await db.sessions.find_one({"prev_hash": old_hash, "revoked_at": None}, {"_id": 0})
        if session and not _anterior_ainda_vale(session, now):
            session = None
        change = {}  # na tolerância: o prazo não é estendido
    expires = _utc(session.get("expires_at")) if session else None
    if not session or not expires or expires <= now:
        return None, None
    new = secrets.token_urlsafe(48)
    # Filtro no hash atual: dois pedidos com o mesmo token não renovam duas vezes ao mesmo tempo.
    result = await db.sessions.update_one(
        {"id": session["id"], "token_hash": session["token_hash"], "revoked_at": None},
        {"$set": {"token_hash": _hash(new), "uso_id": id_de_uso(new), "last_used_at": now,
                  "expires_at": now + timedelta(days=int(session.get("idle_days") or REFRESH_IDLE_DAYS)), **change}},
    )
    if result.modified_count != 1:
        # Outra janela trocou no mesmo instante: o token enviado agora é o anterior. Tenta mais uma vez.
        return await rotate(db, token, now, repetir=False) if repetir else (None, None)
    return session, new


async def revoke(db, token: str, now: Optional[datetime] = None) -> bool:
    if not isinstance(token, str) or not token:
        return False
    result = await db.sessions.update_one(
        {"$or": [{"token_hash": _hash(token)}, {"prev_hash": _hash(token)}], "revoked_at": None},
        {"$set": {"revoked_at": now or datetime.now(timezone.utc)}},
    )
    return result.modified_count == 1


async def revoke_user(db, user_id: str, now: Optional[datetime] = None) -> int:
    result = await db.sessions.update_many(
        {"user_id": user_id, "revoked_at": None},
        {"$set": {"revoked_at": now or datetime.now(timezone.utc)}},
    )
    return result.modified_count
