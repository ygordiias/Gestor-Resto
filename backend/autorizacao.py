"""Autorização das ações protegidas do caixa: só com o PIN de um administrador.

Quem já está logado como admin ou superadmin não digita PIN: basta o motivo.
Os outros perfis chamam um administrador, que digita o PIN (4 a 6 números).

- No usuário fica só `pin_hash`: bcrypt de um HMAC do PIN com a SECRET_KEY. O PIN
  nunca vai para log, resposta da API ou aviso. Trocar a SECRET_KEY obriga a criar
  os PINs de novo.
- O PIN não diz de quem é: o servidor compara com o de cada admin ativo, fora do
  laço principal (bcrypt é lento). Por isso ele é único entre os admins ativos.
- MAX_ERROS erros bloqueiam o aparelho por BLOQUEIO e avisam o superadmin. Como o
  código do aparelho vem do navegador, há também um teto por conta logada.
- Transição: enquanto nenhum admin ativo tiver PIN, vale o e-mail e a senha do
  administrador. O primeiro PIN criado desliga isso de vez (settings/authorization).
"""
import asyncio
import hashlib
import hmac
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

import permissoes
from pymongo.errors import DuplicateKeyError

import contas

ADMIN_ROLES = ("admin", "superadmin")
PIN_RE = re.compile(r"[0-9]{4,6}")
MAX_ERROS = 5                      # por aparelho
MAX_ERROS_CONTA = 10               # por conta logada, somando os aparelhos
BLOQUEIO = timedelta(minutes=5)
JANELA_ERROS = timedelta(minutes=30)  # sem erro novo nesse tempo, a contagem zera
SETTINGS_ID = "authorization"
PRIVATE_USER_FIELDS = ("password", "pin_hash")
# Sai do usuário quando ele deixa de ser admin ativo: outro pode ter criado o mesmo PIN nesse meio-tempo.
PIN_FIELDS = ("pin_hash", "pin_set_at")

logger = logging.getLogger(__name__)
S = None  # módulo server (db, senhas, socket); definido em register()


# ---------------------------------------------------------------- PIN
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _digest(pin: str) -> str:
    return hmac.new(S.SECRET_KEY.encode(), f"pin:{pin}".encode(), hashlib.sha256).hexdigest()


def pin_valido(pin) -> bool:
    return isinstance(pin, str) and PIN_RE.fullmatch(pin) is not None


def pin_obvio(pin: str) -> bool:
    """Todos iguais (0000) ou em sequência (1234, 4321)."""
    passos = {int(b) - int(a) for a, b in zip(pin, pin[1:])}
    return passos in ({0}, {1}, {-1})


def _dono_do_pin(admins: list, pin: str) -> Optional[dict]:
    digest = _digest(pin)
    dono = None
    for admin in admins:  # sempre todos: o tempo de resposta não conta quem acertou
        if S.verify_password(digest, admin["pin_hash"]):
            dono = dono or admin
    return dono


def is_admin(user: dict) -> bool:
    return (user or {}).get("role") in ADMIN_ROLES


def user_view(user: dict) -> dict:
    """Usuário para a API: sem senha nem hash do PIN; admin leva `has_pin`.
    `codigos`: tudo o que a pessoa abre agora (modelo + liberados − retirados)."""
    view = {k: v for k, v in user.items() if k not in PRIVATE_USER_FIELDS and k != "_id"}
    view["codigos"] = sorted(permissoes.codigos(user))
    if is_admin(user):
        view["has_pin"] = bool(user.get("pin_hash"))
    return view


async def _admins_com_pin() -> list:
    admins = await S.db.users.find(
        {"role": {"$in": list(ADMIN_ROLES)}, "is_active": {"$ne": False}, "pin_hash": {"$exists": True}},
        {"_id": 0, "id": 1, "name": 1, "role": 1, "pin_hash": 1}).to_list(None)
    return [a for a in admins if a.get("pin_hash")]


async def so_pin() -> bool:
    """False só na transição: nenhum PIN foi criado ainda e vale e-mail e senha."""
    doc = await S.db.settings.find_one({"_id": SETTINGS_ID}, {"_id": 0})
    return bool((doc or {}).get("pin_only")) or bool(await _admins_com_pin())


# ---------------------------------------------------------------- tentativas
def _chaves(user: dict, device_id) -> list:
    """[(chave, limite)]. Sem código de aparelho, o limite menor vale para a conta."""
    aparelho = device_id.strip() if isinstance(device_id, str) else ""
    if not aparelho or len(aparelho) > 100:
        return [(f"conta:{user['id']}", MAX_ERROS)]
    codigo = hashlib.sha256(aparelho.encode()).hexdigest()[:32]
    return [(f"aparelho:{codigo}", MAX_ERROS), (f"conta:{user['id']}", MAX_ERROS_CONTA)]


async def _contar(chave: str, limite: int) -> int:
    """Conta a tentativa ANTES de conferir o PIN (pedidos simultâneos não furam o limite).
    Devolve quantas ainda cabem depois desta; levanta 429 se já estava bloqueado."""
    agora = _now()
    await S.db.pin_attempts.delete_one({"_id": chave, "expires_at": {"$lte": agora}})
    for _ in range(3):
        try:
            doc = await S.db.pin_attempts.find_one_and_update(
                {"_id": chave},
                {"$inc": {"count": 1}, "$setOnInsert": {"expires_at": agora + JANELA_ERROS}},
                upsert=True, return_document=True)
            break
        except DuplicateKeyError:  # duas primeiras tentativas ao mesmo tempo
            continue
    else:
        raise HTTPException(status_code=503, detail="Não foi possível conferir agora. Tente de novo.")
    usadas = int(doc.get("count") or 0)
    if usadas > limite:
        falta = max(1, int((_utc(doc["expires_at"]) - agora).total_seconds() // 60) + 1)
        raise HTTPException(status_code=429, detail=f"Muitos erros de autorização. Tente de novo em {min(falta, 5)} min.")
    prazo = BLOQUEIO if usadas == limite else JANELA_ERROS
    # Só a tentativa mais nova acerta o prazo (outra pode ter chegado depois desta).
    await S.db.pin_attempts.update_one({"_id": chave, "count": usadas}, {"$set": {"expires_at": agora + prazo}})
    return limite - usadas


async def _reservar(user: dict, device_id) -> tuple:
    chaves = _chaves(user, device_id)
    restam = [await _contar(chave, limite) for chave, limite in chaves]
    return [c for c, _ in chaves], min(restam)


async def _zerar(chaves: list) -> None:
    for chave in chaves:
        await S.db.pin_attempts.delete_one({"_id": chave})


async def _avisar_bloqueio(user: dict, what: str) -> None:
    aviso = {"id": str(uuid.uuid4()), "type": "pin_blocked", "created_at": _now(), "action": what,
             "user_id": user.get("id"), "user_name": user.get("name"), "seen_by": []}
    await S.db.security_alerts.insert_one(dict(aviso))
    logger.warning("[PIN] bloqueado por excesso de erros: conta %s (%s)", user.get("id"), what)
    await S.sio.emit("pin_blocked", _alerta_view(aviso), room=S.socket_codigo_room("aparelhos"))


def _alerta_view(aviso: dict) -> dict:
    return {"id": aviso["id"], "type": aviso["type"], "action": aviso.get("action"),
            "user_name": aviso.get("user_name"), "created_at": _utc(aviso["created_at"]).isoformat()}


async def _recusar(user: dict, what: str, restam: int, mensagem: str):
    if restam <= 0:
        await _avisar_bloqueio(user, what)
        raise HTTPException(status_code=429, detail=f"{mensagem}. Aparelho bloqueado por 5 minutos.")
    raise HTTPException(status_code=403, detail=f"{mensagem}. Restam {restam} tentativa(s).")


# ---------------------------------------------------------------- autorização
async def autorizar(current_user: dict, data: dict, what: str) -> dict:
    """Devolve o administrador que autorizou `what`, ou levanta 403/428/429.

    `data`: {pin, device_id}; na transição, {admin_email, admin_password, device_id}.
    """
    data = data if isinstance(data, dict) else {}
    pin_only = await so_pin()
    if is_admin(current_user):
        if pin_only and not current_user.get("pin_hash"):
            raise HTTPException(status_code=428, detail="Crie seu PIN de autorização para continuar")
        return current_user
    if not pin_only:
        return await _autorizar_com_senha(current_user, data, what)

    pin = data.get("pin")
    if not pin:
        if data.get("admin_password"):
            raise HTTPException(status_code=403, detail="Agora a autorização é só com PIN. Atualize a página (F5).")
        raise HTTPException(status_code=403, detail=f"{what}: precisa do PIN do administrador")
    if not pin_valido(pin):
        raise HTTPException(status_code=400, detail="O PIN tem de 4 a 6 números")
    admins = await _admins_com_pin()
    if not admins:
        raise HTTPException(status_code=403, detail="Nenhum administrador tem PIN. Peça para um deles entrar e criar o dele.")
    chaves, restam = await _reservar(current_user, data.get("device_id"))
    admin = await asyncio.to_thread(_dono_do_pin, admins, pin)
    if not admin:
        await _recusar(current_user, what, restam, "PIN incorreto")
    await _zerar(chaves)
    return admin


async def _autorizar_com_senha(current_user: dict, data: dict, what: str) -> dict:
    # admin_email: usuário curto ou e-mail do administrador (o nome do campo é o do #34).
    email, senha = data.get("admin_email"), data.get("admin_password")
    email = email.strip() if isinstance(email, str) else ""
    if not email or not isinstance(senha, str) or not senha:
        raise HTTPException(status_code=403, detail=f"{what}: só com autorização do administrador")
    chaves, restam = await _reservar(current_user, data.get("device_id"))
    admin = await contas.find_by_login(S.db, email)
    ok = (admin and is_admin(admin) and admin.get("is_active", True) is not False
          and await asyncio.to_thread(S.verify_password, senha, admin.get("password", "")))
    if not ok:
        await _recusar(current_user, what, restam, "Administrador ou senha inválidos")
    await _zerar(chaves)
    return admin


# ---------------------------------------------------------------- rotas
def build_router(require_role, UserRole, get_current_user) -> APIRouter:
    router = APIRouter()
    admin_only = require_role([UserRole.ADMIN])
    superadmin_only = require_role([])  # o superadmin sempre passa; os outros, nunca

    @router.get("/authorization/mode")
    async def authorization_mode(current_user: dict = Depends(get_current_user)):
        """O que o diálogo pede: "pin" ou, só na transição, "password"."""
        return {"mode": "pin" if await so_pin() else "password"}

    @router.put("/auth/pin")
    async def save_my_pin(data: dict, current_user: dict = Depends(admin_only)):
        """Cria ou troca o próprio PIN. Body: {pin, password}: a senha da conta impede que
        alguém crie um PIN num computador que o admin deixou aberto."""
        pin = data.get("pin")
        if not pin_valido(pin):
            raise HTTPException(status_code=400, detail="O PIN tem de 4 a 6 números")
        if pin_obvio(pin):
            raise HTTPException(status_code=400, detail="PIN fácil demais: evite números iguais ou em sequência")
        senha = data.get("password")
        if not isinstance(senha, str) or not senha:
            raise HTTPException(status_code=400, detail="Digite a senha da sua conta")
        chave = f"senha:{current_user['id']}"
        restam = await _contar(chave, MAX_ERROS)
        if not await asyncio.to_thread(S.verify_password, senha, current_user.get("password", "")):
            raise HTTPException(status_code=403, detail=f"Senha incorreta. Restam {restam} tentativa(s).")
        await _zerar([chave])

        async def repetido() -> bool:
            outros = [a for a in await _admins_com_pin() if a["id"] != current_user["id"]]
            return bool(await asyncio.to_thread(_dono_do_pin, outros, pin))

        if await repetido():
            raise HTTPException(status_code=409, detail="Escolha outro PIN")
        novo = await asyncio.to_thread(S.get_password_hash, _digest(pin))
        saved = await S.db.users.update_one(
            {"id": current_user["id"], "role": {"$in": list(ADMIN_ROLES)}, "is_active": {"$ne": False}},
            {"$set": {"pin_hash": novo, "pin_set_at": _now().isoformat()}})
        if saved.matched_count != 1:
            raise HTTPException(status_code=403, detail="Só administrador ativo tem PIN")
        if await repetido():  # dois admins gravaram o mesmo PIN ao mesmo tempo
            await S.db.users.update_one({"id": current_user["id"], "pin_hash": novo},
                                        {"$unset": {f: "" for f in PIN_FIELDS}})
            raise HTTPException(status_code=409, detail="Escolha outro PIN")
        # Desliga de vez a autorização por e-mail e senha.
        await S.db.settings.update_one({"_id": SETTINGS_ID}, {"$set": {"pin_only": True}}, upsert=True)
        logger.info("[PIN] criado ou trocado pela conta %s", current_user["id"])
        return {"message": "PIN salvo", "has_pin": True}

    @router.delete("/users/{user_id}/pin")
    async def reset_pin(user_id: str, current_user: dict = Depends(superadmin_only)):
        """Superadmin zera o PIN de um admin, que cria outro no próximo acesso."""
        target = await S.db.users.find_one({"id": user_id}, {"_id": 0})
        if not target:
            raise HTTPException(status_code=404, detail="Usuário não encontrado")
        await S.db.users.update_one({"id": user_id}, {"$unset": {f: "" for f in PIN_FIELDS}})
        logger.info("[PIN] da conta %s zerado por %s", user_id, current_user["id"])
        return {"message": "PIN zerado", "has_pin": False}

    @router.get("/security-alerts")
    async def list_alerts(current_user: dict = Depends(superadmin_only)):
        """Bloqueios por erro de PIN que este superadmin ainda não viu."""
        rows = await S.db.security_alerts.find(
            {"seen_by": {"$ne": current_user["id"]}}, {"_id": 0}).sort("created_at", -1).to_list(50)
        return [_alerta_view(r) for r in rows]

    @router.post("/security-alerts/seen")
    async def mark_alerts_seen(current_user: dict = Depends(superadmin_only)):
        await S.db.security_alerts.update_many({"seen_by": {"$ne": current_user["id"]}},
                                               {"$addToSet": {"seen_by": current_user["id"]}})
        return {"message": "Avisos vistos"}

    return router


def register(api_router: APIRouter, server_module) -> None:
    global S
    S = server_module
    api_router.include_router(build_router(S.require_role, S.UserRole, S.get_current_user))
