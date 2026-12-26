"""Aparelho fixo: o tablet da Cozinha, do Bar ou da Churrasqueira, sem login de pessoa.

- O superadmin cria o aparelho (nome e setor) e recebe um código de uso único, válido por
  10 min. O código é digitado no tablet em /ativar: a senha do superadmin nunca passa por ele.
- O aparelho não vence: a sessão dele se renova como a de todos (kiosk_sessions.py), mas sem
  o limite de 30 dias parado. O superadmin vê o último uso e desconecta na hora.
- O backend só aceita dele as rotas da tela do setor (ROTAS): pedidos abertos, status do
  item, observações e avisos de cancelado. O resto dá 403, inclusive fichas e tarefas.

No token, `sub` é "device:<id>" e `tv` é a versão do aparelho. Desconectar ou gerar código
novo aumenta a versão: o token antigo passa a dar 401 e a renovação é recusada.
No banco (coleção `devices`) fica só o hash do código, nunca o código.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

PREFIXO = "device:"
SETORES = {"kitchen": "Cozinha", "bar": "Bar", "grill": "Churrasqueira"}
CODIGO_VALIDADE = timedelta(minutes=10)
ALFABETO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # sem 0/O, 1/I/L
TAM_CODIGO = 8
MAX_NOME = 40
ULTIMO_USO_A_CADA = timedelta(minutes=5)  # não grava a cada requisição
SESSAO_DIAS = 3650  # o aparelho não vence; desconectar é pelo superadmin

# (método, caminho da rota no FastAPI). Só a tela do setor.
ROTAS = {
    ("GET", "/api/auth/me"),
    ("POST", "/api/devices/sair"),
    ("GET", "/api/orders/open"),
    ("PUT", "/api/orders/{order_id}/item/{item_id}/status"),
    ("POST", "/api/orders/{order_id}/observacao/{obs_id}/ciente"),
    ("POST", "/api/integrations/nostfood/pedidos/{order_id}/observacao/{obs_id}/ciente"),
    ("GET", "/api/integrations/nostfood/kds/cancelados"),
    ("POST", "/api/integrations/nostfood/pedidos/{order_id}/cancelamento/ciente"),
}

_confirmados = {}  # aparelho -> última troca de token já confirmada (evita gravar a cada requisição)
S = None  # módulo server; definido em register()


class AparelhoCreate(BaseModel):
    name: str
    sector: str


class AtivarRequest(BaseModel):
    code: str


class SairRequest(BaseModel):
    pin: str
    device_id: Optional[str] = None  # código do navegador, para contar os erros de PIN


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(value) -> Optional[datetime]:
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def limpar_codigo(code) -> str:
    return "".join(c for c in str(code or "").upper() if c.isalnum())


def _hash(code: str) -> str:
    return hashlib.sha256(limpar_codigo(code).encode()).hexdigest()


def novo_codigo() -> str:
    code = "".join(secrets.choice(ALFABETO) for _ in range(TAM_CODIGO))
    return f"{code[:4]}-{code[4:]}"


def e_aparelho(sub) -> bool:
    return isinstance(sub, str) and sub.startswith(PREFIXO)


def id_do_aparelho(sub: str) -> str:
    return sub[len(PREFIXO):]


def como_usuario(device: dict) -> dict:
    """O aparelho visto pelo resto do sistema: um usuário do perfil do setor."""
    return {"id": PREFIXO + device["id"], "name": device["name"], "role": device["sector"],
            "is_active": True, "is_device": True, "device_id": device["id"],
            "token_version": int(device.get("token_version") or 0)}


def view(device: dict) -> dict:
    def iso(v):
        v = _utc(v)
        return v.isoformat() if v else None
    return {"id": device["id"], "name": device["name"], "sector": device["sector"],
            "sector_label": SETORES.get(device["sector"], device["sector"]),
            "created_at": iso(device.get("created_at")), "created_by_name": device.get("created_by_name"),
            # Quem gerou o código usado na ativação (ele é digitado sem login).
            "activated_by_name": (device.get("activated_by_name") or device.get("created_by_name"))
            if device.get("activated_at") else None,
            "revoked_by_name": device.get("revoked_by_name"),
            "last_used_at": iso(device.get("last_used_at")), "revoked_at": iso(device.get("revoked_at")),
            "activated_at": iso(device.get("activated_at")),
            "code_pending": bool(device.get("code_hash")) and (_utc(device.get("code_expires_at")) or _now()) > _now()}


async def resolver(payload: dict, request: Optional[Request]) -> dict:
    """Usuário (aparelho) do token, conferindo versão, desconexão e a rota pedida."""
    device = await S.db.devices.find_one({"id": id_do_aparelho(payload.get("sub"))}, {"_id": 0})
    if not device or device.get("revoked_at"):
        raise HTTPException(status_code=401, detail="Aparelho desconectado")
    if int(payload.get("tv") or 0) != int(device.get("token_version") or 0):
        raise HTTPException(status_code=401, detail="Sessão encerrada")
    route = request.scope.get("route") if request is not None else None
    if request is not None and (request.method, getattr(route, "path", None)) not in ROTAS:
        raise HTTPException(status_code=403, detail="Este aparelho só abre a tela do setor")
    uso_id = payload.get("uso")
    if uso_id and _confirmados.get(device["id"]) != uso_id:
        await S.kiosk_sessions.confirmar_uso(S.db, PREFIXO + device["id"], uso_id)
        _confirmados[device["id"]] = uso_id
    ultimo = _utc(device.get("last_used_at"))
    agora = _now()
    if not ultimo or agora - ultimo > ULTIMO_USO_A_CADA:
        await S.db.devices.update_one({"id": device["id"]}, {"$set": {"last_used_at": agora}})
    return como_usuario(device)


async def para_socket(payload: dict) -> Optional[dict]:
    try:
        return await resolver(payload, None)
    except HTTPException:
        return None


async def sessao_renovada(session: dict) -> Optional[dict]:
    """Aparelho dono da sessão de renovação, se ainda vale."""
    device = await S.db.devices.find_one({"id": id_do_aparelho(session["user_id"])}, {"_id": 0})
    if not device or device.get("revoked_at"):
        return None
    if session.get("token_version", 0) != int(device.get("token_version") or 0):
        return None
    await S.db.devices.update_one({"id": device["id"]}, {"$set": {"last_used_at": _now()}})
    return device


def token_de(device: dict, refresh_token: str) -> tuple:
    minutes = S.kiosk_sessions.ACCESS_TOKEN_MINUTES
    token = S.create_access_token({"sub": PREFIXO + device["id"], "tv": int(device.get("token_version") or 0),
                                    "uso": S.kiosk_sessions.id_de_uso(refresh_token)}, minutes)
    return token, minutes * 60


async def _derrubar(device: dict) -> None:
    await S.kiosk_sessions.revoke_user(S.db, PREFIXO + device["id"])
    await S.disconnect_user_sockets(PREFIXO + device["id"])


async def _desconectar(device: dict, por: dict) -> dict:
    """Tira o aparelho do ar na hora. O registro fica, como histórico."""
    await S.db.devices.update_one({"id": device["id"], "revoked_at": None}, {
        "$set": {"revoked_at": _now(), "revoked_by_id": por["id"], "revoked_by_name": por.get("name")},
        "$unset": {"code_hash": "", "code_expires_at": ""}, "$inc": {"token_version": 1}})
    await _derrubar(device)
    return await S.db.devices.find_one({"id": device["id"]}, {"_id": 0})


def build_router(require_role, UserRole, get_current_user) -> APIRouter:
    router = APIRouter()
    superadmin_only = require_role([UserRole.SUPERADMIN])

    @router.get("/devices")
    async def list_devices(current_user: dict = Depends(superadmin_only)):
        devices = await S.db.devices.find({}, {"_id": 0}).sort("created_at", -1).to_list(200)
        return [view(d) for d in devices]

    @router.post("/devices")
    async def create_device(data: AparelhoCreate, current_user: dict = Depends(superadmin_only)):
        name = " ".join((data.name or "").split())
        if not name or len(name) > MAX_NOME:
            raise HTTPException(status_code=400, detail=f"Nome do aparelho: de 1 a {MAX_NOME} letras")
        if data.sector not in SETORES:
            raise HTTPException(status_code=400, detail="Setor inválido (Cozinha, Bar ou Churrasqueira)")
        code, agora = novo_codigo(), _now()
        device = {"id": str(uuid.uuid4()), "name": name, "sector": data.sector, "token_version": 0,
                  "created_at": agora, "created_by_id": current_user["id"], "created_by_name": current_user.get("name"),
                  "code_hash": _hash(code), "code_expires_at": agora + CODIGO_VALIDADE,
                  "code_by_name": current_user.get("name"),
                  "last_used_at": None, "revoked_at": None}
        await S.db.devices.insert_one(dict(device))
        return {"device": view(device), "code": code, "expires_in": int(CODIGO_VALIDADE.total_seconds())}

    @router.post("/devices/{device_id}/code")
    async def new_code(device_id: str, current_user: dict = Depends(superadmin_only)):
        """Código novo para o mesmo aparelho (tablet trocado ou limpo). Derruba a sessão atual."""
        device = await S.db.devices.find_one({"id": device_id}, {"_id": 0})
        if not device:
            raise HTTPException(status_code=404, detail="Aparelho não encontrado")
        if device.get("revoked_at"):
            raise HTTPException(status_code=409, detail="Aparelho desconectado: cadastre de novo")
        code, agora = novo_codigo(), _now()
        await S.db.devices.update_one({"id": device_id}, {
            "$set": {"code_hash": _hash(code), "code_expires_at": agora + CODIGO_VALIDADE,
                     "code_by_name": current_user.get("name")},
            "$inc": {"token_version": 1}})
        await _derrubar(device)
        device = await S.db.devices.find_one({"id": device_id}, {"_id": 0})
        return {"device": view(device), "code": code, "expires_in": int(CODIGO_VALIDADE.total_seconds())}

    @router.delete("/devices/{device_id}")
    async def revoke_device(device_id: str, current_user: dict = Depends(superadmin_only)):
        device = await S.db.devices.find_one({"id": device_id}, {"_id": 0})
        if not device:
            raise HTTPException(status_code=404, detail="Aparelho não encontrado")
        return view(await _desconectar(device, current_user))

    @router.post("/devices/sair")
    async def leave_device(data: SairRequest, current_user: dict = Depends(get_current_user)):
        """O próprio aparelho sai, com o PIN de um admin ou superadmin (ativado no computador errado)."""
        if not current_user.get("is_device"):
            raise HTTPException(status_code=403, detail="Só um aparelho fixo sai por aqui")
        if not await S.autorizacao.so_pin():
            raise HTTPException(status_code=403, detail="Nenhum administrador criou o PIN ainda. "
                                                        "Desconecte pela tela Aparelhos, em outro navegador.")
        admin = await S.autorizacao.autorizar(current_user, data.model_dump(), "Sair do aparelho fixo")
        device = await S.db.devices.find_one({"id": current_user["device_id"]}, {"_id": 0})
        await _desconectar(device, admin)
        return {"message": "Aparelho desconectado"}

    @router.post("/devices/activate")
    async def activate(data: AtivarRequest, request: Request):
        """Público: o tablet troca o código por uma sessão do aparelho. Com limite de tentativas."""
        reservadas = await S.limite_login.reservar(S.db, S.SECRET_KEY, "ativar-aparelho", S._client_ip(request))
        code = limpar_codigo(data.code)
        agora = _now()
        erro = HTTPException(status_code=401, detail="Código inválido ou vencido. Peça um novo ao administrador.")
        if len(code) != TAM_CODIGO:
            raise erro
        device = await S.db.devices.find_one(
            {"code_hash": _hash(code), "revoked_at": None, "code_expires_at": {"$gt": agora}}, {"_id": 0})
        if not device:
            raise erro
        # Uso único: só quem apagar o código primeiro ativa.
        result = await S.db.devices.update_one(
            {"id": device["id"], "code_hash": _hash(code)},
            {"$unset": {"code_hash": "", "code_expires_at": ""}, "$set": {
                "activated_at": agora, "last_used_at": agora,
                "activated_by_name": device.get("code_by_name") or device.get("created_by_name")}})
        if result.modified_count != 1:
            raise erro
        await S.limite_login.acertou(S.db, reservadas)
        usuario = como_usuario(device)
        refresh = await S.kiosk_sessions.create(S.db, usuario, idle_days=SESSAO_DIAS)
        token, expires_in = token_de(device, refresh)
        return {"access_token": token, "token_type": "bearer", "user": S.public_user(usuario),
                "refresh_token": refresh, "expires_in": expires_in}

    return router


def register(api_router: APIRouter, server_module) -> None:
    global S
    S = server_module
    api_router.include_router(build_router(server_module.require_role, server_module.UserRole,
                                         server_module.get_current_user))
