"""Sessão que se renova sozinha para as telas fixas (Cozinha, Bar, Churrasqueira).

Só os perfis de KIOSK_ROLES recebem, no login, além do token de acesso (que
vence em 12 h), um token de renovação:
  - é um valor aleatório; no banco (coleção `sessions`) fica só o hash SHA-256;
  - cada uso em POST /api/auth/refresh troca o token por um novo (o antigo
    deixa de valer) e empurra o vencimento para 30 dias depois;
  - ou seja: enquanto a tela estiver aberta, ela se renova; parada por 30 dias,
    vence e pede login.

Para derrubar as sessões de um usuário (botão "Desconectar telas" ou troca de
senha), o servidor aumenta `users.token_version` e revoga as sessões dele:
os tokens de acesso antigos passam a dar 401 (o `tv` deles não bate mais) e a
renovação é recusada.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

KIOSK_ROLES = ("kitchen", "bar", "grill")
KIOSK_ACCESS_TOKEN_MINUTES = 12 * 60
REFRESH_IDLE_DAYS = 30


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


async def create(db, user: dict, now: Optional[datetime] = None) -> str:
    """Abre uma sessão para o usuário e devolve o token de renovação (só agora)."""
    now = now or datetime.now(timezone.utc)
    token = secrets.token_urlsafe(48)
    await db.sessions.insert_one({
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "token_hash": _hash(token),
        "token_version": token_version(user),
        "created_at": now,
        "last_used_at": now,
        "expires_at": now + timedelta(days=REFRESH_IDLE_DAYS),
        "revoked_at": None,
    })
    return token


async def rotate(db, token: str, now: Optional[datetime] = None) -> Tuple[Optional[dict], Optional[str]]:
    """Troca o token de renovação por um novo. Devolve (sessão, token novo) ou (None, None)."""
    if not isinstance(token, str) or not token:
        return None, None
    now = now or datetime.now(timezone.utc)
    old_hash = _hash(token)
    session = await db.sessions.find_one({"token_hash": old_hash, "revoked_at": None}, {"_id": 0})
    expires = _utc(session.get("expires_at")) if session else None
    if not session or not expires or expires <= now:
        return None, None
    new = secrets.token_urlsafe(48)
    # Filtro no hash antigo: dois pedidos com o mesmo token não renovam duas vezes.
    result = await db.sessions.update_one(
        {"id": session["id"], "token_hash": old_hash, "revoked_at": None},
        {"$set": {"token_hash": _hash(new), "last_used_at": now,
                  "expires_at": now + timedelta(days=REFRESH_IDLE_DAYS)}},
    )
    if result.modified_count != 1:
        return None, None
    return session, new


async def revoke(db, token: str, now: Optional[datetime] = None) -> bool:
    if not isinstance(token, str) or not token:
        return False
    result = await db.sessions.update_one(
        {"token_hash": _hash(token), "revoked_at": None},
        {"$set": {"revoked_at": now or datetime.now(timezone.utc)}},
    )
    return result.modified_count == 1


async def revoke_user(db, user_id: str, now: Optional[datetime] = None) -> int:
    result = await db.sessions.update_many(
        {"user_id": user_id, "revoked_at": None},
        {"$set": {"revoked_at": now or datetime.now(timezone.utc)}},
    )
    return result.modified_count
