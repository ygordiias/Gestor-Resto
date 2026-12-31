"""
Gestor Restô - Sistema de Gestão para Restaurante
Backend FastAPI com Socket.IO para comunicação em tempo real
"""
import asyncio
from fastapi import FastAPI, APIRouter, HTTPException, Depends, status, Query, Request
from starlette.requests import HTTPConnection
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo.errors import PyMongoError
import socketio
import os
import sys
import logging
import json
import hashlib
import secrets
import re
import math
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict, field_validator
from typing import Dict, List, Literal, Optional
import uuid
from datetime import datetime, timezone, timedelta
from passlib.context import CryptContext
from jose import JWTError, jwt
from enum import Enum
from bootstrap import ensure_initial_superadmin, require_cors_origins, require_secret_key
import autorizacao
import nostfood_integration as nostfood
import product_images
import kds_batches
import kds_cancel
import order_billing as billing
import taxa_servico
import gaveta
import andamento
import fechamento
import avisos_pedido
import bebidas_caixa
import cobranca
import combo
import troco_delivery
import order_observations
import physical_tabs
import order_moves
import db_indexes
import order_numbers
import kiosk_sessions
import contas
import permissoes
import rotas_permissoes
import limite_login
import aparelhos
import fidelidade
import promotions
import reservations
import reservations_notify
import retencao
import memoria
import site_catalog
import store_hours
import telefone
import delivery_zones
import product_options
import sobre
import cmv
import estoque_auto
from cartas_emaus import criar_router_cartas, preparar_cartas

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# JWT Configuration
# Obrigatória, sem valor padrão, mínimo de 32 caracteres. Se faltar, o servidor não sobe.
SECRET_KEY = require_secret_key()
ALGORITHM = "HS256"

# Origens aceitas pela API e pelo Socket.IO. Obrigatória: sem ela o servidor não sobe.
CORS_ORIGINS = require_cors_origins()
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 24 hours

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# MongoDB connection — Atlas (TLS) com validação real
mongo_url = os.environ['MONGO_URL']
db_name = os.environ['DB_NAME']

# Configuração para Atlas (mongodb+srv) e local
_mongo_kwargs = {
    "serverSelectionTimeoutMS": 10000,
    "connectTimeoutMS": 10000,
    "socketTimeoutMS": 20000,
}
if mongo_url.startswith("mongodb+srv://") or "mongodb.net" in mongo_url:
    _mongo_kwargs["tls"] = True
    _mongo_kwargs["tlsAllowInvalidCertificates"] = False

client = AsyncIOMotorClient(mongo_url, **_mongo_kwargs)
db = client[db_name]

# Socket.IO setup
# Loggers do Socket.IO desligados: eles gravam o conteúdo das mensagens
# (pedidos com dados de clientes) nos logs.
sio = socketio.AsyncServer(
    async_mode='asgi',
    cors_allowed_origins=CORS_ORIGINS,
    logger=False,
    engineio_logger=False
)

# Create FastAPI app
app = FastAPI(title="Gestor Restô - Sistema de Gestão para Restaurante", version=sobre.VERSAO)
api_router = APIRouter(prefix="/api")
security = HTTPBearer()

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ==================== STARTUP: validação real do MongoDB ====================
_background_tasks = {}  # referência às tarefas em segundo plano (sem ela, o Python pode descartá-las)


@app.on_event("startup")
async def startup_validate_db():
    """Valida conexão com MongoDB no startup. Se falhar, para o servidor."""
    try:
        result = await client.admin.command("ping")
        if result.get("ok") != 1.0:
            raise Exception("MongoDB ping retornou status != ok")
        # Não registrar nenhum trecho do MONGO_URL (contém usuário e senha do banco).
        logger.info(f"MongoDB conectado com sucesso (db={db_name})")
        # Cadastro automático das comandas físicas da faixa configurada
        # (physical_tabs.py). Só cria as que faltam: preserva as existentes
        # e seus vínculos com pedidos.
        created_tabs = await physical_tabs.ensure_tabs(db.physical_tabs)
        tab_min, tab_max = physical_tabs.tab_range()
        logger.info(
            f"Comandas físicas {tab_min} a {tab_max} verificadas. "
            f"Novos cadastros: {created_tabs}"
        )
        # Bot: avisa no log os lanches do cardápio sem referência (não impede o início).
        try:
            await bot_verificar_referencias(db)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[BOT] conferência das referências falhou (%s)", type(exc).__name__)

        # Superadmin inicial: só via variáveis de ambiente e só se não existir
        # nenhum superadmin. Nunca derruba o servidor (ver bootstrap.py).
        await ensure_initial_superadmin(db, logger)

        # Índices de vendas, pagamentos, notas e caixa (db_indexes.py).
        # Uma falha só fica no log: não derruba o servidor.
        await db_indexes.ensure_indexes(db, logger)

        # Cartas aos de EMAÚS (cartas_emaus.py): índices, chave e as 300 cartas. Não levanta
        # erro: se falhar, fica no log e o módulo tenta de novo no primeiro uso.
        await preparar_cartas(db)

        # Telefone e endereço vencidos (90 dias, retencao.py). Roda em segundo plano.
        _background_tasks["retencao"] = asyncio.create_task(retencao.rodar_sempre(lambda: db, logger))

        # Memória do processo no log a cada 10 min (memoria.py).
        _background_tasks["memoria"] = asyncio.create_task(memoria.rodar_sempre(sio, logger))

    except Exception as e:
        # Só o tipo do erro: a mensagem do driver pode conter o endereço do banco.
        logger.critical(
            f"FALHA ao iniciar com o MongoDB ({type(e).__name__}). "
            "O servidor NÃO pode operar sem banco de dados."
        )
        logger.critical(
            "Verifique MONGO_URL e DB_NAME no ambiente e se o IP do servidor "
            "está liberado no Atlas (Network Access)."
        )
        raise SystemExit(1)

# ==================== HEALTH / PING ====================
@app.get("/health")
async def health_check():
    """Health check — verifica se MongoDB está respondendo."""
    try:
        result = await client.admin.command("ping")
        mongo_ok = result.get("ok") == 1.0
    except Exception:
        mongo_ok = False
    if not mongo_ok:
        raise HTTPException(status_code=503, detail="MongoDB indisponível")
    return {"status": "healthy", "database": "connected"}

@api_router.get("/health")
async def health_check_api():
    """Health check leve via /api/health (liveness probe).

    Retorna sempre 200 se o processo estiver vivo, sem depender do MongoDB.
    Isso evita falsos negativos por hiccups momentâneos do banco em probes
    de infra/uptime. Para readiness (com DB), usar GET /health (root).
    """
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}

@api_router.get("/ping")
async def ping():
    # socket_auth: avisa o frontend que o Socket.IO exige token (o frontend
    # só envia o token quando vê este campo; backend antigo não o tem).
    return {"message": "pong", "timestamp": datetime.now(timezone.utc).isoformat(), "socket_auth": True}

@api_router.get("/versao")
async def versao():
    """Sistema, versão, autoria e commit em execução (sem autenticação, sem banco)."""
    return sobre.info()

# ==================== ENUMS ====================
class UserRole(str, Enum):
    SUPERADMIN = "superadmin"
    ADMIN = "admin"
    WAITER = "waiter"
    CASHIER = "cashier"
    KITCHEN = "kitchen"
    BAR = "bar"
    GRILL = "grill"  # Churrasqueira: só a tela /grill (sessão que se renova, como kitchen e bar)

class TableStatus(str, Enum):
    AVAILABLE = "available"
    OCCUPIED = "occupied"
    RESERVED = "reserved"
    CLEANING = "cleaning"

class OrderStatus(str, Enum):
    PENDING = "pending"
    PREPARING = "preparing"
    READY = "ready"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"

class OrderItemType(str, Enum):
    FOOD = "food"
    DRINK = "drink"
class PaymentMethod(str, Enum):
    CASH = "cash"
    CARD = "card"  # Histórico de pagamentos antigos
    CREDIT = "credit"
    DEBIT = "debit"
    PIX = "pix"
    VOUCHER = "voucher"

class StockUnit(str, Enum):
    UNIT = "unit"
    KG = "kg"
    LITER = "liter"
    GRAM = "gram"
    ML = "ml"

# ==================== MODELS ====================
class UserBase(BaseModel):
    name: str
    # E-mail é opcional: a conta precisa de usuário curto (contas.py) ou de e-mail.
    email: Optional[str] = None
    username: Optional[str] = None
    role: UserRole

class UserCreate(UserBase):
    password: str
    # PR 3: códigos liberados e retirados à mão, em cima do modelo (o `role`).
    liberados: List[str] = Field(default_factory=list)
    retirados: List[str] = Field(default_factory=list)

class User(UserBase):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    is_active: bool = True

class UserLogin(BaseModel):
    # "Usuário" na tela: usuário curto (ana.emaus) ou e-mail. `email` continua aceito
    # para os clientes antigos (o app aberto antes do deploy manda só ele).
    login: Optional[str] = None
    email: Optional[str] = None
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str
    user: dict
    # Renova o acesso sem novo login (kiosk_sessions.py). Todos os perfis recebem.
    refresh_token: Optional[str] = None
    expires_in: Optional[int] = None  # segundos até o token de acesso vencer

class RefreshRequest(BaseModel):
    refresh_token: str

class CategoryBase(BaseModel):
    name: str
    type: OrderItemType
    description: Optional[str] = None
    icon: Optional[str] = None

class Category(CategoryBase):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class CategoryOrder(BaseModel):
    ids: List[str] = Field(min_length=1, max_length=200)

class ProductBase(BaseModel):
    name: str
    description: Optional[str] = None
    category_id: str
    price: float
    cost: float = 0
    image_url: Optional[str] = None
    type: OrderItemType
    is_available: bool = True
    preparation_time: int = 10  # minutes
    # Item de balcão (água, trufa...): entregue na hora, não vai para Cozinha,
    # Bar nem Churrasqueira e não paga os 10% (order_billing.fee_base_cents).
    counter_item: bool = False
    # Adicionais e escolhas (product_options.py). Vazio: produto sem escolhas, como antes.
    option_groups: List[dict] = []
    # Pedido direto (site/WhatsApp): preço próprio (vazio = preço do salão) e acompanhamento
    # incluso nesse preço (ex.: batata 100 g), que entra no pedido a R$ 0,00 e baixa no estoque.
    site_price: Optional[float] = None
    site_side_product_id: Optional[str] = None
    # Mostrar na loja online (site_catalog.py). Adicional nunca aparece sozinho, mesmo ligado.
    site_visible: bool = True
    # Destaque no site: entra no carrossel do topo da loja, com o texto curto do selo (ex.: PROMOÇÃO).
    site_featured: bool = False
    site_featured_label: Optional[str] = None
    # Bebida no pedido do site: "caixa" (lata, garrafa) ou "bar" (preparada); vazio = pelo nome (bebidas_caixa.py).
    site_drink_by: Optional[str] = None

class Product(ProductBase):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class StockItemBase(BaseModel):
    product_id: Optional[str] = None  # opcional: vincula a produto do cardapio (legado)
    name: Optional[str] = None  # nome direto (para matéria-prima sem produto)
    category: Optional[str] = None  # ex: Carnes, Hortifruti, Bebidas
    stock_type: str = "finished_product"  # raw_material | semi_finished | finished_product
    quantity: float
    unit: StockUnit
    min_quantity: float = 5
    max_quantity: float = 100
    unit_cost: float = 0  # CMV: custo unitario do item de estoque (R$ por unidade de medida, 4 casas)

    @field_validator("unit_cost")
    @classmethod
    def _unit_cost_4_casas(cls, v):
        return cmv.round_unit_cost(v)

class StockItem(StockItemBase):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    last_updated: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class TableBase(BaseModel):
    number: int
    capacity: int
    status: TableStatus = TableStatus.AVAILABLE
    table_type: Optional[str] = "regular"  # regular | artist | singer | cover | event
    note: Optional[str] = None  # ex: nome do cantor/artista
    area: Optional[Literal["salao", "externa", "calcada"]] = None  # ambiente (reservas)

class Table(TableBase):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    current_order_id: Optional[str] = None

class OrderItemBase(BaseModel):
    product_id: str
    product_name: str
    quantity: int
    unit_price: float
    notes: Optional[str] = None
    type: OrderItemType
    status: OrderStatus = OrderStatus.PENDING
    is_courtesy: bool = False  # Item em cortesia — preço zero, mas consome estoque
    courtesy_reason: Optional[str] = None
    stock_deducted: bool = False  # Idempotência: garante que a baixa não seja duplicada
    counter_item: bool = False  # Definido pelo cadastro do produto (_apply_counter_flags)

class OrderItem(OrderItemBase):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class OrderBase(BaseModel):
    table_id: str
    table_number: int
    waiter_id: Optional[str] = None
    waiter_name: Optional[str] = None

class OrderCreate(BaseModel):
    table_id: str
    table_number: int
    items: List[OrderItemBase]
    tab_number: Optional[int] = None  # Comanda física (opcional para pedidos legados)
    waiter_id: Optional[str] = None
    waiter_name: Optional[str] = None

class OnlineOrderCreate(BaseModel):
    """Pedido online criado manualmente pelo Caixa (iFood, 99Food, Outro)."""
    platform: str  # ifood | 99food | other
    external_order_number: str  # numero do pedido na plataforma (livre)
    delivery_type: str  # delivery | pickup
    items: List[OrderItemBase]

class Order(OrderBase):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    items: List[OrderItem] = []
    tab_number: Optional[int] = None
    status: OrderStatus = OrderStatus.PENDING
    subtotal: float = 0
    service_fee: float = 0
    total: float = 0
    service_fee_percentage: float = 10
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    closed_at: Optional[datetime] = None
    is_closed: bool = False
    is_comp: bool = False  # Cortesia/Permuta — não entra no faturamento
    comp_reason: Optional[str] = None

class PaymentBase(BaseModel):
    order_id: str
    amount: float
    method: PaymentMethod

class Payment(PaymentBase):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class CashRegisterBase(BaseModel):
    opened_by: str
    initial_amount: float

class CashRegister(CashRegisterBase):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    opened_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    closed_at: Optional[datetime] = None
    closed_by: Optional[str] = None
    final_amount: float = 0
    total_sales: float = 0
    withdrawals: float = 0
    deposits: float = 0
    is_open: bool = True

class CashMovement(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    register_id: str
    type: str  # withdrawal, deposit
    amount: float
    reason: str
    created_by: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class InvoiceBase(BaseModel):
    order_id: str
    customer_name: Optional[str] = None
    customer_cpf: Optional[str] = None

class Invoice(InvoiceBase):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    number: str = Field(default_factory=lambda: f"NF-{datetime.now().strftime('%Y%m%d%H%M%S')}")
    status: str = "mock"  # mock, pending, issued, cancelled
    total: float = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

# ==================== AUTH FUNCTIONS ====================
def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

def create_access_token(data: dict, minutes: Optional[int] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=minutes or ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

async def get_current_user(request: Request, credentials: HTTPAuthorizationCredentials = Depends(security)):
    # conferir_permissao já buscou a pessoa nesta requisição: não lê o banco de novo.
    cached = getattr(request.state, "usuario_atual", None)
    if cached is not None:
        return cached
    user = await _usuario_do_token(request, credentials)
    request.state.usuario_atual = user
    return user


async def _usuario_do_token(request: Request, credentials: HTTPAuthorizationCredentials):
    try:
        token = credentials.credentials
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise HTTPException(status_code=401, detail="Invalid token")
        # Aparelho fixo (aparelhos.py): só as rotas da tela do setor.
        if aparelhos.e_aparelho(user_id):
            return await aparelhos.resolver(payload, request)
        user = await db.users.find_one({"id": user_id}, {"_id": 0})
        if user is None:
            raise HTTPException(status_code=401, detail="User not found")
        # Conta desativada perde o acesso na hora, mesmo com token ainda válido.
        if user.get("is_active", True) is False:
            raise HTTPException(status_code=401, detail="Usuário desativado")
        # Sessões derrubadas ("Desconectar telas" ou troca de senha): o token
        # antigo traz a versão anterior e deixa de valer na hora.
        if not token_version_matches(payload, user):
            raise HTTPException(status_code=401, detail="Sessão encerrada")
        return user
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

def token_version_matches(payload: dict, user: dict) -> bool:
    try:
        return int(payload.get("tv") or 0) == kiosk_sessions.token_version(user)
    except (TypeError, ValueError):
        return False

def access_token_for(user: dict) -> tuple:
    """Token de acesso do usuário e a validade em segundos: 12 h, renovado antes de vencer."""
    minutes = kiosk_sessions.ACCESS_TOKEN_MINUTES
    token = create_access_token({"sub": user["id"], "tv": kiosk_sessions.token_version(user)}, minutes)
    return token, minutes * 60

def public_user(user: dict) -> dict:
    view = autorizacao.user_view({k: user.get(k) for k in ("id", "name", "email", "username", "role", "pin_hash",
                                                           "liberados", "retirados", "is_device")})
    if user.get("is_device"):
        view["is_device"] = True
    return view

def require_role(_perfis_antigos=None):
    """Só exige login. Desde o PR 3, quem abre cada rota é decidido por código de aba
    (rotas_permissoes.ROTAS), conferido em conferir_permissao para TODA rota de /api.
    Os módulos que ainda recebem require_role continuam funcionando sem mudar."""
    return get_current_user


async def conferir_permissao(request: Request):
    """Confere o código da aba em toda rota de /api (ligado em app.include_router).
    Rota sem classificação é recusada: o teste das rotas impede que isso chegue ao ar."""
    route = request.scope.get("route")
    regra = rotas_permissoes.ROTAS.get(f"{request.method} {getattr(route, 'path', '')}")
    if regra is None:
        raise HTTPException(status_code=403, detail="Rota sem código de permissão")
    if regra == rotas_permissoes.PUBLICO:
        return None
    user = await get_current_user(request, await security(request))
    if regra == rotas_permissoes.LOGADO or user.get("role") == UserRole.SUPERADMIN.value:
        return user
    if regra == rotas_permissoes.GESTAO:
        if permissoes.cargo(user) != "equipe":
            return user
    elif permissoes.tem(user, *regra):
        return user
    raise HTTPException(status_code=403, detail="Insufficient permissions")



# Usuários: campos que PUT /users/{id} aceita e tamanho mínimo de senha.
USER_UPDATE_FIELDS = {"name", "email", "username", "role", "password", "is_active", "liberados", "retirados"}
PERMISSION_FIELDS = ("role", "liberados", "retirados")
MIN_USER_PASSWORD_LENGTH = 8

# ==================== AUTH ROUTES ====================
# Não existe cadastro público. Usuários são criados apenas por admin/superadmin
# via POST /api/users (ver create_user).

@api_router.post("/auth/login", response_model=Token)
async def login(login_data: UserLogin, request: Request):
    digitado = login_data.login or login_data.email
    # Limite de tentativas por conta e IP (limite_login.py), contado antes da senha.
    reservadas = await limite_login.reservar(db, SECRET_KEY, contas.chave(digitado), _client_ip(request))
    user = await contas.find_by_login(db, digitado)
    if not user or not await asyncio.to_thread(verify_password, login_data.password, user.get("password") or ""):
        raise HTTPException(status_code=401, detail="Usuário ou senha incorretos")
    await limite_login.acertou(db, reservadas)
    # Só informa a desativação para quem acertou a senha.
    if user.get("is_active", True) is False:
        raise HTTPException(status_code=403, detail="Usuário desativado. Procure o administrador.")

    access_token, expires_in = access_token_for(user)
    refresh_token = await kiosk_sessions.create(db, user)
    return Token(access_token=access_token, token_type="bearer", user=public_user(user),
                 refresh_token=refresh_token, expires_in=expires_in)

@api_router.post("/auth/refresh", response_model=Token)
async def refresh_session(body: RefreshRequest):
    """Troca o token de renovação por um par novo (o antigo vale só mais 1 min)."""
    session, new_refresh = await kiosk_sessions.rotate(db, body.refresh_token)
    if not session:
        raise HTTPException(status_code=401, detail="Sessão expirada")
    if aparelhos.e_aparelho(session["user_id"]):
        device = await aparelhos.sessao_renovada(session)
        if not device:
            await kiosk_sessions.revoke(db, new_refresh)
            raise HTTPException(status_code=401, detail="Aparelho desconectado")
        access_token, expires_in = aparelhos.token_de(device, new_refresh)
        return Token(access_token=access_token, token_type="bearer", user=public_user(aparelhos.como_usuario(device)),
                     refresh_token=new_refresh, expires_in=expires_in)
    user = await db.users.find_one({"id": session["user_id"]}, {"_id": 0})
    if (not user or user.get("is_active", True) is False
            or session.get("token_version", 0) != kiosk_sessions.token_version(user)):
        await kiosk_sessions.revoke(db, new_refresh)
        raise HTTPException(status_code=401, detail="Sessão expirada")
    access_token, expires_in = access_token_for(user)
    return Token(access_token=access_token, token_type="bearer", user=public_user(user),
                 refresh_token=new_refresh, expires_in=expires_in)

@api_router.post("/auth/logout")
async def logout(body: dict):
    """Sair: o token de renovação deixa de valer (o de acesso some do aparelho)."""
    await kiosk_sessions.revoke(db, (body or {}).get("refresh_token"))
    return {"message": "Sessão encerrada"}

@api_router.get("/auth/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    return autorizacao.user_view(current_user)

# Alias direto: POST /api/login
@api_router.post("/login", response_model=Token)
async def login_alias(login_data: UserLogin, request: Request):
    return await login(login_data, request)

# ==================== USER ROUTES ====================
@api_router.get("/users", response_model=List[dict])
async def get_users(current_user: dict = Depends(get_current_user)):
    users = await db.users.find({}, {"_id": 0, "password": 0}).to_list(100)
    return [autorizacao.user_view(u) for u in users]

@api_router.post("/users", response_model=dict)
async def create_user(user_data: UserCreate, current_user: dict = Depends(get_current_user)):
    # Gerente cria só contas da equipe, com códigos de Salão, Caixa e Produção (permissoes.py).
    liberados, retirados = _ajustes_validos(user_data.role.value, user_data.liberados, user_data.retirados)
    depois = {"role": user_data.role.value, "liberados": liberados, "retirados": retirados}
    _conferir_mudanca(current_user, None, depois)
    if len(user_data.password or "") < MIN_USER_PASSWORD_LENGTH:
        raise HTTPException(status_code=400, detail=f"A senha deve ter pelo menos {MIN_USER_PASSWORD_LENGTH} caracteres")
    name = (user_data.name or "").strip()
    if not name or len(name) > 100:
        raise HTTPException(status_code=400, detail="Nome inválido (1 a 100 caracteres)")
    try:
        username = contas.normalizar_username(user_data.username)
        email = contas.normalizar_email(user_data.email)
        if not username and not email:
            raise contas.ContaError("Informe o usuário (ex.: ana.emaus) ou o e-mail")
        await contas.conferir_unicos(db, username, email)
    except contas.ContaError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    hashed_password = get_password_hash(user_data.password)
    user = User(**{**user_data.model_dump(exclude={"password", "liberados", "retirados"}),
                   "name": name, "email": email, "username": username})
    user_dict = {k: v for k, v in user.model_dump().items() if v is not None}
    user_dict["liberados"], user_dict["retirados"] = liberados, retirados
    if email:
        user_dict["email_key"] = contas.email_key(email)
    user_dict["password"] = hashed_password
    user_dict["created_at"] = user_dict["created_at"].isoformat()
    
    await db.users.insert_one(user_dict)
    await _gravar_historico(current_user, None, user_dict, "cadastro")
    return autorizacao.user_view(user_dict)


def _ajustes_validos(role: str, liberados, retirados) -> tuple:
    for nome, lista in (("liberados", liberados), ("retirados", retirados)):
        if not isinstance(lista, list) or any(not isinstance(c, str) for c in lista):
            raise HTTPException(status_code=400, detail=f"{nome} deve ser uma lista de códigos")
        desconhecidos = sorted(set(lista) - set(permissoes.CODIGOS))
        if desconhecidos:
            raise HTTPException(status_code=400, detail=f"Códigos desconhecidos: {', '.join(desconhecidos)}")
    if role == UserRole.SUPERADMIN.value and (liberados or retirados):
        raise HTTPException(status_code=400, detail="O superadmin tem todos os códigos; não há ajuste")
    return permissoes.normalizar_ajustes(role, liberados, retirados)


def _conferir_mudanca(current_user: dict, antes: Optional[dict], depois: dict) -> None:
    motivo = permissoes.recusa_de_mudanca(current_user, antes, depois)
    if motivo:
        raise HTTPException(status_code=403, detail=motivo)


async def _gravar_historico(current_user: dict, antes: Optional[dict], depois: dict, acao: str) -> None:
    """user_audit: quem mudou, quando, a conta, e o estado de permissão antes e depois."""
    await db.user_audit.insert_one({
        "id": str(uuid.uuid4()),
        "user_id": depois["id"],
        "user_name": depois.get("name"),
        "acao": acao,
        "por_id": current_user["id"],
        "por_name": current_user.get("name"),
        "em": datetime.now(timezone.utc).isoformat(),
        "antes": permissoes.foto(antes) if antes else None,
        "depois": permissoes.foto(depois),
    })

async def _get_user_target(user_id: str, current_user: dict) -> dict:
    """Busca o usuário-alvo e aplica as regras de permissoes.recusa_de_mudanca: o gerente
    só mexe em contas da equipe; contas de gerente e superadmin, só o superadmin."""
    target = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not target:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    if target["id"] != current_user["id"]:
        _conferir_mudanca(current_user, target, target)
    return target


@api_router.put("/users/{user_id}")
async def update_user(user_id: str, user_data: dict, current_user: dict = Depends(get_current_user)):
    if not user_data:
        raise HTTPException(status_code=400, detail="Nenhum campo para atualizar")
    unknown = sorted(set(user_data) - USER_UPDATE_FIELDS)
    if unknown:
        raise HTTPException(status_code=400, detail=f"Campos não permitidos: {', '.join(unknown)}")

    target = await _get_user_target(user_id, current_user)
    is_self = target["id"] == current_user["id"]
    is_superadmin = current_user["role"] == UserRole.SUPERADMIN.value
    updates = {}

    if "name" in user_data:
        name = user_data["name"]
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
            raise HTTPException(status_code=400, detail="Nome inválido (1 a 100 caracteres)")
        updates["name"] = name.strip()

    unset = {}
    try:
        if "username" in user_data:
            username = contas.normalizar_username(user_data["username"])
            await contas.conferir_unicos(db, username, None, ignorar_id=user_id)
            if username:
                updates["username"] = username
            else:
                unset["username"] = ""
        if "email" in user_data:
            email = contas.normalizar_email(user_data["email"])
            await contas.conferir_unicos(db, None, email, ignorar_id=user_id)
            if email:
                updates["email"], updates["email_key"] = email, contas.email_key(email)
            else:
                unset.update({"email": "", "email_key": ""})
        sobra_usuario = updates.get("username") or (target.get("username") if "username" not in unset else None)
        sobra_email = updates.get("email") or (target.get("email") if "email" not in unset else None)
        if not sobra_usuario and not sobra_email:
            raise contas.ContaError("A conta precisa de usuário ou de e-mail")
    except contas.ContaError as exc:
        status = 409 if "já usado" in str(exc) else 400
        raise HTTPException(status_code=status, detail=str(exc))

    if "role" in user_data:
        role = user_data["role"]
        if role not in {r.value for r in UserRole}:
            raise HTTPException(status_code=400, detail="Perfil inválido")
        if role == UserRole.SUPERADMIN.value and not is_superadmin:
            raise HTTPException(status_code=403, detail="Apenas superadmin pode definir role superadmin")
        if is_self and role != target.get("role"):
            raise HTTPException(status_code=403, detail="Você não pode alterar o seu próprio perfil")
        updates["role"] = role

    # Modelo e códigos (PR 3): o que muda passa pelas regras de quem pode liberar.
    mexe_permissao = any(k in user_data for k in PERMISSION_FIELDS)
    if mexe_permissao:
        novo_role = updates.get("role", target.get("role"))
        ant_lib, ant_ret = permissoes.ajustes(target)
        if "role" in updates and updates["role"] != target.get("role") and not (
                "liberados" in user_data or "retirados" in user_data):
            ant_lib, ant_ret = set(), set()  # trocar o modelo sem dizer os ajustes volta ao modelo
        liberados, retirados = _ajustes_validos(
            novo_role, user_data.get("liberados", sorted(ant_lib)), user_data.get("retirados", sorted(ant_ret)))
        depois = {**target, "role": novo_role, "liberados": liberados, "retirados": retirados}
        if is_self:
            if permissoes.foto(depois) != permissoes.foto(target):
                raise HTTPException(status_code=403, detail="Você não pode mudar as suas próprias permissões")
        else:
            _conferir_mudanca(current_user, target, depois)
        updates["liberados"], updates["retirados"] = liberados, retirados

    if "is_active" in user_data:
        is_active = user_data["is_active"]
        if not isinstance(is_active, bool):
            raise HTTPException(status_code=400, detail="is_active deve ser verdadeiro ou falso")
        if is_self and is_active != target.get("is_active", True):
            raise HTTPException(status_code=403, detail="Você não pode desativar ou reativar a sua própria conta")
        updates["is_active"] = is_active

    if "password" in user_data:
        password = user_data["password"]
        if not isinstance(password, str) or len(password) < MIN_USER_PASSWORD_LENGTH:
            raise HTTPException(status_code=400, detail=f"A senha deve ter pelo menos {MIN_USER_PASSWORD_LENGTH} caracteres")
        updates["password"] = get_password_hash(password)

    change = {"$set": updates}
    if unset:
        change["$unset"] = dict(unset)
    if "password" in updates:
        # Senha nova derruba todas as sessões do usuário (inclusive telas fixas).
        change["$inc"] = {"token_version": 1}
    # Reativação: apaga as marcas da desativação anterior.
    if updates.get("is_active") is True and target.get("is_active", True) is False:
        change["$unset"] = {**change.get("$unset", {}), "deactivated_at": "", "deactivated_by_id": ""}
    # Deixou de ser admin ativo, ou voltou a ser: o PIN antigo não vale mais.
    if ("is_active" in updates and updates["is_active"] != target.get("is_active", True)) or (
            "role" in updates and updates["role"] not in autorizacao.ADMIN_ROLES):
        change["$unset"] = {**change.get("$unset", {}), **{f: "" for f in autorizacao.PIN_FIELDS}}
    if not change["$set"]:
        change.pop("$set")  # só remoção de campo: o MongoDB recusa $set vazio
    await db.users.update_one({"id": user_id}, change)
    # Perfil trocado ou conta desativada: derruba o tempo real aberto; ao
    # reconectar ele entra nas salas do perfil novo (ou é recusado).
    if "password" in updates or updates.get("is_active") is False:
        await kiosk_sessions.revoke_user(db, user_id)
    if "password" in updates or updates.get("is_active") is False or (
        "role" in updates and updates["role"] != target.get("role")
    ):
        await disconnect_user_sockets(user_id)
    updated = await db.users.find_one({"id": user_id}, {"_id": 0, "password": 0})
    mudou_permissao = permissoes.foto(updated) != permissoes.foto(target)
    if mudou_permissao:
        await _gravar_historico(current_user, target, updated, "permissoes")
        # O acesso já vale na hora (os códigos são lidos do banco a cada requisição);
        # o tempo real reconecta para entrar nas salas novas.
        await disconnect_user_sockets(user_id)
    return autorizacao.user_view(updated)


@api_router.get("/users/{user_id}/historico")
async def user_history(user_id: str, current_user: dict = Depends(get_current_user)):
    """Últimas mudanças de permissão da conta (quem, quando, antes e depois)."""
    target = await db.users.find_one({"id": user_id}, {"_id": 0, "id": 1})
    if not target:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    return await db.user_audit.find({"user_id": user_id}, {"_id": 0}).sort("em", -1).to_list(30)


@api_router.get("/permissoes/catalogo")
async def permission_catalog(current_user: dict = Depends(get_current_user)):
    """Áreas, códigos e modelos, para a tela de usuário montar as caixas de marcar.
    `posso_liberar`: os códigos que quem está logado pode ligar ou desligar à mão."""
    catalogo = permissoes.catalogo()
    catalogo["posso_liberar"] = (sorted(permissoes.TODOS) if permissoes.cargo(current_user) == "superadmin"
                                 else catalogo["codigos_da_equipe"])
    catalogo["posso_dar_cargo"] = permissoes.cargo(current_user) == "superadmin"
    return catalogo

@api_router.delete("/users/{user_id}")
async def delete_user(user_id: str, current_user: dict = Depends(get_current_user)):
    """Desativa o usuário (is_active = false). Não apaga: preserva o histórico
    de quem fez cada pedido, cancelamento e fechamento de caixa."""
    target = await _get_user_target(user_id, current_user)
    if target["id"] == current_user["id"]:
        raise HTTPException(status_code=403, detail="Você não pode desativar a sua própria conta")
    if target.get("is_active", True) is not False:
        await db.users.update_one(
            {"id": user_id},
            {"$set": {
                "is_active": False,
                "deactivated_at": datetime.now(timezone.utc).isoformat(),
                "deactivated_by_id": current_user["id"],
            }, "$unset": {f: "" for f in autorizacao.PIN_FIELDS}},
        )
    await kiosk_sessions.revoke_user(db, user_id)
    await disconnect_user_sockets(user_id)
    return {"message": "Usuário desativado"}

@api_router.post("/users/{user_id}/revoke-sessions")
async def revoke_user_sessions(user_id: str, current_user: dict = Depends(get_current_user)):
    """"Desconectar telas": derruba todas as sessões do usuário. Ele precisa entrar de novo."""
    target = await _get_user_target(user_id, current_user)
    await db.users.update_one({"id": target["id"]}, {"$inc": {"token_version": 1}})
    sessions = await kiosk_sessions.revoke_user(db, target["id"])
    sockets = await disconnect_user_sockets(target["id"])
    logger.info(f"Sessões derrubadas: usuário {target['id']} por {current_user['id']} "
                f"({sessions} sessões, {sockets} conexões)")
    return {"revoked_sessions": sessions, "disconnected": sockets}

# ==================== CATEGORY ROUTES ====================
@api_router.get("/categories", response_model=List[dict], dependencies=[Depends(get_current_user)])
async def get_categories():
    return site_catalog.in_order(await db.categories.find({}, {"_id": 0}).to_list(100))

@api_router.post("/categories", response_model=dict)
async def create_category(category_data: CategoryBase, current_user: dict = Depends(get_current_user)):
    category = Category(**category_data.model_dump())
    cat_dict = category.model_dump()
    cat_dict["created_at"] = cat_dict["created_at"].isoformat()
    await db.categories.insert_one(cat_dict)
    return {k: v for k, v in cat_dict.items() if k != "_id"}

@api_router.put("/categories/order")
async def reorder_categories(data: CategoryOrder, current_user: dict = Depends(get_current_user)):
    """Ordem das seções na loja online e das categorias no Gestor: lista de ids, do primeiro ao último."""
    known = {c["id"] for c in await db.categories.find({}, {"_id": 0, "id": 1}).to_list(None)}
    if len(set(data.ids)) != len(data.ids) or not set(data.ids) <= known:
        raise HTTPException(status_code=400, detail="A lista de categorias mudou. Atualize a página e tente de novo.")
    for position, category_id in enumerate(data.ids):
        await db.categories.update_one({"id": category_id}, {"$set": {"sort_order": position}})
    return {"message": "Ordem salva"}

@api_router.put("/categories/{category_id}")
async def update_category(category_id: str, category_data: dict, current_user: dict = Depends(get_current_user)):
    await db.categories.update_one({"id": category_id}, {"$set": category_data})
    return {"message": "Category updated"}

@api_router.delete("/categories/{category_id}")
async def delete_category(category_id: str, current_user: dict = Depends(get_current_user)):
    await db.categories.delete_one({"id": category_id})
    return {"message": "Category deleted"}

# ==================== EXCLUSÃO LÓGICA (cardápio e estoque) ====================
# Nada é apagado do banco: o documento ganha deleted=True, motivo, autor e data,
# e cada exclusão/restauração entra em deletion_history. Pedidos antigos guardam
# nome e preço do item, então os relatórios continuam iguais.
NOT_DELETED = {"deleted": {"$ne": True}}
DELETION_FIELDS = {"deleted", "deleted_at", "deleted_by", "deleted_reason", "deletion_history"}


class DeletionRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=300)
    confirm: bool = False  # estoque: confirma a exclusão de insumo usado em receita


class RestoreRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=300)


def _actor(user: dict) -> dict:
    return {"id": user.get("id"), "name": user.get("name"), "role": user.get("role")}


async def _soft_delete(collection, doc_id: str, reason: str, user: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    entry = {"action": "excluido", "reason": reason.strip(), "by": _actor(user), "at": now}
    result = await collection.update_one(
        {"id": doc_id, **NOT_DELETED},
        {"$set": {"deleted": True, "deleted_at": now, "deleted_by": entry["by"], "deleted_reason": entry["reason"]},
         "$push": {"deletion_history": entry}})
    if result.matched_count == 0:
        if await collection.find_one({"id": doc_id}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=409, detail="Já está excluído")
        raise HTTPException(status_code=404, detail="Não encontrado")
    return await collection.find_one({"id": doc_id}, {"_id": 0})


async def _restore(collection, doc_id: str, reason: Optional[str], user: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    entry = {"action": "restaurado", "reason": (reason or "").strip() or None, "by": _actor(user), "at": now}
    result = await collection.update_one(
        {"id": doc_id, "deleted": True},
        {"$set": {"deleted": False, "deleted_at": None, "deleted_by": None, "deleted_reason": None},
         "$push": {"deletion_history": entry}})
    if result.matched_count == 0:
        if await collection.find_one({"id": doc_id}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=409, detail="Não está excluído")
        raise HTTPException(status_code=404, detail="Não encontrado")
    return await collection.find_one({"id": doc_id}, {"_id": 0})


def _sellable(product: Optional[dict]) -> bool:
    """Produto pode ser vendido: existe, está disponível e não foi excluído."""
    return bool(product) and product.get("is_available") is not False and not product.get("deleted")


# ==================== PRODUCT ROUTES ====================
@api_router.get("/products", response_model=List[dict], dependencies=[Depends(get_current_user)])
async def get_products():
    products = await db.products.find(NOT_DELETED, {"_id": 0}).to_list(500)
    return products

@api_router.get("/products/deleted", dependencies=[Depends(get_current_user)])
async def get_deleted_products():
    """Produtos excluídos (com motivo, autor, data e histórico), para restaurar."""
    products = await db.products.find({"deleted": True}, {"_id": 0}).to_list(1000)
    return sorted(products, key=lambda p: p.get("deleted_at") or "", reverse=True)

@api_router.get("/products/site-visibility", dependencies=[Depends(get_current_user)])
async def get_products_site_visibility():
    """{product_id: {visible, reason, used_in}}: o que aparece sozinho na loja online agora e,
    se não aparece, por quê. Mesma conta do cardápio público."""
    products, reasons, used, _ = await _site_catalog()
    return {p["id"]: {"visible": reasons[p["id"]] is None, "reason": reasons[p["id"]],
                      "used_in": sorted(used.get(p["id"], []))} for p in products}

@api_router.get("/products/{product_id}", dependencies=[Depends(get_current_user)])
async def get_product(product_id: str):
    product = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product

async def _checked_option_groups(groups, product_id: Optional[str] = None) -> list:
    """Valida as escolhas do produto e confere se os produtos ligados existem."""
    try:
        groups = product_options.normalize_groups(groups)
    except product_options.OptionsError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    for pid in product_options.linked_product_ids(groups):
        if pid == product_id:
            raise HTTPException(status_code=422, detail="Uma opção não pode consumir o próprio produto")
        if not await db.products.find_one({"id": pid, **NOT_DELETED}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=422, detail="Uma opção está ligada a um produto que não existe mais")
    return groups


async def _option_availability(product_ids) -> dict:
    """{product_id: pode sair}: produto à venda e, se controla estoque próprio (sem
    receita, ex.: refrigerante), com saldo maior que zero. Usado nas escolhas do site."""
    out = {}
    for pid in set(product_ids):
        product = await db.products.find_one({"id": pid}, {"_id": 0})
        ok = _sellable(product)
        recipe = await db.recipes.find_one({"product_id": pid}, {"_id": 0}) if ok else None
        if ok and not (recipe and recipe.get("ingredients")):
            own = await db.stock.find_one({"product_id": pid, **NOT_DELETED}, {"_id": 0})
            if own is not None and float(own.get("quantity") or 0) <= 0:
                ok = False
        out[pid] = ok
    return out


SITE_FEATURED_LABEL_MAX = 20


async def _site_catalog(with_groups: bool = True):
    """(produtos, {id: motivo ou None}, {id: [onde é escolha]}, {id: escolhas públicas}).
    with_groups=False: só a chave e os adicionais, sem conferir o saldo das opções."""
    products = await db.products.find(
        NOT_DELETED, _projection(PUBLIC_PRODUCT_FIELDS + SITE_PRODUCT_FIELDS)).to_list(None)
    categories = await db.categories.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(None)
    used = site_catalog.used_in(products)
    addon_categories = site_catalog.addon_category_ids(categories)
    reasons = {p["id"]: site_catalog.hidden_reason(p, used, addon_categories) for p in products}
    if not with_groups:
        return products, reasons, used, {}
    shown = [p for p in products if reasons[p["id"]] is None]
    # Escolhas: só nome e acréscimo das opções que podem sair agora (sem custo nem estoque).
    available = await _option_availability(
        pid for p in shown for pid in product_options.linked_product_ids(p.get("option_groups")))
    groups = {}
    for p in shown:
        groups[p["id"]] = product_options.public_groups(p.get("option_groups") or [], available)
        if groups[p["id"]] is None:
            reasons[p["id"]] = site_catalog.NO_OPTION
    return products, reasons, used, groups


async def _checked_site_fields(data: dict, product_id: Optional[str] = None) -> dict:
    """Preço no site (vazio = preço do salão) e acompanhamento incluso no site."""
    out = {}
    if "site_price" in data:
        raw = data["site_price"]
        if raw in (None, ""):
            out["site_price"] = None
        else:
            try:
                price = round(float(str(raw).replace(",", ".")), 2)
            except (TypeError, ValueError):
                raise HTTPException(status_code=422, detail="Preço no site inválido")
            if price <= 0 or price > 100000:
                raise HTTPException(status_code=422, detail="Preço no site deve ser maior que zero (ou deixe vazio)")
            out["site_price"] = price
    if "site_side_product_id" in data:
        side = str(data["site_side_product_id"] or "").strip() or None
        if side:
            if side == product_id:
                raise HTTPException(status_code=422, detail="O produto não pode acompanhar ele mesmo")
            if not await db.products.find_one({"id": side, **NOT_DELETED}, {"_id": 0, "id": 1}):
                raise HTTPException(status_code=422, detail="O acompanhamento escolhido não existe mais")
        out["site_side_product_id"] = side
    if "site_visible" in data:
        if not isinstance(data["site_visible"], bool):
            raise HTTPException(status_code=422, detail="Mostrar na loja online: use verdadeiro ou falso")
        out["site_visible"] = data["site_visible"]
    if "site_featured" in data:
        out["site_featured"] = data["site_featured"] is True
    if "site_featured_label" in data:
        label = " ".join(str(data["site_featured_label"] or "").split())
        if len(label) > SITE_FEATURED_LABEL_MAX:
            raise HTTPException(status_code=422,
                                detail=f"Texto do selo do destaque: no máximo {SITE_FEATURED_LABEL_MAX} letras")
        out["site_featured_label"] = label or None
    if "site_drink_by" in data:
        value = data["site_drink_by"] or None
        if value is not None and value not in bebidas_caixa.OPTIONS:
            raise HTTPException(status_code=422, detail="Bebida no pedido do site: escolha caixa ou bar")
        out["site_drink_by"] = value
    return out


def _site_price(product: dict) -> float:
    return site_catalog.direct_price(product)


async def _site_side(product: dict) -> Optional[dict]:
    """Produto que acompanha o lanche no site (ex.: batata 100 g), se ainda existe."""
    side_id = product.get("site_side_product_id")
    if not side_id:
        return None
    side = await db.products.find_one({"id": side_id}, {"_id": 0})
    return side if side and not side.get("deleted") else None


@api_router.post("/products", response_model=dict)
async def create_product(product_data: ProductBase, current_user: dict = Depends(get_current_user)):
    product_data.option_groups = await _checked_option_groups(product_data.option_groups)
    site = await _checked_site_fields(product_data.model_dump(
        include={"site_price", "site_side_product_id", "site_visible", "site_featured", "site_featured_label", "site_drink_by"}))
    for k, v in site.items():
        setattr(product_data, k, v)
    product = Product(**product_data.model_dump())
    prod_dict = product.model_dump()
    prod_dict["created_at"] = prod_dict["created_at"].isoformat()
    await db.products.insert_one(prod_dict)
    return {k: v for k, v in prod_dict.items() if k != "_id"}

@api_router.put("/products/{product_id}")
async def update_product(product_id: str, product_data: dict, current_user: dict = Depends(get_current_user)):
    # Exclusão e restauração só pelas rotas próprias (motivo, autor e histórico).
    product_data = {k: v for k, v in product_data.items() if k not in DELETION_FIELDS and k not in ("id", "_id")}
    if "cost" in product_data:
        try:
            product_data["cost"] = round(float(product_data["cost"] or 0), 2)
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="Custo inválido")
        if product_data["cost"] < 0:
            raise HTTPException(status_code=422, detail="Custo não pode ser negativo")
    if "option_groups" in product_data:
        product_data["option_groups"] = await _checked_option_groups(product_data["option_groups"], product_id)
    product_data.update(await _checked_site_fields(product_data, product_id))
    if product_data:
        await db.products.update_one({"id": product_id}, {"$set": product_data})
    return {"message": "Product updated"}

@api_router.delete("/products/{product_id}")
async def delete_product(product_id: str, data: DeletionRequest, current_user: dict = Depends(get_current_user)):
    """Exclusão lógica: some do cardápio, PDV, site e listas; continua nos relatórios antigos."""
    product = await _soft_delete(db.products, product_id, data.reason, current_user)
    logger.info("[CARDAPIO] Produto %s excluído por %s: %s", product_id, current_user.get("name"), data.reason)
    return {"message": "Produto excluído", "product": product}

@api_router.post("/products/{product_id}/restore")
async def restore_product(product_id: str, data: RestoreRequest, current_user: dict = Depends(get_current_user)):
    product = await _restore(db.products, product_id, data.reason, current_user)
    logger.info("[CARDAPIO] Produto %s restaurado por %s", product_id, current_user.get("name"))
    return {"message": "Produto restaurado", "product": product}

# ==================== TABLE ROUTES ====================
@api_router.get("/tables", response_model=List[dict], dependencies=[Depends(get_current_user)])
async def get_tables():
    tables = await db.tables.find({}, {"_id": 0}).to_list(100)
    return tables

@api_router.post("/tables", response_model=dict)
async def create_table(table_data: TableBase, current_user: dict = Depends(get_current_user)):
    existing = await db.tables.find_one({"number": table_data.number})
    if existing:
        raise HTTPException(status_code=400, detail="Table number already exists")
    table = Table(**table_data.model_dump())
    await db.tables.insert_one(table.model_dump())
    return table.model_dump()


async def validate_table_status_change(table_id: str, new_status: str):
    """Impede liberar ou limpar uma mesa que ainda possui pedidos abertos."""
    table = await db.tables.find_one({"id": table_id}, {"_id": 0})
    if not table:
        raise HTTPException(status_code=404, detail="Mesa não encontrada")

    if new_status in ("available", "reserved", "cleaning"):
        open_order = await db.orders.find_one({
            "table_id": table_id,
            "is_closed": False
        }, {"_id": 0, "id": 1})

        if open_order:
            raise HTTPException(
                status_code=409,
                detail="Mesa possui comanda aberta. Feche todas as comandas antes de liberar ou solicitar limpeza."
            )


@api_router.put("/tables/{table_id}")
async def update_table(table_id: str, table_data: dict, current_user: dict = Depends(get_current_user)):
    # Sem mesas_cadastro, só o status; capacidade, tipo e observação são do cadastro de mesas.
    if not permissoes.tem(current_user, "mesas_cadastro"):
        if set(table_data) - {"status"}:
            raise HTTPException(status_code=403, detail="Garçom e caixa só podem alterar o status da mesa")

    new_status = table_data.get("status")

    if new_status is not None:
        if new_status not in ("available", "occupied", "reserved", "cleaning"):
            raise HTTPException(status_code=400, detail="Status inválido")

        await validate_table_status_change(table_id, new_status)
    else:
        table = await db.tables.find_one({"id": table_id}, {"_id": 0})
        if not table:
            raise HTTPException(status_code=404, detail="Mesa não encontrada")

    # O vínculo do pedido é controlado pelo backend.
    safe_data = {
        key: value for key, value in table_data.items()
        if key in ("status", "capacity", "table_type", "note", "area")
    }
    if "area" in safe_data and safe_data["area"] not in (None, *reservations.AREAS):
        raise HTTPException(status_code=400, detail="Ambiente inválido")

    if not safe_data:
        raise HTTPException(status_code=400, detail="Nenhum campo válido")

    await db.tables.update_one(
        {"id": table_id},
        {"$set": safe_data}
    )

    await emit_staff("tables_updated", await get_tables())
    return {"message": "Table updated"}


@api_router.put("/tables/{table_id}/status", dependencies=[Depends(get_current_user)])
async def update_table_status(table_id: str, status_data: dict):
    """Atualiza o status sem permitir liberar mesas com comandas abertas."""
    new_status = status_data.get("status")

    if new_status not in ("available", "occupied", "reserved", "cleaning"):
        raise HTTPException(status_code=400, detail="Status inválido")

    await validate_table_status_change(table_id, new_status)

    await db.tables.update_one(
        {"id": table_id},
        {"$set": {"status": new_status}}
    )

    await emit_staff("tables_updated", await get_tables())
    return {"message": f"Status atualizado para {new_status}"}


@api_router.post("/tables/{table_id}/request-cleaning", dependencies=[Depends(get_current_user)])
async def request_table_cleaning(table_id: str):
    """Solicita limpeza somente após todas as comandas serem fechadas."""
    await validate_table_status_change(table_id, "cleaning")

    await db.tables.update_one(
        {"id": table_id},
        {"$set": {"status": "cleaning"}}
    )

    await emit_staff("tables_updated", await get_tables())
    return {"message": "Limpeza solicitada"}


@api_router.delete("/tables/{table_id}")
async def delete_table(table_id: str, current_user: dict = Depends(get_current_user)):
    await db.tables.delete_one({"id": table_id})
    return {"message": "Table deleted"}

# ==================== COMANDAS FÍSICAS ====================
class TabRangeCreate(BaseModel):
    start: int
    end: int

class TabLinkCreate(BaseModel):
    tab_number: int

async def refresh_table_after_order(table_id: Optional[str]):
    """Nunca libera uma mesa enquanto houver qualquer pedido aberto nela."""
    if not table_id:
        return
    remaining = await db.orders.find_one({"table_id": table_id, "is_closed": False}, {"_id": 0, "id": 1})
    await db.tables.update_one({"id": table_id}, {"$set": {
        "status": "occupied" if remaining else "available",
        "current_order_id": remaining["id"] if remaining else None,
    }})

async def release_physical_tab(order: dict):
    number = order.get("tab_number")
    if number is not None:
        await db.physical_tabs.update_one(
            {"number": number, "active_order_id": order["id"]},
            {"$set": {"active_order_id": None, "table_id": None}},
        )

@api_router.get("/tabs")
async def list_physical_tabs(current_user: dict = Depends(get_current_user)):
    tabs = await db.physical_tabs.find({}, {"_id": 0}).sort("number", 1).to_list(10000)
    return tabs

@api_router.get("/tabs/config")
async def physical_tabs_config(current_user: dict = Depends(get_current_user)):
    """Faixa das comandas físicas, para o frontend usar a mesma origem do servidor."""
    tab_min, tab_max = physical_tabs.tab_range()
    return {"min": tab_min, "max": tab_max}

@api_router.post("/tabs/range")
async def register_physical_tabs(data: TabRangeCreate, current_user: dict = Depends(get_current_user)):
    tab_min, tab_max = physical_tabs.tab_range()
    if data.end < data.start or not physical_tabs.in_range(data.start) or not physical_tabs.in_range(data.end):
        raise HTTPException(status_code=400,
                            detail=f"Intervalo inválido: as comandas devem estar entre {tab_min} e {tab_max}")
    created = 0
    for number in range(data.start, data.end + 1):
        result = await db.physical_tabs.update_one(
            {"number": number},
            {"$setOnInsert": physical_tabs.new_tab_doc(number)},
            upsert=True,
        )
        if result.upserted_id is not None:
            created += 1
    return {"created": created, "total_requested": data.end - data.start + 1}

@api_router.get("/tables/{table_id}/tabs")
async def get_table_tabs(table_id: str, current_user: dict = Depends(get_current_user)):
    return orders_for(current_user, await db.orders.find(
        {"table_id": table_id, "is_closed": False, "tab_number": {"$ne": None}},
        {"_id": 0},
    ).sort("tab_number", 1).to_list(1000))

@api_router.post("/tables/{table_id}/tabs")
async def link_physical_tab(table_id: str, data: TabLinkCreate, current_user: dict = Depends(get_current_user)):
    table = await db.tables.find_one({"id": table_id}, {"_id": 0})
    if not table:
        raise HTTPException(status_code=404, detail="Mesa não encontrada")
    if table.get("status") == "cleaning":
        raise HTTPException(status_code=400, detail="Mesa em limpeza")
    if not physical_tabs.in_range(data.tab_number):
        raise HTTPException(status_code=400, detail=physical_tabs.out_of_range_message(data.tab_number))
    order = Order(table_id=table_id, table_number=table["number"],
                  waiter_id=current_user.get("id"), waiter_name=current_user.get("name"),
                  tab_number=data.tab_number, items=[])
    order_doc = order.model_dump()
    order_doc["created_at"] = order_doc["created_at"].isoformat()
    # Reserva a comanda atomicamente, evitando duas mesas com o mesmo número.
    locked = await db.physical_tabs.update_one(
        {"number": data.tab_number, "active_order_id": None},
        {"$set": {"active_order_id": order.id, "table_id": table_id}},
    )
    if locked.modified_count != 1:
        exists = await db.physical_tabs.find_one({"number": data.tab_number}, {"_id": 0})
        if not exists:
            raise HTTPException(status_code=404, detail="Comanda não cadastrada")
        raise HTTPException(status_code=409, detail="Comanda já está em uso")
    try:
        # Nº do pedido no Gestor, por dia de operação (order_numbers.py).
        order_doc.update(await order_numbers.assign(db))
        await db.orders.insert_one(order_doc)
        await db.tables.update_one({"id": table_id}, {"$set": {"status": "occupied", "current_order_id": order.id}})
    except Exception:
        await db.physical_tabs.update_one(
            {"number": data.tab_number, "active_order_id": order.id},
            {"$set": {"active_order_id": None, "table_id": None}},
        )
        raise
    await emit_staff("tables_updated", await get_tables())
    return {k: v for k, v in order_doc.items() if k != "_id"}

# ==================== ORDER ROUTES ====================
@api_router.get("/orders", response_model=List[dict], dependencies=[Depends(get_current_user)])
async def get_orders(status_filter: Optional[str] = Query(None, alias="status"), is_closed: Optional[bool] = None):
    query = {}
    if status_filter:
        query["status"] = status_filter
    if is_closed is not None:
        query["is_closed"] = is_closed
    orders = await db.orders.find(query, {"_id": 0}).to_list(500)
    return orders

async def list_open_orders():
    """Todos os pedidos abertos, do mais antigo para o mais novo.

    Sem limite fixo: com um limite (antes 100) o caixa e a cozinha deixavam de
    ver pedidos sem aviso. São só os abertos, então o volume é pequeno.
    """
    return await db.orders.find({"is_closed": False}, {"_id": 0}).sort(
        [("created_at", 1), ("_id", 1)]).to_list(None)

def orders_for(user: dict, data):
    """Pedido(s) para quem pediu: telefone, endereço e troco só para quem tem caixa ou
    pedidos online (a mesma regra dos avisos em tempo real, emit_orders)."""
    return with_charge(data) if permissoes.ve_dados_cliente(user) else strip_customer_data(data)

def with_charge(data):
    """Pedido do site com `charge` (aviso de cobrança, cobranca.py) e `pick_drinks` (bebidas que o caixa
    põe na embalagem, bebidas_caixa.py). Não são gravados.
    Só para quem vê os dados do cliente: códigos caixa ou pedidos_online (orders_for)."""
    if isinstance(data, list):
        return [with_charge(o) for o in data]
    return {**data, "charge": cobranca.aviso(data), "pick_drinks": bebidas_caixa.notice(data)} if andamento.do_site(data) else data

@api_router.get("/orders/open")
async def get_open_orders(current_user: dict = Depends(get_current_user)):
    return orders_for(current_user, await list_open_orders())

@api_router.get("/orders/table/{table_id}")
async def get_table_order(table_id: str, current_user: dict = Depends(get_current_user)):
    order = await db.orders.find_one({"table_id": table_id, "is_closed": False}, {"_id": 0})
    return orders_for(current_user, order)

@api_router.get("/orders/{order_id}")
async def get_order(order_id: str, current_user: dict = Depends(get_current_user)):
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return orders_for(current_user, order)

async def _apply_counter_flags(items: list) -> None:
    """Marca os itens de balcão pelo cadastro do produto, nunca pelo que veio na requisição.

    Item de balcão já nasce entregue: não aparece nas telas de preparo e não
    paga os 10% (order_billing.fee_base_cents). A baixa de estoque continua
    no fechamento, como nos demais itens.
    """
    ids = list({i.get("product_id") for i in items if i.get("product_id")})
    flagged = set()
    if ids:
        async for product in db.products.find({"id": {"$in": ids}, "counter_item": True}, {"_id": 0, "id": 1}):
            flagged.add(product["id"])
    for item in items:
        item["counter_item"] = item.get("product_id") in flagged
        if item["counter_item"] and item.get("status") in (None, "pending"):
            item["status"] = "delivered"


async def _mark_cashier_drinks(items: list) -> None:
    """Pedido do site: bebida simples fica com o caixa, não com o bar (bebidas_caixa.py)."""
    products = await db.products.find({"id": {"$in": list(bebidas_caixa.product_ids(items))}, "type": "drink"}, {
        "_id": 0, "id": 1, "name": 1, "type": 1, "category_id": 1, "counter_item": 1, "site_drink_by": 1}).to_list(None)
    if products:
        names = {c["id"]: c.get("name") for c in await _all_categories()}
        bebidas_caixa.mark(items, {p["id"] for p in products if bebidas_caixa.is_simple(p, names.get(p.get("category_id")))})


async def _prepare_for_kds(items: list, site: bool = False) -> None:
    """Todo envio de itens passa por aqui: marca os de balcão e grava a hora do envio (kds_batches.py)."""
    await _apply_counter_flags(items)
    if site:
        await _mark_cashier_drinks(items)
    kds_batches.stamp(items)


async def _apply_launch_promotions(items: list, channel) -> None:
    """Promoção gerencial no LANÇAMENTO (promotions.py): o item guarda o preço cheio,
    o preço com desconto e o nome da promoção. channel=None (NostFood/iFood/99): nada."""
    if not channel or not items:
        return
    active = await db.promotions.find({"is_active": True}, {"_id": 0}).to_list(None)
    if not active:
        return
    moment = promotions.now_local()
    products = {}
    for item in items:
        if item.get("is_courtesy") or item.get("promo_id"):
            continue
        pid = item.get("product_id")
        if pid not in products:
            products[pid] = await db.products.find_one({"id": pid}, {"_id": 0})
        best = promotions.best_for(active, products[pid], billing.cents(item.get("unit_price")), channel, moment)
        if best:
            promotions.apply_to_item(item, *best)


async def _append_items(order: dict, items: list, extra_set: Optional[dict] = None) -> dict:
    """Acrescenta itens a um pedido aberto e recalcula os totais.

    Gravação condicionada à versão da cobrança: se um pagamento parcial,
    desconto ou fechamento entrou no meio, relê a comanda e tenta de novo.
    """
    for _attempt in range(3):
        order["items"].extend(items)
        # Itens cancelados não somam; 10% só no salão e fora do balcão (order_billing.totals).
        update_set = {"items": order["items"], **billing.totals(order), **(extra_set or {})}
        saved = await db.orders.update_one(
            {"id": order["id"], "is_closed": False, "billing_version": order.get("billing_version")},
            {"$set": update_set, "$inc": {"billing_version": 1}}
        )
        if saved.matched_count == 1:
            break
        order = await db.orders.find_one({"id": order["id"], "is_closed": False})
        if not order:
            raise HTTPException(status_code=409, detail="A comanda foi fechada enquanto o pedido era lançado")
    else:
        raise HTTPException(status_code=409, detail="A comanda está sendo alterada no caixa; tente lançar de novo")
    return await db.orders.find_one({"id": order["id"]}, {"_id": 0})


class CashierItem(BaseModel):
    product_id: str
    quantity: int = Field(ge=1, le=99)
    notes: Optional[str] = Field(default=None, max_length=200)


class CashierItems(BaseModel):
    items: List[CashierItem] = Field(min_length=1, max_length=50)


async def _items_from_catalog(data: CashierItems, user: dict) -> tuple:
    """Monta itens a partir do cadastro (nome, preço e tipo do servidor, nunca da tela).

    Devolve (itens, avisos de estoque). Falta de saldo só avisa.
    """
    ids = list({i.product_id for i in data.items})
    products = {p["id"]: p for p in await db.products.find({"id": {"$in": ids}}, {"_id": 0}).to_list(length=None)}
    now_iso = datetime.now(timezone.utc).isoformat()
    items = []
    for wanted in data.items:
        product = products.get(wanted.product_id)
        if not _sellable(product):
            raise HTTPException(status_code=422, detail="Produto não encontrado ou indisponível")
        item = OrderItem(product_id=product["id"], product_name=product["name"], quantity=wanted.quantity,
                         unit_price=float(product["price"]), type=product.get("type", "food"),
                         notes=(wanted.notes or "").strip() or None).model_dump()
        item["created_at"] = now_iso
        item["added_by"] = {"id": user.get("id"), "name": user.get("name"), "role": user.get("role")}
        items.append(item)
    return items, (await validate_stock(items)) or []


@api_router.post("/orders/{order_id}/items")
async def cashier_add_items(order_id: str, data: CashierItems,
                            current_user: dict = Depends(get_current_user)):
    """Caixa lança itens numa mesa/comanda aberta ou numa venda de balcão.

    Itens comuns vão para as telas de preparo; itens de balcão já nascem entregues.
    """
    order = await _load_open_order(order_id)
    if order.get("source") == "online" or order.get("external_source"):
        raise HTTPException(status_code=409, detail="Pedido online: os itens vêm da plataforma")
    items, stock_warnings = await _items_from_catalog(data, current_user)
    await _apply_launch_promotions(items, promotions.order_channel(order))
    await _prepare_for_kds(items)
    updated = await _append_items(order, items)
    await emit_order_updates(items)
    await emit_staff('order_updated', {"order_id": order_id})
    return {**updated, "stock_warnings": stock_warnings}


@api_router.post("/orders/counter")
async def create_counter_sale(data: CashierItems,
                              current_user: dict = Depends(get_current_user)):
    """Venda avulsa de balcão: sem mesa e sem comanda, sem 10%, com Nº do pedido.

    O caixa fecha na hora pelo fluxo normal de pagamento (close_order).
    """
    await _open_register_or_409()
    items, stock_warnings = await _items_from_catalog(data, current_user)
    order = Order(table_id="", table_number=0, items=[]).model_dump()
    order.update({
        "table_id": None, "table_number": None,
        "order_type": "counter", "service_fee_percentage": 0,
        "created_at": order["created_at"].isoformat(),
        "items": items, "billing_version": 0,
        "created_by": {"id": current_user.get("id"), "name": current_user.get("name")},
    })
    await _apply_launch_promotions(order["items"], promotions.order_channel(order))
    await _prepare_for_kds(order["items"])
    order.update(billing.totals(order))
    order.update(await order_numbers.assign(db))
    await db.orders.insert_one(order)
    order.pop("_id", None)
    await emit_order_updates(order["items"])
    await emit_staff('order_updated', {"order_id": order["id"]})
    return {**order, "stock_warnings": stock_warnings}


@api_router.post("/orders", response_model=dict)
async def create_order(order_data: OrderCreate, current_user: dict = Depends(get_current_user)):
    # Vincula automaticamente o garcom autenticado quando aplicavel
    if current_user and current_user.get("role") in ("waiter", "admin", "superadmin"):
        order_data.waiter_id = current_user.get("id")
        order_data.waiter_name = current_user.get("name")
    # Confere o saldo: falta de estoque só avisa (stock_warnings), nunca bloqueia
    stock_warnings = (await validate_stock(order_data.items)) or []
    
    # Pedidos com comanda física nunca são mesclados com outra comanda.
    if order_data.tab_number is not None:
        existing_order = await db.orders.find_one({
            "table_id": order_data.table_id, "tab_number": order_data.tab_number,
            "is_closed": False,
        })
        if not existing_order:
            raise HTTPException(status_code=409, detail="Vincule a comanda à mesa antes de lançar produtos")
    else:
        # Atendimento tradicional: só reutiliza pedido SEM comanda física.
        active_tab = await db.orders.find_one({
            "table_id": order_data.table_id, "is_closed": False,
            "tab_number": {"$ne": None},
        })
        if active_tab:
            raise HTTPException(status_code=409, detail="Selecione uma comanda física antes de lançar produtos")
        existing_order = await db.orders.find_one({
            "table_id": order_data.table_id, "is_closed": False,
            "$or": [{"tab_number": None}, {"tab_number": {"$exists": False}}],
        })
    
    if existing_order:
        # Add items to existing order
        items = [OrderItem(**item.model_dump()).model_dump() for item in order_data.items]
        for item in items:
            item["created_at"] = item["created_at"].isoformat()
        await _apply_launch_promotions(items, promotions.order_channel(existing_order))
        await _prepare_for_kds(items)

        extra = {}
        # Preserva waiter se pedido ainda nao tem
        if not existing_order.get("waiter_id") and order_data.waiter_id:
            extra = {"waiter_id": order_data.waiter_id, "waiter_name": order_data.waiter_name}
        updated_order = await _append_items(existing_order, items, extra)

        # Emit events for kitchen and bar
        await emit_order_updates(items)
        return {**orders_for(current_user, updated_order), "stock_warnings": stock_warnings}
    
    # Create new traditional order only if table has no active physical tabs.
    if order_data.tab_number is None:
        active_tab = await db.orders.find_one({
            "table_id": order_data.table_id, "is_closed": False,
            "tab_number": {"$ne": None},
        })
        if active_tab:
            raise HTTPException(status_code=409, detail="Selecione uma comanda física antes de lançar produtos")

    # Create new order
    order = Order(
        table_id=order_data.table_id,
        table_number=order_data.table_number,
        waiter_id=order_data.waiter_id,
        waiter_name=order_data.waiter_name,
        tab_number=order_data.tab_number,
        items=[OrderItem(**item.model_dump()) for item in order_data.items]
    )
    
    order_dict = order.model_dump()
    order_dict["created_at"] = order_dict["created_at"].isoformat()
    for item in order_dict["items"]:
        item["created_at"] = item["created_at"].isoformat()
    await _apply_launch_promotions(order_dict["items"], promotions.order_channel(order_dict))
    await _prepare_for_kds(order_dict["items"])
    order_dict.update(billing.totals(order_dict))
    order_dict["billing_version"] = 0

    # Nº do pedido no Gestor, por dia de operação (order_numbers.py).
    order_dict.update(await order_numbers.assign(db))
    await db.orders.insert_one(order_dict)
    await db.tables.update_one(
        {"id": order_data.table_id},
        {"$set": {"status": TableStatus.OCCUPIED.value, "current_order_id": order.id}}
    )
    
    # Emit events
    await emit_order_updates(order_dict["items"])
    await emit_staff('tables_updated', await get_tables())
    
    return {**{k: v for k, v in order_dict.items() if k != "_id"}, "stock_warnings": stock_warnings}

@api_router.post("/orders/online", response_model=dict)
async def create_online_order(
    order_data: OnlineOrderCreate,
    current_user: dict = Depends(get_current_user),
):
    """Cria manualmente um pedido online recebido de iFood/99Food/Outro.

    Reusa o mesmo modelo `orders` do sistema (mesma colecao, mesma estrutura de itens,
    mesmo fluxo de estoque/receita). NAO aplica taxa de servico de 10%.
    """
    platform = (order_data.platform or "").strip().lower()
    if platform not in ("ifood", "99food", "other"):
        raise HTTPException(status_code=400, detail="Plataforma inválida (ifood | 99food | other)")
    delivery_type = (order_data.delivery_type or "").strip().lower()
    if delivery_type not in ("delivery", "pickup"):
        raise HTTPException(status_code=400, detail="Tipo inválido (delivery | pickup)")
    external_number = (order_data.external_order_number or "").strip()
    if not external_number:
        raise HTTPException(status_code=400, detail="Informe o número do pedido externo")
    if not order_data.items:
        raise HTTPException(status_code=400, detail="Pedido deve ter pelo menos 1 item")

    # Confere o saldo: falta de estoque só avisa (stock_warnings), nunca bloqueia
    stock_warnings = (await validate_stock(order_data.items)) or []

    # Monta itens no mesmo formato dos pedidos normais
    items_out = []
    for it in order_data.items:
        oi = OrderItem(**it.model_dump()).model_dump()
        oi["created_at"] = oi["created_at"].isoformat()
        items_out.append(oi)
    # Promoção só no "Outro" (balcão); iFood/99 têm o preço da plataforma.
    await _apply_launch_promotions(items_out, promotions.order_channel({"source": "online", "platform": platform}))
    await _prepare_for_kds(items_out)

    subtotal = sum(i["unit_price"] * i["quantity"] for i in items_out)

    order_dict = {
        "id": str(uuid.uuid4()),
        # Campos ja existentes no modelo (compativel com orders antigos):
        "table_id": None,
        "table_number": None,
        "waiter_id": current_user.get("id"),
        "waiter_name": current_user.get("name"),
        "items": items_out,
        "status": OrderStatus.PENDING.value,
        "subtotal": subtotal,
        "service_fee": 0.0,
        "service_fee_percentage": 0,  # online: sem 10%
        "total": subtotal,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "closed_at": None,
        "is_closed": False,
        "is_comp": False,
        # Campos de identificacao online (mesmo padrao ja usado em /public/pedido):
        "source": "online",
        "origin": platform,  # ifood | 99food | other (mais especifico que "web")
        "platform": platform,
        "external_order_number": external_number,
        "delivery_type": delivery_type,
        # Metadata de auditoria
        "created_by_id": current_user.get("id"),
        "created_by_name": current_user.get("name"),
    }
    order_dict.update(_item_adjustment_totals(order_dict))

    # Nº do pedido no Gestor, por dia de operação (order_numbers.py).
    order_dict.update(await order_numbers.assign(db))
    await db.orders.insert_one(order_dict)

    # Reusa exatamente o mesmo emitter para atualizar Cozinha e Bar
    await emit_order_updates(items_out)
    await emit_orders('new_online_order', {
        "order_id": order_dict["id"],
        "platform": platform,
        "external_order_number": external_number,
        "delivery_type": delivery_type,
        "total": subtotal,
        "items_count": len(items_out),
    })

    return {**{k: v for k, v in order_dict.items() if k != "_id"}, "stock_warnings": stock_warnings}

async def emit_order_updates(items):
    items = [i for i in items if not i.get("counter_item")]  # balcão não vai para os KDS
    food_items = [i for i in items if i.get("type") == OrderItemType.FOOD.value]
    drink_items = [i for i in items if i.get("type") == OrderItemType.DRINK.value]
    
    if food_items:
        kitchen_orders = await list_open_orders()
        await emit_orders('kitchen_update', kitchen_orders)
    
    if drink_items:
        bar_orders = await list_open_orders()
        await emit_orders('bar_update', bar_orders)

@api_router.put("/orders/{order_id}/item/{item_id}/status", dependencies=[Depends(get_current_user)])
async def update_item_status(order_id: str, item_id: str, status_data: dict):
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.get("is_closed"):  # tela da cozinha atrasada: não desfaz o "entregue" do fechamento
        raise HTTPException(status_code=409, detail=fechamento.ja_fechado(order))

    etapa_antes = andamento.etapa(order)
    target_item = None
    previous_status = None
    for item in order["items"]:
        if item["id"] == item_id:
            previous_status = item["status"]
            item["status"] = status_data["status"]
            if item["status"] != previous_status:
                kds_batches.mark_status(item, item["status"])
            target_item = item
            break
    
    if not target_item:
        raise HTTPException(status_code=404, detail="Item not found")
    
    new_status = status_data["status"]
    
    # Baixa automática de estoque: só quando muda para "delivered" pela primeira vez
    if new_status == "delivered" and previous_status != "delivered" and not target_item.get("stock_deducted"):
        if nostfood.is_nostfood(order):
            await nostfood.safe_deduct(order, target_item)  # falha vira pendência, não trava o KDS
        else:
            await deduct_item_stock(target_item, target_item["quantity"])
            target_item["stock_deducted"] = True
    
    saved = await db.orders.update_one({"id": order_id, "is_closed": {"$ne": True}}, {"$set": {"items": order["items"]}})
    if saved.matched_count != 1:  # o caixa fechou no meio
        raise await _recusa_de_fechamento(order_id, BILLING_CONFLICT)
    await nostfood.on_item_status_changed(order_id, new_status)
    
    # Emit updates
    updated_order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    await emit_orders('kitchen_update', await list_open_orders())
    await emit_orders('bar_update', await list_open_orders())
    await emit_orders('order_updated', updated_order)
    avisos_pedido.ao_mudar(db, etapa_antes, updated_order)  # WhatsApp: desligado por padrão
    
    # Emitir atualização de estoque em tempo real
    if new_status == "delivered" and previous_status != "delivered":
        stock_list = await db.stock.find(NOT_DELETED, {"_id": 0}).to_list(500)
        await emit_admins('stock_updated', stock_list)
    
    return {"message": "Item status updated"}

# ==================== OBSERVAÇÃO NOVA PARA O KDS ====================
# Qualquer pedido (mesa, comanda, balcão, online, NostFood). As rotas antigas em
# /api/integrations/nostfood/pedidos/{id}/observacao chamam estas mesmas funções.


async def add_order_observation(order_id: str, body: dict, current_user: dict) -> dict:
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        obs = order_observations.build(order, body, current_user, now_iso)
    except order_observations.ObservationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await db.orders.update_one({"id": order_id}, {"$push": {"observations": obs}})
    # Texto, item e autor (equipe): sem dados do cliente.
    await emit_staff("order_observation", {"order_id": order_id, "observation": obs})
    await emit_order_updates(order.get("items", []))
    return obs


async def ack_order_observation(order_id: str, obs_id: str, body: dict, current_user: dict) -> dict:
    station = str((body or {}).get("station") or "").strip().lower()
    if station not in kds_cancel.KDS_STATIONS:
        raise HTTPException(status_code=400, detail="Informe a tela: kitchen, bar ou grill")
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    observations = order.get("observations") or []
    obs = next((o for o in observations if o.get("id") == obs_id), None)
    if not obs:
        raise HTTPException(status_code=404, detail="Observação não encontrada")
    by = {"by_id": current_user.get("id"), "by_name": current_user.get("name"),
          "at": datetime.now(timezone.utc).isoformat()}
    try:
        order_observations.apply_ack(obs, station, by)
    except order_observations.ObservationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await db.orders.update_one({"id": order_id}, {"$set": {"observations": observations}})
    await emit_order_updates(order.get("items", []))
    return obs


@api_router.post("/orders/{order_id}/observacao")
async def create_order_observation(order_id: str, body: dict,
                                   current_user: dict = Depends(get_current_user)):
    """Observação nova (pedido inteiro ou um item) para o KDS. Body: {text, item_id?}."""
    return await add_order_observation(order_id, body, current_user)


@api_router.post("/orders/{order_id}/observacao/{obs_id}/ciente")
async def confirm_order_observation(order_id: str, obs_id: str, body: dict,
                                    current_user: dict = Depends(get_current_user)):
    """Tela do KDS confirma que viu a observação. Body: {station}."""
    return await ack_order_observation(order_id, obs_id, body, current_user)


def _refuse_if_partially_paid(order: dict, action: str) -> None:
    """Comanda com pagamento parcial não é cancelada nem vira cortesia inteira: estorne antes."""
    if billing.paid_cents(order) > 0:
        raise HTTPException(
            status_code=409,
            detail=f"Esta comanda já tem {billing.brl(billing.paid_cents(order))} pagos. "
                   f"Estorne os pagamentos parciais antes de {action}.")


def _refuse_if_change_is_out(order: dict) -> None:
    try:
        troco_delivery.checar_mudanca(order)
    except troco_delivery.TrocoError as exc:
        raise _troco_http(exc)


async def _change_back_on_cancel(order: dict, user: dict, now_iso: str) -> tuple:
    """Cancelamento com o motoboy na rua: o troco volta para a gaveta do caixa aberto, sem pagamento.
    Devolve (campos do pedido, movimento do caixa ou None)."""
    if not troco_delivery.na_rua(order):
        return {}, None
    register = await db.cash_registers.find_one({"is_open": True}, {"_id": 0, "id": 1})
    if not register:
        raise HTTPException(status_code=409, detail="Abra o caixa para receber de volta o troco do motoboy")
    dc = order["delivery_cash"]
    back = {**dc, "status": "returned", "returned_at": now_iso, "returned_by_id": user.get("id"),
            "returned_by_name": user.get("name"), "return_register_id": register["id"], "received_amount": 0}
    movement = {"id": str(uuid.uuid4()), "register_id": register["id"], "type": "delivery_change_back",
                "amount": dc.get("change_amount"), "reason": f"Troco devolvido · {troco_delivery.rotulo(order)} cancelado",
                "order_id": order["id"], "created_by": user.get("id"), "created_at": now_iso} if dc.get("change_amount") else None
    return {"delivery_cash": back}, movement


def _cancel_reason(data: dict) -> str:
    reason = data.get("reason")
    reason = reason.strip() if isinstance(reason, str) else ""
    if not reason:
        raise HTTPException(status_code=400, detail="Informe o motivo do cancelamento")
    return reason


@api_router.patch("/orders/{order_id}/cancel")
async def cancel_order(order_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    """Cancela uma comanda aberta. Body: {reason, pin, device_id}; admin logado só o motivo."""
    reason = _cancel_reason(data)
    admin = await _authorize_admin(current_user, data, "Cancelar comanda")

    order = await db.orders.find_one({"id": order_id})
    if not order:
        raise HTTPException(status_code=404, detail="Comanda não encontrada")
    if order.get("is_closed"):
        raise HTTPException(status_code=400, detail=fechamento.ja_fechado(order))
    if order.get("status") == OrderStatus.CANCELLED.value:
        raise HTTPException(status_code=400, detail="Comanda já cancelada")
    _refuse_if_partially_paid(order, "cancelar a comanda")

    now_iso = datetime.now(timezone.utc).isoformat()
    change_back, change_movement = await _change_back_on_cancel(order, current_user, now_iso)
    # Condicionado à versão da cobrança: um pagamento parcial no meio impede o cancelamento.
    saved = await db.orders.update_one(
        {"id": order_id, "is_closed": False, "billing_version": order.get("billing_version")},
        {"$set": {
            **change_back,
            "status": OrderStatus.CANCELLED.value,
            "is_closed": True,
            "closed_at": now_iso,
            "cancelled_at": now_iso,
            "cancelled_by_id": admin.get("id"),
            "cancelled_by_name": admin.get("name"),
            "cancelled_by_cashier_id": current_user.get("id"),
            "cancelled_by_cashier_name": current_user.get("name"),
            "cancellation_reason": reason,
            # Aviso de cancelado no KDS até cada tela dar "Ciente".
            **kds_cancel.order_cancel_fields(order),
        }, "$inc": {"billing_version": 1}}
    )
    if saved.matched_count != 1:
        raise await _recusa_de_fechamento(order_id, BILLING_CONFLICT)
    if change_movement:
        await db.cash_movements.insert_one(change_movement)
    # Libera a mesa
    await release_physical_tab(order)
    await refresh_table_after_order(order.get("table_id"))
    await emit_staff('tables_updated', await get_tables())
    await emit_staff('order_closed', {"order_id": order_id})
    await emit_order_updates(order.get("items", []))
    await emit_staff('kds_cancelled', {"order_id": order_id})
    logger.info(f"[CANCEL] {current_user.get('name')} cancelou pedido {order_id} autorizado por {admin.get('name')} — {reason}")
    return {"message": "Comanda cancelada", "cancelled_by": admin.get("name"), "reason": reason}

def _order_total(order: dict, subtotal: float, service_fee: float) -> float:
    """Total = subtotal + serviço + taxa de entrega - descontos (nunca negativo).

    Recalcular só subtotal + serviço perdia a taxa de entrega dos pedidos de delivery.
    """
    delivery_fee = float(order.get("delivery_fee") or 0)
    discount = float(order.get("discount") or 0)
    return round(max(0.0, subtotal + service_fee + delivery_fee - discount), 2)

# ==================== COBRANÇA NO CAIXA (order_billing.py) ====================
# Cortesia por quantidade, desconto por item, pagamento parcial e estorno.
# Toda mudança de cobrança grava com `billing_version` (+1 a cada mudança): se
# outra pessoa mexeu na comanda entre a leitura e a gravação, nada é gravado (409).

BILLING_CONFLICT = "A comanda mudou enquanto você editava (outro lançamento ou pagamento). Confira e tente de novo."


def _item_adjustment_totals(order: dict) -> dict:
    """Totais separados de desconto manual, cortesia e promoção dos itens."""
    t = billing.totals(order)
    return {k: t[k] for k in ("item_discount_total", "item_courtesy_total", "item_promo_total")}


def _billing_http(exc: billing.BillingError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


async def _authorize_admin(current_user: dict, data: dict, what: str) -> dict:
    """Quem autorizou a ação protegida: o admin logado ou o dono do PIN (autorizacao.py)."""
    return await autorizacao.autorizar(current_user, data, what)


async def _recusa_de_fechamento(order_id: str, se_aberto: str, esperar: bool = False) -> HTTPException:
    """409 de quem perdeu a corrida: diz quem fechou e a que horas; se o pedido segue aberto, `se_aberto`.

    esperar=True: o MongoDB recusou porque outra transação está gravando o pedido agora. Espera ela
    terminar (até 1 s) para poder dizer o nome."""
    for tentativa in range(10 if esperar else 1):
        if tentativa:
            await asyncio.sleep(0.1)
        atual = await db.orders.find_one({"id": order_id}, {"_id": 0}) or {}
        if atual.get("is_closed"):
            return HTTPException(status_code=409, detail=fechamento.ja_fechado(atual))
    return HTTPException(status_code=409, detail=se_aberto)


async def _baixar_estoque_do_fechado(order: dict) -> None:
    """Baixa o que ainda não baixou de um pedido que ACABOU de ser fechado por esta requisição.

    Só quem ganhou o fechamento chega aqui, então dois caixas não baixam em dobro. O pedido já está
    fechado: falha de um item fica registrada e não derruba a resposta."""
    changed = False
    for item in order.get("items", []):
        if item.get("status") == "cancelled" or item.get("stock_deducted"):
            continue
        if nostfood.is_nostfood(order):
            await nostfood.safe_deduct(order, item)  # falha vira pendência do item
            changed = True
            continue
        try:
            await deduct_item_stock(item, item["quantity"], order_code=order.get("id", ""))
            item["stock_deducted"] = True
            changed = True
        except Exception as e:  # noqa: BLE001
            logger.exception(f"[fechamento] Baixa falhou para {item.get('product_name')}")
            await record_stock_failure(
                "erro_inesperado", item.get("product_id"),
                f"{item.get('product_name') or 'item'}: baixa não executada ({type(e).__name__}); item ficou sem baixa",
                order.get("id", ""))
    if changed:
        await db.orders.update_one({"id": order["id"]}, {"$set": {"items": order["items"]}})


async def _load_open_order(order_id: str) -> dict:
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Comanda não encontrada")
    if order.get("is_closed"):
        raise HTTPException(status_code=400, detail=fechamento.ja_fechado(order))
    try:
        billing.ensure_editable(order)
        troco_delivery.checar_mudanca(order)
    except billing.BillingError as exc:
        raise _billing_http(exc)
    except troco_delivery.TrocoError as exc:
        raise _troco_http(exc)
    return order


async def _save_billing(order: dict, session=None) -> dict:
    """Recalcula os totais e grava itens + totais, condicionado à versão lida."""
    new_totals = billing.totals(order)
    try:
        billing.ensure_total_covers_paid(order, new_totals)
    except billing.BillingError as exc:
        raise _billing_http(exc)
    saved = await db.orders.update_one(
        {"id": order["id"], "is_closed": False, "billing_version": order.get("billing_version")},
        {"$set": {"items": order["items"], **new_totals}, "$inc": {"billing_version": 1}},
        session=session,
    )
    if saved.matched_count != 1:
        raise HTTPException(status_code=409, detail=BILLING_CONFLICT)
    return await db.orders.find_one({"id": order["id"]}, {"_id": 0})


@api_router.patch("/orders/{order_id}/item/{item_id}/courtesy")
async def mark_item_courtesy(order_id: str, item_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    """Cortesia por item, por quantidade (ex.: 1 de 3 lanches: a linha vira 2 + 1 cortesia).

    Body: {is_courtesy, reason, quantity?, pin, device_id}. Marcar pede o PIN; desmarcar não. Preço zero, continua baixando estoque.
    Desmarcar devolve o preço guardado (regra do PR #8) e junta a linha de volta.
    """
    order = await _load_open_order(order_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    marking = bool(data.get("is_courtesy", True))
    approver = None
    if marking:
        if not isinstance(data.get("reason"), str) or not data["reason"].strip():
            raise HTTPException(status_code=400, detail="Informe o motivo da cortesia")
        approver = await _authorize_admin(current_user, data, "Cortesia")
    try:
        if marking:
            billing.mark_courtesy(order, item_id, data.get("quantity"), data.get("reason"), current_user, now_iso,
                                  approver)
        else:
            item = order["items"][billing.find_index(order, item_id)]
            fallback = None
            if item.get("is_courtesy") and item.get("courtesy_original_price") is None:
                # Cortesia marcada antes de o preço ser guardado: usa o cadastro.
                product = await db.products.find_one({"id": item.get("product_id")}, {"_id": 0})
                fallback = product.get("price", 0) if product else None
            billing.unmark_courtesy(item, fallback)
            billing.merge_back(order, item)
    except billing.BillingError as exc:
        raise _billing_http(exc)
    updated = await _save_billing(order)
    await emit_orders('order_updated', updated)
    if approver:
        logger.info(f"[CORTESIA] pedido={order_id} item={item_id} por={current_user.get('name')} "
                    f"autorizado_por={approver.get('name')} — {data['reason'].strip()}")
    return updated


@api_router.patch("/orders/{order_id}/item/{item_id}/discount")
async def apply_item_discount(order_id: str, item_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    """Desconto manual por item. Body: {quantity?, type: value|percent, value, reason,
    pin?, device_id?}. Caixa dá até 10%; acima disso, com o PIN de um administrador.
    `value` em R$ é por unidade. Não acumula com promoção (vale o maior)."""
    order = await _load_open_order(order_id)
    try:
        billing.ensure_salon_billing(order)
        pct = billing.preview_discount(order, item_id, data.get("type"), data.get("value"))
    except billing.BillingError as exc:
        raise _billing_http(exc)
    approver = None
    if pct > billing.CASHIER_MAX_DISCOUNT_PCT:
        approver = await _authorize_admin(
            current_user, data, f"Desconto acima de {billing.CASHIER_MAX_DISCOUNT_PCT}% ({pct:g}%)")
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        _, warning = billing.apply_discount(order, item_id, data.get("quantity"), data.get("type"),
                                            data.get("value"), data.get("reason"), current_user, approver, now_iso)
    except billing.BillingError as exc:
        raise _billing_http(exc)
    updated = await _save_billing(order)
    await emit_orders('order_updated', updated)
    logger.info(f"[DESCONTO] pedido={order_id} item={item_id} {pct:g}% por={current_user.get('name')}"
                f"{' autorizado_por=' + approver.get('name') if approver and approver is not current_user else ''}")
    return {**updated, "warning": warning} if warning else updated


@api_router.delete("/orders/{order_id}/item/{item_id}/discount")
async def remove_item_discount(order_id: str, item_id: str, current_user: dict = Depends(get_current_user)):
    """Tira o desconto manual do item (volta ao preço cheio ou ao da promoção)."""
    order = await _load_open_order(order_id)
    try:
        item = billing.remove_discount(order, item_id)
        billing.merge_back(order, item)
    except billing.BillingError as exc:
        raise _billing_http(exc)
    updated = await _save_billing(order)
    await emit_orders('order_updated', updated)
    return updated


# ---------------------------------------------------------------- tirar os 10% (taxa_servico.py)
@api_router.post("/orders/{order_id}/service-fee/remove")
async def remove_service_fee(order_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    """Caixa tira os 10% sem gerente. Body: {reason_code, reason_text?}. Só presencial."""
    order = await _load_open_order(order_id)
    try:
        taxa_servico.checar_retirada(order)
        mot = taxa_servico.motivo(data)
    except billing.BillingError as exc:
        raise _billing_http(exc)
    valor = billing.totals(order)["service_fee"]
    register = await db.cash_registers.find_one({"is_open": True}, {"_id": 0, "id": 1})
    rec = taxa_servico.registro(order, valor, mot, current_user, register and register["id"])
    order["service_fee_percentage"] = 0
    new_totals = billing.totals(order)
    saved = await db.orders.update_one(
        {"id": order["id"], "is_closed": False, "billing_version": order.get("billing_version")},
        {"$set": {**new_totals, "service_fee_removal": {k: rec[k] for k in (
            "id", "amount", "percentage", "reason_code", "reason_label", "reason_text",
            "removed_by_id", "removed_by_name", "removed_at")}},
         "$inc": {"billing_version": 1}})
    if saved.matched_count != 1:
        raise HTTPException(status_code=409, detail="A comanda mudou enquanto isso. Abra de novo e tente outra vez")
    await db.service_fee_removals.insert_one(dict(rec))
    updated = await db.orders.find_one({"id": order_id}, {"_id": 0})
    await emit_orders('order_updated', updated)
    logger.info(f"[10% RETIRADO] pedido={order_id} valor={valor} motivo={mot['code']} por={current_user.get('name')}")
    return updated


@api_router.post("/orders/{order_id}/service-fee/restore")
async def restore_service_fee(order_id: str, current_user: dict = Depends(get_current_user)):
    """Devolve os 10% enquanto a comanda não fecha."""
    order = await _load_open_order(order_id)
    removal = order.get("service_fee_removal")
    if not removal:
        raise HTTPException(status_code=409, detail="Os 10% desta comanda não foram retirados")
    order["service_fee_percentage"] = removal.get("percentage") or billing.SERVICE_FEE_DEFAULT
    new_totals = billing.totals(order)
    saved = await db.orders.update_one(
        {"id": order["id"], "is_closed": False, "billing_version": order.get("billing_version")},
        {"$set": {**new_totals, "service_fee_removal": None}, "$inc": {"billing_version": 1}})
    if saved.matched_count != 1:
        raise HTTPException(status_code=409, detail="A comanda mudou enquanto isso. Abra de novo e tente outra vez")
    await db.service_fee_removals.update_one(
        {"id": removal.get("id")},
        {"$set": {"restored_at": datetime.now(timezone.utc).isoformat(), "restored_by_name": current_user.get("name")}})
    updated = await db.orders.find_one({"id": order_id}, {"_id": 0})
    await emit_orders('order_updated', updated)
    return updated


async def _service_fee_removed_between(start: str, end: str) -> dict:
    """Lista "10% retirados" do período do caixa (taxa_servico.resumo_do_caixa)."""
    retiradas = await db.service_fee_removals.find(
        {"removed_at": {"$gte": start, "$lte": end}}, {"_id": 0}).to_list(2000)
    ids = list({r.get("order_id") for r in retiradas})
    pedidos = await db.orders.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "status": 1, "is_closed": 1}).to_list(2000) if ids else []
    return taxa_servico.resumo_do_caixa(retiradas, {p["id"]: p for p in pedidos})


# ---------------------------------------------------------------- troco do delivery (troco_delivery.py)
def _troco_http(exc: "troco_delivery.TrocoError") -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


@api_router.post("/orders/{order_id}/delivery/dispatch")
async def dispatch_delivery_cash(order_id: str, current_user: dict = Depends(get_current_user)):
    """Saiu para entrega. Em dinheiro, o troco (troco para − total) sai da gaveta do caixa aberto;
    nas outras formas só fica registrada a saída (o cliente vê "Saiu para entrega")."""
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    if andamento.do_site(order) and andamento.e_entrega(order) and order.get("payment_method") != "cash":
        return await _dispatch_without_change(order, current_user)
    try:
        troco_delivery.checar_saida(order)
    except troco_delivery.TrocoError as exc:
        raise _troco_http(exc)
    register = await db.cash_registers.find_one({"is_open": True}, {"_id": 0})
    if not register:
        raise HTTPException(status_code=409, detail="Abra o caixa antes de entregar o troco ao motoboy")
    troco = troco_delivery.troco_centavos(order)
    now_iso = datetime.now(timezone.utc).isoformat()
    dc = {"status": "out", "change_amount": troco / 100, "change_for": order.get("change_for"),
          "total": order.get("total"), "out_at": now_iso, "out_by_id": current_user.get("id"),
          "out_by_name": current_user.get("name"), "out_register_id": register["id"]}
    saved = await db.orders.update_one({"id": order_id, "is_closed": False, "delivery_cash": None},
                                       {"$set": {"delivery_cash": dc, **andamento.campos_da_saida(current_user, now_iso)}})
    if saved.modified_count != 1:
        raise HTTPException(status_code=409, detail="A saída para entrega já foi registrada")
    if troco:
        await db.cash_movements.insert_one({
            "id": str(uuid.uuid4()), "register_id": register["id"], "type": "delivery_change_out",
            "amount": troco / 100, "reason": f"Troco do motoboy · {troco_delivery.rotulo(order)}",
            "order_id": order_id, "created_by": current_user["id"], "created_at": now_iso})
    updated = await db.orders.find_one({"id": order_id}, {"_id": 0})
    await emit_staff("order_updated", {"order_id": order_id})
    return updated


async def _dispatch_without_change(order: dict, current_user: dict) -> dict:
    """Saída de entrega que não leva troco (cartão, voucher, Pix)."""
    if order.get("is_closed"):
        raise HTTPException(status_code=409, detail=fechamento.ja_fechado(order))
    if order.get("is_closed") or order.get("status") == "cancelled":
        raise HTTPException(status_code=409, detail="Pedido já finalizado ou cancelado")
    saved = await db.orders.update_one(
        {"id": order["id"], "is_closed": False, "delivery_out_at": None},
        {"$set": andamento.campos_da_saida(current_user, datetime.now(timezone.utc).isoformat())})
    if saved.modified_count != 1:
        raise HTTPException(status_code=409, detail="A saída para entrega já foi registrada")
    await emit_staff("order_updated", {"order_id": order["id"]})
    return await db.orders.find_one({"id": order["id"]}, {"_id": 0})


async def _return_without_change(order: dict, data: dict, current_user: dict) -> dict:
    """Volta de entrega em cartão, voucher ou Pix: fecha pelo valor que falta, calculado aqui.

    `method` só é preciso quando o motoboy recebeu de outra forma (ou no "cartão" antigo do site,
    que não diz se é crédito ou débito). O valor nunca vem da tela."""
    if order.get("is_closed"):
        raise HTTPException(status_code=409, detail=fechamento.ja_fechado(order))
    if not order.get("delivery_out_at"):
        raise HTTPException(status_code=409, detail="Registre primeiro a saída para entrega")
    falta = billing.remaining_cents(order)
    metodo = (data or {}).get("method") or order.get("payment_method")
    if falta > 0 and metodo not in ("credit", "debit", "voucher", "pix", "cash"):
        raise HTTPException(status_code=422, detail="Informe como o cliente pagou: crédito, débito, voucher, Pix ou dinheiro")
    pagamentos = [{"method": metodo, "amount": falta / 100}] if falta > 0 else []
    await close_order(order["id"], {"payments": pagamentos}, current_user)
    return await db.orders.find_one({"id": order["id"]}, {"_id": 0})


@api_router.post("/orders/{order_id}/delivery/return")
async def confirm_delivery_cash_return(order_id: str, data: Optional[dict] = None,
                                       current_user: dict = Depends(get_current_user)):
    """Motoboy voltou: entra o valor recebido do cliente e o pedido fecha pago."""
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    if andamento.do_site(order) and andamento.e_entrega(order) and order.get("payment_method") != "cash":
        return await _return_without_change(order, data, current_user)
    if order.get("is_closed"):
        raise HTTPException(status_code=409, detail=fechamento.ja_fechado(order))
    try:
        troco_delivery.checar_volta(order)
    except troco_delivery.TrocoError as exc:
        raise _troco_http(exc)
    register = await db.cash_registers.find_one({"is_open": True}, {"_id": 0})
    if not register:
        raise HTTPException(status_code=409, detail="Abra o caixa para receber o dinheiro do motoboy")
    recebido = troco_delivery.recebido_centavos(order)
    now_iso = datetime.now(timezone.utc).isoformat()
    dc = {**order["delivery_cash"], "status": "returned", "returned_at": now_iso,
          "returned_by_id": current_user.get("id"), "returned_by_name": current_user.get("name"),
          "return_register_id": register["id"], "received_amount": recebido / 100}
    saved = await db.orders.update_one(
        {"id": order_id, "is_closed": False},
        {"$set": {"items": fechamento.entregar_itens(order.get("items", [])), "delivery_cash": dc,
                  "is_closed": True, "closed_at": now_iso, **fechamento.por(current_user),
                  "status": OrderStatus.DELIVERED.value, "payment_status": "paid",
                  "settlement_status": nostfood.PAID_AT_REGISTER}})
    if saved.modified_count != 1:
        raise await _recusa_de_fechamento(order_id, "O pedido mudou. Confira e tente de novo")
    pay = Payment(order_id=order_id, amount=recebido / 100, method="cash").model_dump()
    pay.update({"created_at": now_iso, "created_by_id": current_user["id"], "created_by_name": current_user.get("name"),
                "register_id": register["id"], "kind": "delivery_return"})
    await db.payments.insert_one(pay)
    await _baixar_estoque_do_fechado(order)
    updated = await db.orders.find_one({"id": order_id}, {"_id": 0})
    await emit_staff("order_closed", {"order_id": order_id})
    return updated


DELIVERY_CARD_FIELDS = ("id", "order_code", "order_number", "customer_name", "customer_phone", "address", "delivery_zone",
                        "payment_method", "voucher_brand", "change_for", "total", "created_at", "delivery_out_at",
                        "delivery_out_by_name", "delivery_cash", "source", "origin", "delivery_type", "status", "is_closed")


@api_router.get("/deliveries/settlement")
async def deliveries_settlement(current_user: dict = Depends(get_current_user)):
    """Entregas do site: as que esperam sair, as que estão na rua e o acerto do motoboy por forma de pagamento.

    `received` conta as entregas fechadas desde a abertura do caixa atual."""
    site = {"source": "online", "origin": "web", "delivery_type": "delivery", "is_test": {"$ne": True}}
    abertos = await db.orders.find({**site, "is_closed": False, "status": {"$ne": "cancelled"}}, {"_id": 0}).sort(
        "created_at", 1).to_list(None)
    abertos = [o for o in abertos if andamento.do_site(o)]
    na_rua = [o for o in abertos if andamento.saiu(o)]

    def card(o):
        return {**{k: o.get(k) for k in DELIVERY_CARD_FIELDS}, "step": andamento.etapa(o), "charge": cobranca.aviso(o),
                "pick_drinks": bebidas_caixa.notice(o)}
    register = await db.cash_registers.find_one({"is_open": True}, {"_id": 0, "id": 1, "opened_at": 1})
    fechados, pagamentos = [], []
    if register:
        fechados = [o for o in await db.orders.find(
            {**site, "is_closed": True, "closed_at": {"$gte": register["opened_at"]}}, {"_id": 0}).to_list(None)
            if o.get("status") != "cancelled" and not o.get("is_comp") and nostfood.site_paid_at_register(o)]
        pagamentos = await db.payments.find({"order_id": {"$in": [o["id"] for o in fechados]}}, {"_id": 0}).to_list(None)
    return {"register_open": bool(register),
            "waiting": [card(o) for o in abertos if not andamento.saiu(o)], "out": [card(o) for o in na_rua],
            "to_receive": cobranca.a_receber(na_rua), "received": cobranca.recebido(fechados, pagamentos)}


async def _delivery_change_for_register(register_id: str) -> tuple:
    """(ajuste do esperado em centavos, trocos pendentes) para o caixa (troco_delivery.py)."""
    pedidos = await db.orders.find(
        {"$or": [{"delivery_cash.status": "out"}, {"delivery_cash.return_register_id": register_id}]},
        {"_id": 0}).to_list(None)
    return troco_delivery.ajuste_e_pendentes(register_id, pedidos)


async def _open_register_or_409(session=None) -> dict:
    register = await db.cash_registers.find_one({"is_open": True}, {"_id": 0}, session=session)
    if not register:
        raise HTTPException(status_code=409, detail="Abra o caixa antes de receber pagamentos")
    return register


@api_router.post("/orders/{order_id}/partial-payments")
async def create_partial_payment(order_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    """Recebe PARTE da conta. Body: {payments: [{method, amount}], amount?} ou
    {payments, items: [{item_id, quantity}]} (valor dos itens + 10% do salão).

    A comanda continua aberta com "Pago" e "Falta pagar". Cada pagamento grava
    forma, valor, autor e horário e entra no caixa na hora (db.payments + total_sales).
    """
    order = await _load_open_order(order_id)
    try:
        billing.ensure_salon_billing(order)
    except billing.BillingError as exc:
        raise _billing_http(exc)
    await _open_register_or_409()

    remaining = billing.remaining_cents(order)
    if remaining <= 0:
        raise HTTPException(status_code=409, detail="Não há valor a pagar nesta comanda")
    chosen = []
    split_part = data.get("split_part")
    plan = order.get("split_plan")
    try:
        if split_part is not None:
            # Uma parte da conta dividida em N (POST /orders/{id}/split).
            if isinstance(split_part, bool) or not isinstance(split_part, int):
                raise billing.BillingError("Parte inválida")
            if not billing.split_is_current(order):
                raise billing.BillingError("A conta mudou depois da divisão: divida de novo", 409)
            part = next((p for p in plan["parts"] if p["index"] == split_part), None)
            if not part:
                raise billing.BillingError("Parte não encontrada", 404)
            if part.get("status") == "paid":
                raise billing.BillingError(f"A parte {split_part} já foi paga", 409)
            target = billing.cents(part["amount"])
        elif data.get("items"):
            target, chosen = billing.items_share_cents(order, data.get("items"))
            billing.mark_items_paid(order, chosen)
            all_paid = all(billing.paid_qty(i) >= billing.qty(i) for i in billing.active_items(order)
                           if billing.cents(i.get("unit_price")) > 0)
            if target > remaining:
                # Parte já paga por valor: os itens levam só o que falta.
                target = remaining
            elif all_paid and remaining - target <= len(chosen) + 1:
                # Últimos itens: leva o resto exato (sem sobrar centavo do arredondamento dos 10%).
                target = remaining
        else:
            amount = data.get("amount")
            if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount):
                raise billing.BillingError("Valor inválido")
            target = billing.cents(amount)
    except billing.BillingError as exc:
        raise _billing_http(exc)
    if target <= 0:
        raise HTTPException(status_code=400, detail="O valor deve ser maior que zero")
    if target > remaining:
        raise HTTPException(status_code=409, detail=f"Valor maior que o que falta pagar ({billing.brl(remaining)})")

    normalized = _validate_close_payments(target, data.get("payments"), False)
    lines, change = billing.settle_change(normalized, target)

    now_iso = datetime.now(timezone.utc).isoformat()
    partial_id = str(uuid.uuid4())
    entry = {
        "id": partial_id,
        "kind": "partial",
        "amount": billing.money(target),
        "payments": [{"method": p["method"], "amount": billing.money(p["amount_cents"])} for p in lines],
        "change": billing.money(change),
        "items": chosen,
        "created_at": now_iso,
        "created_by_id": current_user.get("id"),
        "created_by_name": current_user.get("name"),
        "status": "active",
    }
    order_set = {"items": order["items"], "paid_amount": billing.money(billing.paid_cents(order) + target)}
    if split_part is not None:
        entry["split_part"] = split_part
        for p in plan["parts"]:
            if p["index"] == split_part:
                p.update({"status": "paid", "partial_id": partial_id, "paid_at": now_iso})
        order_set["split_plan"] = plan
    try:
        async with await client.start_session() as session:
            async with session.start_transaction():
                register = await _open_register_or_409(session=session)
                saved = await db.orders.update_one(
                    {"id": order_id, "is_closed": False, "billing_version": order.get("billing_version")},
                    {"$set": order_set,
                     "$push": {"partial_payments": {**entry, "register_id": register["id"]}},
                     "$inc": {"billing_version": 1}},
                    session=session,
                )
                if saved.matched_count != 1:
                    raise _OrderAlreadyClosed()
                docs = []
                for p in lines:
                    doc = Payment(order_id=order_id, amount=p["amount_cents"] / 100, method=p["method"]).model_dump()
                    doc.update({
                        "created_at": now_iso, "created_by_id": current_user.get("id"),
                        "created_by_name": current_user.get("name"), "register_id": register["id"],
                        "kind": "partial", "partial_id": partial_id, "change_cents": p.get("change_cents", 0),
                    })
                    docs.append(doc)
                await db.payments.insert_many(docs, session=session)
                await db.cash_registers.update_one(
                    {"id": register["id"], "is_open": True},
                    {"$inc": {"total_sales": target / 100}}, session=session)
    except _OrderAlreadyClosed:
        raise HTTPException(status_code=409, detail=BILLING_CONFLICT)
    except PyMongoError as exc:
        if _is_write_conflict(exc):
            raise HTTPException(status_code=409, detail=BILLING_CONFLICT)
        logger.error("[partial_payment] falha na transação (%s); nada foi gravado", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Falha ao registrar o pagamento. Nada foi gravado; tente novamente.")

    updated = await db.orders.find_one({"id": order_id}, {"_id": 0})
    await emit_orders('order_updated', updated)
    logger.info(f"[PARCIAL] pedido={order_id} valor={billing.brl(target)} por={current_user.get('name')}")
    return {"order": updated, "partial_payment": entry, "change": billing.money(change),
            "remaining": billing.money(billing.remaining_cents(updated))}


class SplitRequest(BaseModel):
    people: int = Field(ge=2, le=billing.MAX_SPLIT_PEOPLE)


@api_router.post("/orders/{order_id}/split")
async def split_bill(order_id: str, data: SplitRequest, current_user: dict = Depends(get_current_user)):
    """Divide o que falta pagar em N partes iguais (centavo que sobra na 1ª).

    Cada parte é paga em POST /partial-payments com {split_part, payments}
    (uma ou mais formas). Dividir de novo substitui as partes ainda não pagas.
    """
    order = await _load_open_order(order_id)
    try:
        billing.ensure_salon_billing(order)
        remaining = billing.remaining_cents(order)
        if remaining <= 0:
            raise billing.BillingError("Não há valor a pagar nesta comanda", 409)
        amounts = billing.split_parts(remaining, data.people)
    except billing.BillingError as exc:
        raise _billing_http(exc)
    now_iso = datetime.now(timezone.utc).isoformat()
    plan = {"people": data.people, "base": billing.money(remaining),
            "created_at": now_iso, "created_by_name": current_user.get("name"),
            "parts": [{"index": i + 1, "amount": billing.money(a), "status": "open"}
                      for i, a in enumerate(amounts)]}
    saved = await db.orders.update_one(
        {"id": order_id, "is_closed": False, "billing_version": order.get("billing_version")},
        {"$set": {"split_plan": plan}, "$inc": {"billing_version": 1}})
    if saved.matched_count != 1:
        raise HTTPException(status_code=409, detail=BILLING_CONFLICT)
    updated = await db.orders.find_one({"id": order_id}, {"_id": 0})
    await emit_orders('order_updated', updated)
    return updated


@api_router.delete("/orders/{order_id}/split")
async def cancel_split(order_id: str, current_user: dict = Depends(get_current_user)):
    """Desfaz a divisão. Partes já pagas continuam como pagamentos parciais."""
    order = await _load_open_order(order_id)
    await db.orders.update_one({"id": order_id, "is_closed": False}, {"$unset": {"split_plan": ""}})
    updated = await db.orders.find_one({"id": order_id}, {"_id": 0})
    await emit_orders('order_updated', updated)
    return updated


@api_router.post("/orders/{order_id}/partial-payments/{partial_id}/reverse")
async def reverse_partial_payment(order_id: str, partial_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    """Estorno de pagamento parcial: só admin (logado ou com o PIN dele), com motivo,
    só com a comanda aberta. Os pagamentos saem de db.payments para db.payment_reversals."""
    reason = (data.get("reason") or "").strip() if isinstance(data.get("reason"), str) else ""
    if not reason:
        raise HTTPException(status_code=400, detail="Informe o motivo do estorno")
    admin = await _authorize_admin(current_user, data, "Estorno")
    order = await _load_open_order(order_id)
    partials = order.get("partial_payments") or []
    entry = next((p for p in partials if p.get("id") == partial_id), None)
    if not entry:
        raise HTTPException(status_code=404, detail="Pagamento parcial não encontrado")
    if entry.get("status") == "reversed":
        raise HTTPException(status_code=409, detail="Pagamento já estornado")

    amount = billing.cents(entry.get("amount"))
    billing.mark_items_paid(order, entry.get("items"), sign=-1)
    now_iso = datetime.now(timezone.utc).isoformat()
    plan = order.get("split_plan")
    reversal_set = {}
    if plan and entry.get("split_part") is not None:
        # A parte volta a ficar "a pagar" na divisão.
        for p in plan.get("parts", []):
            if p.get("partial_id") == partial_id:
                p.update({"status": "open", "partial_id": None, "paid_at": None})
        reversal_set["split_plan"] = plan
    entry.update({"status": "reversed", "reversed_at": now_iso, "reversal_reason": reason,
                  "reversed_by_id": admin.get("id"), "reversed_by_name": admin.get("name"),
                  "reversed_by_cashier_id": current_user.get("id"),
                  "reversed_by_cashier_name": current_user.get("name")})
    try:
        async with await client.start_session() as session:
            async with session.start_transaction():
                saved = await db.orders.update_one(
                    {"id": order_id, "is_closed": False, "billing_version": order.get("billing_version")},
                    {"$set": {"items": order["items"], "partial_payments": partials,
                              "paid_amount": billing.money(max(0, billing.paid_cents(order) - amount)),
                              **reversal_set},
                     "$inc": {"billing_version": 1}},
                    session=session,
                )
                if saved.matched_count != 1:
                    raise _OrderAlreadyClosed()
                docs = await db.payments.find({"order_id": order_id, "partial_id": partial_id}, {"_id": 0},
                                              session=session).to_list(None)
                for doc in docs:
                    doc.update({"reversed_at": now_iso, "reversal_reason": reason,
                                "reversed_by_id": admin.get("id"), "reversed_by_name": admin.get("name")})
                if docs:
                    await db.payment_reversals.insert_many(docs, session=session)
                await db.payments.delete_many({"order_id": order_id, "partial_id": partial_id}, session=session)
                register_id = entry.get("register_id") or (docs[0].get("register_id") if docs else None)
                if register_id:
                    await db.cash_registers.update_one(
                        {"id": register_id, "is_open": True},
                        {"$inc": {"total_sales": -amount / 100}}, session=session)
    except _OrderAlreadyClosed:
        raise HTTPException(status_code=409, detail=BILLING_CONFLICT)
    except PyMongoError as exc:
        if _is_write_conflict(exc):
            raise HTTPException(status_code=409, detail=BILLING_CONFLICT)
        logger.error("[partial_reverse] falha na transação (%s); nada foi gravado", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Falha ao estornar. Nada foi gravado; tente novamente.")

    updated = await db.orders.find_one({"id": order_id}, {"_id": 0})
    await emit_orders('order_updated', updated)
    logger.info(f"[ESTORNO] pedido={order_id} parcial={partial_id} valor={billing.brl(amount)} "
                f"por={current_user.get('name')} autorizado_por={admin.get('name')} — {reason}")
    return {"order": updated, "reversed": entry}


# ==================== JUNTAR COMANDAS E MESAS (Fase 3.4) ====================

class OrderMerge(BaseModel):
    target_order_id: str


class TableMove(BaseModel):
    to_table_id: str


async def _refresh_after_move(table_ids) -> None:
    for table_id in {t for t in table_ids if t}:
        await refresh_table_after_order(table_id)
    open_orders = await list_open_orders()
    await emit_orders('kitchen_update', open_orders)
    await emit_orders('bar_update', open_orders)
    await emit_staff('tables_updated', await get_tables())


async def _merge_orders(source_id: str, target_id: str, user: dict) -> dict:
    """Junta a comanda de origem na de destino, numa transação (order_moves.merge).

    Itens e pagamentos parciais vão para o destino marcando de onde vieram; os
    pagamentos em db.payments passam a apontar para o destino. A origem sai de
    `orders` e fica arquivada em `merged_orders`.
    """
    source = await db.orders.find_one({"id": source_id}, {"_id": 0})
    target = await db.orders.find_one({"id": target_id}, {"_id": 0})
    if not source or not target:
        raise HTTPException(status_code=404, detail="Comanda não encontrada")
    try:
        order_moves.check_mergeable(source, target)
    except billing.BillingError as exc:
        raise _billing_http(exc)
    now_iso = datetime.now(timezone.utc).isoformat()
    merged = order_moves.merge(source, target, user, now_iso)
    fields = ["items", "partial_payments", "paid_amount", "merged_orders", "waiter_id", "waiter_name",
              *billing.totals(merged).keys()]
    set_fields = {k: merged[k] for k in fields if k in merged}
    try:
        async with await client.start_session() as session:
            async with session.start_transaction():
                saved = await db.orders.update_one(
                    {"id": target_id, "is_closed": False, "billing_version": target.get("billing_version")},
                    {"$set": set_fields, "$unset": {"split_plan": ""}, "$inc": {"billing_version": 1}},
                    session=session)
                if saved.matched_count != 1:
                    raise _OrderAlreadyClosed()
                removed = await db.orders.delete_one(
                    {"id": source_id, "is_closed": False, "billing_version": source.get("billing_version")},
                    session=session)
                if removed.deleted_count != 1:
                    raise _OrderAlreadyClosed()
                await db.merged_orders.insert_one({
                    **source, "merged_into": target_id, "merged_into_number": target.get("order_number"),
                    "merged_at": now_iso, "merged_by_id": user.get("id"), "merged_by_name": user.get("name"),
                }, session=session)
                moved = {"$set": {"order_id": target_id, "moved_from_order_id": source_id}}
                await db.payments.update_many({"order_id": source_id}, moved, session=session)
                await db.payment_reversals.update_many({"order_id": source_id}, moved, session=session)
    except _OrderAlreadyClosed:
        raise HTTPException(status_code=409, detail=BILLING_CONFLICT)
    except PyMongoError as exc:
        if _is_write_conflict(exc):
            raise HTTPException(status_code=409, detail=BILLING_CONFLICT)
        logger.error("[merge_orders] falha na transação (%s); nada foi gravado", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Falha ao juntar. Nada foi gravado; tente novamente.")
    await release_physical_tab(source)
    logger.info(f"[JUNTAR] {order_moves.label(source)} -> {order_moves.label(target)} por={user.get('name')}")
    return await db.orders.find_one({"id": target_id}, {"_id": 0})


@api_router.post("/orders/{order_id}/merge")
async def merge_order(order_id: str, data: OrderMerge, current_user: dict = Depends(get_current_user)):
    """Junta esta comanda em outra (caixa e admin). Vale o Nº da comanda de destino."""
    source = await db.orders.find_one({"id": order_id}, {"_id": 0, "table_id": 1})
    updated = await _merge_orders(order_id, data.target_order_id, current_user)
    await _refresh_after_move([(source or {}).get("table_id"), updated.get("table_id")])
    await emit_orders('order_updated', updated)
    return updated


async def _move_table(table_id: str, data: TableMove, user: dict, *, merge_tables: bool) -> dict:
    if table_id == data.to_table_id:
        raise HTTPException(status_code=400, detail="Escolha outra mesa")
    src = await db.tables.find_one({"id": table_id}, {"_id": 0})
    dst = await db.tables.find_one({"id": data.to_table_id}, {"_id": 0})
    if not src or not dst:
        raise HTTPException(status_code=404, detail="Mesa não encontrada")
    if dst.get("status") == "cleaning":
        raise HTTPException(status_code=409, detail=f"Mesa {dst['number']} em limpeza")
    src_orders = await db.orders.find({"table_id": table_id, "is_closed": False}, {"_id": 0}).to_list(None)
    dst_orders = await db.orders.find({"table_id": dst["id"], "is_closed": False}, {"_id": 0}).to_list(None)
    try:
        plan = order_moves.table_move_plan(src_orders, dst_orders, merge_tables=merge_tables)
    except billing.BillingError as exc:
        raise _billing_http(exc)
    history = {"from_table": src["number"], "to_table": dst["number"],
               "kind": "merge" if dst_orders else "transfer",
               "at": datetime.now(timezone.utc).isoformat(),
               "by_id": user.get("id"), "by_name": user.get("name")}
    if plan["move"]:
        await db.orders.update_many(
            {"id": {"$in": plan["move"]}, "is_closed": False},
            {"$set": {"table_id": dst["id"], "table_number": dst["number"]}, "$push": {"table_moves": history}})
        await db.physical_tabs.update_many(
            {"active_order_id": {"$in": plan["move"]}}, {"$set": {"table_id": dst["id"]}})
    for source_id, target_id in plan["merge"]:
        await _merge_orders(source_id, target_id, user)
    await _refresh_after_move([table_id, dst["id"]])
    logger.info(f"[MESA] {history['kind']} mesa {src['number']} -> {dst['number']} por={user.get('name')}")
    return {"from_table": src["number"], "to_table": dst["number"], "kind": history["kind"],
            "moved": len(plan["move"]), "merged": len(plan["merge"])}


@api_router.post("/tables/{table_id}/transfer")
async def transfer_table(table_id: str, data: TableMove,
                         current_user: dict = Depends(get_current_user)):
    """Cliente mudou de lugar: tudo da mesa vai para uma mesa LIVRE (caixa, admin e garçom)."""
    return await _move_table(table_id, data, current_user, merge_tables=False)


@api_router.post("/tables/{table_id}/merge")
async def merge_table(table_id: str, data: TableMove, current_user: dict = Depends(get_current_user)):
    """Junta a mesa em outra ocupada (caixa e admin). Comandas físicas continuam separadas."""
    return await _move_table(table_id, data, current_user, merge_tables=True)


@api_router.patch("/orders/{order_id}/item/{item_id}/cancel")
async def cancel_order_item(order_id: str, item_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    """Cancela um item individual (total ou parcial) de uma comanda ABERTA.

    Exige motivo e o PIN de um administrador (mesmo padrao de /orders/{id}/cancel).
    Comportamento de estoque:
      - Se item.stock_deducted = False: apenas marca cancelado; nao sera deduzido.
      - Se item.stock_deducted = True: usa data.restore_stock (bool). Se True, devolve; se False, mantem baixa.

    Cancelamento parcial: cria uma linha adicional com quantity=cancel_qty e status='cancelled'
    contendo toda a metadata; a linha original permanece com quantidade reduzida.
    """
    reason = _cancel_reason(data)
    admin = await _authorize_admin(current_user, data, "Cancelar item")

    # --- Quantidade a cancelar ---
    try:
        cancel_qty = int(data.get("quantity") or 0)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Quantidade inválida")
    if cancel_qty <= 0:
        raise HTTPException(status_code=400, detail="Quantidade deve ser maior que zero")

    order = await db.orders.find_one({"id": order_id})
    if not order:
        raise HTTPException(status_code=404, detail="Comanda não encontrada")
    if order.get("is_closed"):
        raise HTTPException(status_code=400, detail="Comanda fechada é somente leitura")
    _refuse_if_change_is_out(order)

    # --- Localiza o item ---
    idx = next((i for i, it in enumerate(order.get("items", [])) if it.get("id") == item_id), -1)
    if idx == -1:
        raise HTTPException(status_code=404, detail="Item não encontrado")
    item = order["items"][idx]
    if item.get("status") == "cancelled":
        raise HTTPException(status_code=400, detail="Item já cancelado")
    current_qty = int(item.get("quantity") or 0)
    if cancel_qty > current_qty:
        raise HTTPException(status_code=400, detail="Quantidade a cancelar maior que a atual")
    # Unidade já paga (pagamento parcial por item) não é cancelada: estorne antes.
    unpaid_qty = current_qty - billing.paid_qty(item)
    if cancel_qty > unpaid_qty:
        raise HTTPException(
            status_code=409,
            detail=f"Só {unpaid_qty} unidade(s) desta linha não foram pagas. Estorne o pagamento antes de cancelar.")

    restore_flag = bool(data.get("restore_stock", False))
    stock_was_deducted = bool(item.get("stock_deducted"))
    now_iso = datetime.now(timezone.utc).isoformat()

    # --- Devolucao de estoque (somente se ja havia sido deduzido E restore_flag True) ---
    stock_restored = False
    if stock_was_deducted and restore_flag:
        try:
            await restore_item_stock(item, cancel_qty, order_code=order.get("id", ""))
            stock_restored = True
        except Exception as e:
            logger.exception(f"[CANCEL-ITEM] falha ao devolver estoque: {e}")
            raise HTTPException(status_code=500, detail=f"Falha ao devolver estoque: {e}")

    # Metadata da parte cancelada (audit)
    cancel_meta = {
        "cancelled_qty": cancel_qty,
        "original_unit_price": float(item.get("unit_price", 0) or 0),
        "cancellation_reason": reason,
        "cancelled_at": now_iso,
        "cancelled_by_id": admin.get("id"),
        "cancelled_by_name": admin.get("name"),
        "cancelled_by_cashier_id": current_user.get("id"),
        "cancelled_by_cashier_name": current_user.get("name"),
        "stock_was_deducted": stock_was_deducted,
        "stock_restored": stock_restored,
    }

    previous_status = item.get("status")
    kds_notice = False
    if cancel_qty == current_qty:
        # Cancelamento total do item — marca em lugar
        item["status"] = "cancelled"
        item["quantity_cancelled"] = cancel_qty
        item.update(cancel_meta)
        kds_notice = kds_cancel.mark_item_cancelled(item, previous_status, now_iso)
        # Se estoque foi devolvido, a "conta" deste item deixa de estar deduzida.
        if stock_restored:
            item["stock_deducted"] = False
        order["items"][idx] = item
    else:
        # Cancelamento PARCIAL — split preservando historico
        remaining_qty = current_qty - cancel_qty
        item["quantity"] = remaining_qty
        # A parte remanescente mantem status/stock_deducted originais (se ja deduzida,
        # continua deduzida para essa quantidade — a devolucao acima cobriu a diferenca).
        order["items"][idx] = item

        cancelled_line = {
            **item,
            "id": str(uuid.uuid4()),
            "quantity": cancel_qty,
            "status": "cancelled",
            "quantity_cancelled": cancel_qty,
            # Se estoque estava deduzido e foi restaurado, marca essa linha como nao-deduzida
            # (a devolucao ja compensou). Se nao foi restaurado, mantem True para nao rededuzir.
            "stock_deducted": (stock_was_deducted and not stock_restored),
            "paid_quantity": 0,  # as unidades pagas ficam na linha que continua
            **cancel_meta,
        }
        kds_notice = kds_cancel.mark_item_cancelled(cancelled_line, previous_status, now_iso)
        order["items"].append(cancelled_line)

    # --- Recalcula totais (ignora itens cancelados; 10% só no salão) ---
    new_totals = billing.totals(order)
    try:
        billing.ensure_total_covers_paid(order, new_totals)
    except billing.BillingError as exc:
        raise _billing_http(exc)

    saved = await db.orders.update_one(
        {"id": order_id, "is_closed": False, "billing_version": order.get("billing_version")},
        {"$set": {
            "items": order["items"],
            **new_totals,
            # Aviso de item cancelado no KDS até a tela do item dar "Ciente".
            **({"kds_item_cancel_pending": True, "kds_item_cancel_at": now_iso} if kds_notice else {}),
        }, "$inc": {"billing_version": 1}}
    )
    if saved.matched_count != 1:
        if stock_restored:
            # Nada foi cancelado: desfaz a devolução de estoque feita acima.
            try:
                await deduct_item_stock(item, cancel_qty, order_code=order.get("id", ""))
            except Exception:
                logger.exception(f"[CANCEL-ITEM] pedido={order_id}: falha ao desfazer a devolução de estoque")
        raise HTTPException(status_code=409, detail=BILLING_CONFLICT)

    # Realtime
    updated = await db.orders.find_one({"id": order_id}, {"_id": 0})
    await emit_orders('order_updated', updated)
    await emit_order_updates([item])
    if kds_notice:
        await emit_staff('kds_cancelled', {"order_id": order_id})
    if stock_restored:
        stock_list = await db.stock.find(NOT_DELETED, {"_id": 0}).to_list(500)
        await emit_admins('stock_updated', stock_list)

    logger.info(
        f"[CANCEL-ITEM] pedido={order_id} item={item_id} qty={cancel_qty} "
        f"stock_was_deducted={stock_was_deducted} restored={stock_restored} "
        f"por={current_user.get('name')} autorizado_por={admin.get('name')} — {reason}"
    )

    return {
        "message": "Item cancelado",
        "order": orders_for(current_user, updated),
        "cancelled_qty": cancel_qty,
        "stock_restored": stock_restored,
        "authorized_by": admin.get("name"),
    }

@api_router.post("/orders/{order_id}/complete-online")
async def complete_online_order(
    order_id: str,
    current_user: dict = Depends(get_current_user)
):
    """Finaliza pedido online sem registrar pagamento no caixa físico."""
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    if order.get("is_closed"):
        raise HTTPException(status_code=409, detail=fechamento.ja_fechado(order))
    if order.get("source") != "online":
        raise HTTPException(status_code=400, detail="Use o fechamento normal para pedidos presenciais")
    if order.get("status") == "cancelled" or order.get("is_comp"):
        raise HTTPException(status_code=400, detail="Pedido cancelado ou cortesia não pode gerar repasse")
    if nostfood.is_to_collect(order) and not order.get("is_test"):
        raise HTTPException(status_code=409, detail="Pedido cobrado na entrega: use Fechar Comanda e registre o pagamento")
    if order.get("delivery_cash"):
        raise HTTPException(status_code=409, detail="Pedido em dinheiro na entrega: confirme a volta do motoboy")
    if nostfood.is_own_site(order):  # pago à loja, não há repasse
        raise HTTPException(status_code=409, detail="Pedido do site é pago à loja: use Fechar Comanda e registre o "
                                                    "pagamento. Se o botão não aparecer, atualize a tela (F5)")
    existing = await db.payments.count_documents({"order_id": order_id})
    if existing:
        raise HTTPException(status_code=409, detail="Pedido já possui pagamentos; confira antes de finalizar")

    closed_at = datetime.now(timezone.utc).isoformat()
    result = await db.orders.update_one(
        {"id": order_id, "is_closed": False},
        {"$set": {
            "items": fechamento.entregar_itens(order.get("items", [])),
            "is_closed": True,
            "closed_at": closed_at,
            **fechamento.por(current_user),
            "status": OrderStatus.DELIVERED.value,
            "settlement_status": "pending_platform",
            "settlement_gross": order.get("total", 0),
            "settlement_net": None,
            "settlement_platform": order.get("platform") or order.get("origin") or "other",
        }}
    )
    if result.modified_count != 1:
        raise await _recusa_de_fechamento(order_id, "O pedido mudou. Confira e tente de novo")
    await _baixar_estoque_do_fechado(order)
    await emit_staff("order_closed", {"order_id": order_id})
    return {
        "message": "Pedido online finalizado; aguardando repasse da plataforma",
        "order_id": order_id,
        "platform": order.get("platform") or order.get("origin") or "other",
        "gross_amount": order.get("total", 0),
        "settlement_status": "pending_platform"
    }


# Formas aceitas no fechamento da comanda: as mesmas do fechamento do caixa.
CLOSE_PAYMENT_METHODS = ("cash", "pix", "credit", "debit", "card", "voucher")


def _close_cents(value) -> int:
    """Centavos com o MESMO arredondamento do fechamento do caixa."""
    return round(float(value or 0) * 100)


def _validate_close_payments(total_cents: int, payments, is_comp: bool) -> list:
    """Valida os pagamentos ANTES de gravar qualquer coisa.

    Devolve a lista normalizada [{"method", "amount_cents"}], sem linhas de
    R$ 0,00 (a tela cria linhas zeradas no botão "+"). Levanta 422 com
    mensagem clara quando o pagamento travaria o fechamento do caixa.
    """
    if payments is None:
        payments = []
    if not isinstance(payments, list):
        raise HTTPException(status_code=422, detail="Pagamentos inválidos")

    normalized = []
    for p in payments:
        if not isinstance(p, dict):
            raise HTTPException(status_code=422, detail="Pagamento inválido")
        method = p.get("method")
        if method not in CLOSE_PAYMENT_METHODS:
            raise HTTPException(status_code=422, detail=f"Forma de pagamento inválida: {method}")
        amount = p.get("amount")
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount):
            raise HTTPException(status_code=422, detail="Valor de pagamento inválido")
        amount_cents = _close_cents(amount)
        if amount_cents < 0:
            raise HTTPException(status_code=422, detail="Valor de pagamento não pode ser negativo")
        if amount_cents == 0:
            continue
        normalized.append({"method": method, "amount_cents": amount_cents})

    # Cortesia/permuta não entra no faturamento nem na conferência do caixa.
    if is_comp:
        return normalized

    paid = sum(p["amount_cents"] for p in normalized)
    cash = sum(p["amount_cents"] for p in normalized if p["method"] == "cash")
    if total_cents > 0 and not normalized:
        raise HTTPException(status_code=422, detail="Informe o pagamento da comanda")
    if paid < total_cents:
        falta = (total_cents - paid) / 100
        raise HTTPException(status_code=422, detail=f"Pagamento insuficiente: faltam R$ {falta:.2f}".replace(".", ","))
    if paid - total_cents > cash:
        raise HTTPException(
            status_code=422,
            detail="Troco maior que o valor em dinheiro. Ajuste os valores: só pagamento em dinheiro pode ter troco",
        )
    return normalized


def _is_write_conflict(exc: Exception) -> bool:
    """Duas transações mexeram no mesmo pedido ao mesmo tempo (WriteConflict, código 112).

    O MongoDB desfaz a transação perdedora; nada foi gravado. Para quem usa, é o
    mesmo caso do 409 de billing_version: a comanda mudou, confira e tente de novo.
    """
    has_label = getattr(exc, "has_error_label", None)
    return getattr(exc, "code", None) == 112 or bool(has_label and has_label("TransientTransactionError"))


FECHAMENTO_MUDOU = ("Pedido já está fechado ou mudou (item, desconto ou pagamento parcial) "
                    "depois que a tela carregou. Confira e tente de novo.")


class _OrderAlreadyClosed(Exception):
    pass


def _transaction_unsupported(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    text = str(exc).lower()
    return code in (20, 263) or "replica set" in text or "transaction numbers" in text


@api_router.post("/orders/{order_id}/close")
async def close_order(order_id: str, payment_data: dict, current_user: dict = Depends(get_current_user)):
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.get("is_closed"):
        raise HTTPException(status_code=409, detail=fechamento.ja_fechado(order))
    collect_on_delivery = nostfood.is_to_collect(order)
    own_site = nostfood.is_own_site(order)
    if order.get("source") == "online" and not collect_on_delivery and not own_site:
        raise HTTPException(status_code=409, detail="Pedido online deve usar Finalizar pedido online (aguardando repasse)")
    if (collect_on_delivery or own_site) and order.get("status") == OrderStatus.CANCELLED.value:
        raise HTTPException(status_code=409, detail="Pedido cancelado")
    if own_site and order.get("delivery_cash"):
        raise HTTPException(status_code=409, detail="Pedido em dinheiro na entrega: confirme a volta do motoboy")
    if order.get("is_test"):
        raise HTTPException(status_code=409, detail="Pedido de teste não entra no caixa: use Finalizar pedido online")
    claim_filter = (
        {"external_source": "nostfood", "payment_status": "to_collect", "status": {"$ne": "cancelled"}}
        if collect_on_delivery else {"source": {"$ne": "online"}}
    )
    if own_site:
        # delivery_cash None: se o motoboy saiu depois da leitura, o dinheiro entra só na volta dele.
        claim_filter = {"source": "online", "origin": "web", "delivery_cash": None, "status": {"$ne": "cancelled"}}

    # Total SEMPRE o do banco, em centavos (nunca o enviado pelo navegador).
    # Com pagamento parcial, cobra só o que falta (total - já pago).
    total_cents = billing.remaining_cents(order)
    if total_cents < 0:
        raise HTTPException(status_code=409, detail="O pago passou do total da comanda. Estorne um pagamento parcial.")
    is_comp = bool(order.get("is_comp"))
    payments = _validate_close_payments(total_cents, payment_data.get("payments"), is_comp)

    closed_at = datetime.now(timezone.utc).isoformat()
    payment_docs = []

    # O pagamento que fecha entra no pedido igual aos parciais: soma em paid_amount
    # (pedido fechado fica com Falta pagar = 0) e vai para a lista de pagamentos.
    # Cortesia/permuta não é pagamento: não mexe em paid_amount.
    close_set = {
        "is_closed": True,
        "closed_at": closed_at,
        "status": OrderStatus.DELIVERED.value,
        **fechamento.por(current_user),
        "items": fechamento.entregar_itens(order.get("items", [])),
    }
    if own_site and not is_comp:
        close_set.update({"payment_status": "paid", "settlement_status": nostfood.PAID_AT_REGISTER})
    final_entry = None
    if not is_comp:
        close_set["paid_amount"] = billing.money(billing.paid_cents(order) + total_cents)
        if total_cents > 0:
            lines, change = billing.settle_change(payments, total_cents)
            final_entry = {
                "id": str(uuid.uuid4()),
                "kind": "final",
                "amount": billing.money(total_cents),
                "payments": [{"method": p["method"], "amount": billing.money(p["amount_cents"])} for p in lines],
                "change": billing.money(change),
                "items": [],
                "created_at": closed_at,
                "created_by_id": current_user.get("id"),
                "created_by_name": current_user.get("name"),
                "status": "active",
            }

    # Fechamento, pagamentos e total_sales: juntos ou nada (transação).
    # Sem suporte a transação no banco, a rota falha e NÃO grava nada.
    try:
        async with await client.start_session() as session:
            async with session.start_transaction():
                register = await db.cash_registers.find_one({"is_open": True}, {"_id": 0}, session=session)
                if own_site and not is_comp and not register:
                    raise HTTPException(status_code=409, detail="Abra o caixa antes de receber pagamentos")
                close_update = {"$set": close_set}
                if final_entry:
                    close_update["$push"] = {"partial_payments": {
                        **final_entry, "register_id": register["id"] if register else None}}
                claimed = await db.orders.update_one(
                    # billing_version: se a cobrança mudou depois da leitura (item novo,
                    # desconto, pagamento parcial), não fecha com o valor velho.
                    {"id": order_id, "is_closed": False, **claim_filter,
                     "billing_version": order.get("billing_version")},
                    close_update,
                    session=session,
                )
                if claimed.modified_count != 1:
                    # Duplo clique / outra aba: outro pedido já fechou esta comanda.
                    raise _OrderAlreadyClosed()

                for p in payments:
                    payment_obj = Payment(order_id=order_id, amount=p["amount_cents"] / 100, method=p["method"])
                    pay_dict = payment_obj.model_dump()
                    pay_dict["created_at"] = pay_dict["created_at"].isoformat()
                    pay_dict["created_by_id"] = current_user["id"]
                    pay_dict["created_by_name"] = current_user.get("name")
                    pay_dict["register_id"] = register["id"] if register else None
                    pay_dict["kind"] = "final"
                    payment_docs.append(pay_dict)
                if payment_docs:
                    await db.payments.insert_many(payment_docs, session=session)

                # Atualiza o caixa uma única vez (não conta cortesia/permuta).
                if register and not is_comp:
                    await db.cash_registers.update_one(
                        {"id": register["id"], "is_open": True},
                        {"$inc": {"total_sales": total_cents / 100}},
                        session=session,
                    )
    except _OrderAlreadyClosed:
        raise await _recusa_de_fechamento(order_id, FECHAMENTO_MUDOU)
    except PyMongoError as exc:
        if _is_write_conflict(exc):  # outro caixa está fechando este pedido agora; nada foi gravado aqui
            raise await _recusa_de_fechamento(order_id, FECHAMENTO_MUDOU, esperar=True)
        if _transaction_unsupported(exc):
            logger.error("[close_order] banco sem suporte a transação (%s); nada foi gravado", type(exc).__name__)
            raise HTTPException(
                status_code=503,
                detail="Fechamento indisponível: o banco de dados não aceita transações. Nada foi gravado.",
            )
        logger.error("[close_order] falha na transação (%s); nada foi gravado", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Falha ao fechar a comanda. Nada foi gravado; tente novamente.")

    # Daqui em diante a comanda já está fechada e paga (transação confirmada).
    # Baixa automática de estoque dos itens ainda não deduzidos. Só quem fechou
    # a comanda chega aqui, então não há baixa em dobro por duplo clique.
    # Cortesia TAMBEM consome estoque (mesmo com preco zero).
    await _baixar_estoque_do_fechado(order)

    # Update table
    await release_physical_tab(order)
    await refresh_table_after_order(order.get("table_id"))

    # Emit updates
    await emit_staff('tables_updated', await get_tables())
    await emit_staff('order_closed', {"order_id": order_id})

    return {"message": "Order closed successfully"}

@api_router.patch("/orders/{order_id}/comp")
async def mark_order_comp(order_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    """Marca pedido como cortesia/permuta (com PIN). Nao entra no faturamento."""
    reason = data.get("comp_reason")
    reason = reason.strip() if isinstance(reason, str) else ""
    is_comp = bool(data.get("is_comp", True))
    if is_comp and not reason:
        raise HTTPException(status_code=400, detail="Informe o motivo da cortesia/permuta")
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    if order.get("is_closed"):
        raise HTTPException(status_code=409, detail="Comanda fechada: não dá para mudar a cortesia")
    _refuse_if_change_is_out(order)
    audit = {"comp_by_id": None, "comp_by_name": None, "comp_approved_by_id": None,
             "comp_approved_by_name": None, "comp_at": None}
    if is_comp:
        _refuse_if_partially_paid(order, "marcar a comanda inteira como cortesia/permuta")
        admin = await _authorize_admin(current_user, data, "Cortesia da comanda")
        audit = {"comp_by_id": current_user.get("id"), "comp_by_name": current_user.get("name"),
                 "comp_approved_by_id": admin.get("id"), "comp_approved_by_name": admin.get("name"),
                 "comp_at": datetime.now(timezone.utc).isoformat()}
    result = await db.orders.update_one(
        {"id": order_id, "is_closed": False, "billing_version": order.get("billing_version")},
        {"$set": {"is_comp": is_comp, "comp_reason": reason if is_comp else None, **audit},
         "$inc": {"billing_version": 1}}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=409, detail=BILLING_CONFLICT)
    if is_comp:
        logger.info(f"[CORTESIA] comanda={order_id} por={current_user.get('name')} "
                    f"autorizado_por={admin.get('name')} — {reason}")
    return await db.orders.find_one({"id": order_id}, {"_id": 0})

@api_router.get("/reports/sales-by-table")
async def sales_by_table(period: str = "daily", current_user: dict = Depends(get_current_user)):
    """Consumo por mesa no periodo (baseado em orders fechados nao-cortesia)."""
    now = datetime.now(timezone.utc)
    if period == "daily":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "weekly":
        start = now - timedelta(days=7)
    elif period == "monthly":
        start = now - timedelta(days=30)
    else:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_iso = start.isoformat()

    # Pedidos fechados no período, sem cancelado, teste ou "Não recebido".
    # A cortesia continua no filtro: ela aparece separada em comp_total.
    sold = _sold_orders_match(start)
    sold.pop("is_comp")
    pipeline = [
        {"$match": sold},
        {"$group": {
            "_id": "$table_number",
            "total": {"$sum": {"$cond": [{"$eq": ["$is_comp", True]}, 0, "$total"]}},
            "comp_total": {"$sum": {"$cond": [{"$eq": ["$is_comp", True]}, "$total", 0]}},
            "orders_count": {"$sum": 1},
            "items_count": {"$sum": {"$size": {"$ifNull": ["$items", []]}}},
        }},
        {"$sort": {"total": -1}},
    ]
    rows = []
    async for row in db.orders.aggregate(pipeline):
        rows.append({
            "table_number": row["_id"],
            "total": round(float(row.get("total", 0) or 0), 2),
            "comp_total": round(float(row.get("comp_total", 0) or 0), 2),
            "orders_count": row.get("orders_count", 0),
            "items_count": row.get("items_count", 0),
        })
    return {"period": period, "start": start_iso, "rows": rows}

@api_router.post("/orders/{order_id}/cancel-quick")
async def quick_cancel_order(order_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    """Admin cancela o pedido que ainda não entrou em preparo. Body: {reason}."""
    reason = _cancel_reason(data)
    await _authorize_admin(current_user, data, "Cancelar pedido")
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    if order.get("is_closed"):
        raise HTTPException(status_code=400, detail=fechamento.ja_fechado(order))
    _refuse_if_partially_paid(order, "cancelar o pedido")
    _refuse_if_change_is_out(order)

    # Verificar se algum item já passou de "pending"
    for item in order.get("items", []):
        if item["status"] in ("preparing", "ready", "delivered"):
            raise HTTPException(
                status_code=400,
                detail="Não é possível cancelar, pedido já está em preparo"
            )

    # Cancelar todos os itens e o pedido
    cancelled_items = []
    for item in order["items"]:
        if item.get("status") != "cancelled":
            item["status_before_cancel"] = item.get("status")
        item["status"] = "cancelled"
        cancelled_items.append(item)

    now_iso = datetime.now(timezone.utc).isoformat()
    saved = await db.orders.update_one(
        {"id": order_id, "is_closed": False},
        {"$set": {
            "items": cancelled_items,
            "status": "cancelled",
            "is_closed": True,
            "closed_at": now_iso,
            "cancelled_at": now_iso,
            "cancelled_by_id": current_user.get("id"),
            "cancelled_by_name": current_user.get("name"),
            "cancellation_reason": reason,
            # Aviso de cancelado no KDS até cada tela dar "Ciente".
            **kds_cancel.order_cancel_fields({"items": cancelled_items}),
        }}
    )
    if saved.matched_count != 1:
        raise await _recusa_de_fechamento(order_id, BILLING_CONFLICT)

    # Liberar mesa
    await release_physical_tab(order)
    await refresh_table_after_order(order.get("table_id"))

    # Emitir atualizações
    await emit_staff('tables_updated', await get_tables())
    await emit_staff('order_cancelled', {"order_id": order_id})
    await emit_orders('kitchen_update', await list_open_orders())
    await emit_orders('bar_update', await list_open_orders())
    await emit_staff('kds_cancelled', {"order_id": order_id})

    return {"message": "Pedido cancelado com sucesso"}

# ==================== STOCK ROUTES ====================

ADMIN_PHONE = "5516981214154"

async def send_whatsapp_message(phone: str, message: str):
    """Preparação para envio via WhatsApp. Loga mensagem até API ser configurada."""
    logger.info(f"[WHATSAPP → {telefone.mascarar(phone)}] {message}")
async def check_stock_alert(stock_item_id: str):
    """Verifica se um item de estoque ficou abaixo do mínimo após baixa e emite alerta."""
    stock_item = await db.stock.find_one({"id": stock_item_id}, {"_id": 0})

    # Compatibilidade com estoque legado vinculado diretamente ao produto
    if not stock_item:
        stock_item = await db.stock.find_one(
            {"product_id": stock_item_id},
            {"_id": 0}
        )

    if not stock_item or stock_item.get("deleted"):
        return

    quantity = float(stock_item.get("quantity", 0) or 0)
    min_quantity = float(stock_item.get("min_quantity", 5) or 0)

    if quantity <= min_quantity:
        item_name = stock_item.get("name")

        # Compatibilidade com registros antigos que não possuem name
        if not item_name and stock_item.get("product_id"):
            product = await db.products.find_one(
                {"id": stock_item["product_id"]},
                {"_id": 0}
            )
            item_name = product["name"] if product else stock_item["product_id"]

        if not item_name:
            item_name = stock_item.get("product_id") or stock_item.get("id", "Item de estoque")

        msg = (
            f"⚠️ Estoque baixo\n"
            f"Item: {item_name}\n"
            f"Quantidade atual: {quantity}\n"
            f"Mínimo configurado: {min_quantity}"
        )

        await send_whatsapp_message(ADMIN_PHONE, msg)

        await emit_admins("stock_alert", {
            "stock_item_id": stock_item.get("id"),
            "product_id": stock_item.get("product_id"),
            "product_name": item_name,
            "quantity": quantity,
            "min_quantity": min_quantity,
            "message": msg
        })

async def validate_stock(items) -> List[str]:
    """Confere o saldo ao LANÇAR o pedido. Nunca bloqueia: só devolve avisos.

    Falta de saldo não impede venda, pedido nem fechamento: a baixa acontece
    mesmo assim e o estoque pode ficar negativo (aparece no Estoque com alerta).
    Soma o consumo de todos os itens (receita e estoque próprio do produto).
    """
    try:
        need, names, problem_warnings = {}, {}, []
        for item in items:
            pid = item.product_id if hasattr(item, 'product_id') else item["product_id"]
            qty = float(item.quantity if hasattr(item, 'quantity') else item["quantity"])
            pname = item.product_name if hasattr(item, 'product_name') else item.get("product_name", pid)
            recipe = await db.recipes.find_one({"product_id": pid}, {"_id": 0})
            if recipe and recipe.get("ingredients"):
                needed, rnames, problems = await _recipe_needs(recipe, qty)
                for p in problems:
                    text = f"{pname}: {p['detail']}"
                    if text not in problem_warnings:
                        problem_warnings.append(text)
                for sid, q in needed.items():
                    need[sid] = need.get(sid, 0) + q
                    names[sid] = rnames[sid]
                continue
            stock_item = await db.stock.find_one({"product_id": pid, **NOT_DELETED}, {"_id": 0})
            if stock_item:
                need[stock_item["id"]] = need.get(stock_item["id"], 0) + qty
                names[stock_item["id"]] = pname
        warnings = []
        for sid, q in need.items():
            stock_item = await db.stock.find_one({"id": sid}, {"_id": 0})
            available = float((stock_item or {}).get("quantity", 0) or 0)
            if available < q:
                warnings.append(f"{names[sid]}: precisa de {q:g}, saldo {available:g} (o estoque vai ficar negativo)")
        return warnings + problem_warnings
    except Exception:
        logger.exception("[STOCK] falha ao conferir saldo no lançamento; pedido segue sem aviso")
        return []

async def _stock_item_name(stock_item: dict) -> str:
    """Nome do item de estoque: stock.name (matéria-prima) ou o nome do produto vinculado."""
    name = stock_item.get("name") or ""
    if not name and stock_item.get("product_id"):
        prod = await db.products.find_one({"id": stock_item.get("product_id")}, {"_id": 0})
        name = prod["name"] if prod else ""
    return name or stock_item.get("id", "")


async def _recipe_needs(recipe: dict, multiplier: float):
    """Quanto a receita consome de cada insumo, na unidade do insumo.

    Devolve (needed {stock_item_id: qtd}, names {id: nome}, problems).
    Ingrediente com unidade (g, kg, ml, L, un) é convertido para a unidade do
    insumo; sem unidade, a quantidade vale como está (receitas antigas).
    Insumo inexistente, excluído ou com unidade incompatível fica FORA de
    `needed` (não baixa nem devolve) e entra em `problems` como
    {"kind", "stock_item_id", "stock_item_name", "detail"}; os demais seguem.
    """
    needed, names, problems, seen = {}, {}, [], set()

    def problem(kind, sid, name, detail):
        if (kind, sid) not in seen:
            seen.add((kind, sid))
            problems.append({"kind": kind, "stock_item_id": sid, "stock_item_name": name, "detail": detail})

    for ing in recipe.get("ingredients", []):
        sid = ing.get("stock_item_id")
        base_qty = float(ing.get("quantity", 0) or 0)
        if not sid or base_qty <= 0:
            continue
        stock_item = await db.stock.find_one({"id": sid}, {"_id": 0})
        if not stock_item:
            problem("insumo_inexistente", sid, "", f"insumo não encontrado no estoque (id {sid}); não baixado")
            continue
        name = await _stock_item_name(stock_item)
        if stock_item.get("deleted"):
            problem("insumo_excluido", sid, name, f"{name}: insumo excluído do estoque; não baixado")
            continue
        try:
            per_unit = cmv.to_stock_qty(base_qty, ing.get("unit"), stock_item.get("unit"))
        except cmv.UnitError as exc:
            # A receita é validada ao salvar; só cai aqui se a unidade do insumo mudou depois.
            problem("unidade_incompativel", sid, name, f"{name}: {exc}; não baixado")
            continue
        needed[sid] = needed.get(sid, 0) + per_unit * multiplier
        names[sid] = name
    return needed, names, problems


FAILURE_KINDS = {
    "insumo_inexistente": "Insumo inexistente",
    "insumo_excluido": "Insumo excluído",
    "unidade_incompativel": "Unidade incompatível",
    "erro_inesperado": "Erro inesperado",
}


async def record_stock_failure(kind: str, product_id: Optional[str], detail: str, order_code: str = "",
                               stock_item_id: Optional[str] = None, stock_item_name: str = "",
                               operation: str = "baixa") -> None:
    """Registra uma falha de baixa/devolução em `stock_deduction_failures`.

    Um grupo por (produto, insumo, tipo) enquanto não for resolvido: nova
    ocorrência soma `occurrences` e guarda os últimos 10 pedidos. Falta de saldo
    NÃO é falha (baixa mesmo, saldo negativo). Produto sem receita e sem estoque
    também não gera falha. Nunca levanta exceção: não pode travar venda nem caixa.
    Não grava dados de clientes.
    """
    now = datetime.now(timezone.utc).isoformat()
    logger.warning(f"[STOCK-FALHA] {kind} {operation} produto={product_id} pedido={order_code or '-'}: {detail}")
    try:
        key = {"product_id": product_id, "stock_item_id": stock_item_id, "kind": kind, "resolved": False}
        existing = await db.stock_deduction_failures.find_one(key, {"_id": 0})
        if existing:
            orders = list(existing.get("last_orders") or [])
            if order_code:
                orders = ([order_code] + [o for o in orders if o != order_code])[:10]
            await db.stock_deduction_failures.update_one(
                {"id": existing["id"]},
                {"$inc": {"occurrences": 1},
                 "$set": {"detail": detail, "operation": operation, "last_seen": now, "last_orders": orders}})
            return
        prod = await db.products.find_one({"id": product_id}, {"_id": 0}) if product_id else None
        await db.stock_deduction_failures.insert_one({
            "id": str(uuid.uuid4()), **key,
            "product_name": (prod or {}).get("name", ""),
            "stock_item_name": stock_item_name,
            "detail": detail, "operation": operation,
            "occurrences": 1, "first_seen": now, "last_seen": now,
            "last_orders": [order_code] if order_code else [],
        })
    except Exception as exc:  # noqa: BLE001 - registrar nunca pode derrubar a venda
        logger.error("[STOCK-FALHA] não foi possível gravar o registro (%s)", type(exc).__name__)


async def _record_recipe_problems(problems: list, product_id: str, order_code: str, operation: str) -> None:
    for p in problems:
        await record_stock_failure(p["kind"], product_id, p["detail"], order_code,
                                   p["stock_item_id"], p["stock_item_name"], operation)


async def deduct_stock(product_id: str, quantity: int, order_code: str = ""):
    """Baixa automatica de estoque baseada em Receita Tecnica (CMV).
    Comportamento:
      1) Se o produto possui receita tecnica -> abate cada ingrediente do estoque
         (convertendo a unidade quando o ingrediente informa "unit").
      2) Caso contrario -> fallback legado (abate o proprio produto).
    NUNCA bloqueia por falta de saldo: a baixa acontece e o estoque pode ficar
    negativo (alerta de saldo negativo na tela de Estoque). Insumo inexistente,
    excluído ou com unidade incompatível não baixa; a falha vai para
    stock_deduction_failures e os outros insumos baixam normalmente.
    Produto sem receita e sem estoque: nada a baixar, sem falha.
    """
    # 1) Tenta usar a receita tecnica
    recipe = await db.recipes.find_one({"product_id": product_id}, {"_id": 0})
    if recipe and recipe.get("ingredients"):
        # Total necessario por stock_item_id, ja na unidade do insumo (consolida duplicatas)
        needed, names, problems = await _recipe_needs(recipe, float(quantity))
        # Baixa parcial: insumo com problema não baixa (falha registrada); os demais baixam.
        await _record_recipe_problems(problems, product_id, order_code, "baixa")
        for sid, need_qty in needed.items():
            stock_item = await db.stock.find_one({"id": sid}, {"_id": 0})
            available = float(stock_item.get("quantity", 0) or 0)
            if available < need_qty:
                logger.warning(f"[CMV] Pedido {order_code or '-'}: {names[sid]} sem saldo "
                               f"(precisa {need_qty:g}, tem {available:g}); baixa feita, saldo fica negativo")

        # Realiza a baixa
        log_lines = []
        for sid, need_qty in needed.items():
            await db.stock.update_one(
                {"id": sid},
                {
                    "$inc": {"quantity": -need_qty},
                    "$set": {"last_updated": datetime.now(timezone.utc).isoformat()}
                }
            )
            stock_item = await db.stock.find_one({"id": sid}, {"_id": 0})
            if stock_item:
                await check_stock_alert(sid)
            log_lines.append(f"-{need_qty} {names.get(sid, sid)}")
        logger.info(f"[CMV] Baixa por receita - Pedido {order_code or '-'} produto={product_id} x{quantity}: " + ", ".join(log_lines))
        return

    # 2) Fallback legado: abate o proprio produto se houver entrada de estoque para ele
    stock_item = await db.stock.find_one({"product_id": product_id, **NOT_DELETED}, {"_id": 0})
    if not stock_item:
        return  # Produto sem controle de estoque (ou item excluído) - ignora
    if float(stock_item.get("quantity", 0) or 0) < quantity:
        logger.warning(f"[STOCK] Pedido {order_code or '-'} produto={product_id}: sem saldo "
                       f"(tem {stock_item.get('quantity')}, precisa {quantity}); baixa feita, saldo fica negativo")
    await db.stock.update_one(
        {"id": stock_item["id"]},
        {
            "$inc": {"quantity": -quantity},
            "$set": {"last_updated": datetime.now(timezone.utc).isoformat()}
        }
    )
    await check_stock_alert(product_id)
    logger.info(f"[STOCK] Baixa direta - Pedido {order_code or '-'} produto={product_id} x{quantity}")

async def restore_stock(product_id: str, quantity: int, order_code: str = ""):
    """Devolucao de estoque (inversa de deduct_stock).

    Espelha exatamente a logica de deduct_stock:
      1) Se o produto possui receita tecnica -> devolve cada ingrediente ao estoque.
      2) Caso contrario -> fallback legado (devolve o proprio produto).
    Se o produto nao tem controle de estoque, nao inventa estoque (no-op).
    Nunca levanta HTTPException por saldo (devolucao sempre soma).
    """
    if quantity is None or float(quantity) <= 0:
        return
    qty_num = float(quantity)

    # 1) Devolucao via receita tecnica (mesma conversao de unidades da baixa)
    recipe = await db.recipes.find_one({"product_id": product_id}, {"_id": 0})
    if recipe and recipe.get("ingredients"):
        needed, names, problems = await _recipe_needs(recipe, qty_num)
        await _record_recipe_problems(problems, product_id, order_code, "devolucao")
        log_lines = []
        for sid, add_qty in needed.items():
            await db.stock.update_one(
                {"id": sid},
                {
                    "$inc": {"quantity": add_qty},
                    "$set": {"last_updated": datetime.now(timezone.utc).isoformat()}
                }
            )
            await check_stock_alert(sid)
            log_lines.append(f"+{add_qty} {names.get(sid, sid)}")
        logger.info(f"[CMV] Devolucao por receita - Pedido {order_code or '-'} produto={product_id} x{quantity}: " + ", ".join(log_lines))
        return

    # 2) Fallback legado: soma no proprio produto se houver entrada de estoque
    stock_item = await db.stock.find_one({"product_id": product_id, **NOT_DELETED}, {"_id": 0})
    if not stock_item:
        return  # sem controle de estoque (ou item excluído) - no-op
    await db.stock.update_one(
        {"id": stock_item["id"]},
        {
            "$inc": {"quantity": qty_num},
            "$set": {"last_updated": datetime.now(timezone.utc).isoformat()}
        }
    )
    await check_stock_alert(stock_item["id"])
    logger.info(f"[STOCK] Devolucao direta - Pedido {order_code or '-'} produto={product_id} x{quantity}")

async def deduct_item_stock(item: dict, quantity, order_code: str = ""):
    """Baixa do item do pedido: o produto e os produtos ligados às escolhas
    (batata do combo, refrigerante escolhido). Item sem escolhas: igual a deduct_stock."""
    for pid in product_options.stock_parts(item):
        await deduct_stock(pid, quantity, order_code=order_code)
    await estoque_auto.baixar(item, quantity, order_code)  # bebida pelo nome, refri do combo e regras da casa


async def restore_item_stock(item: dict, quantity, order_code: str = ""):
    """Devolução inversa de deduct_item_stock."""
    if not item.get("stock_auto_total"):
        for pid in product_options.stock_parts(item):
            await restore_stock(pid, quantity, order_code=order_code)
    await estoque_auto.devolver(item, quantity)


@api_router.get("/stock", response_model=List[dict], dependencies=[Depends(get_current_user)])
async def get_stock(stock_type: Optional[str] = None):
    query = dict(NOT_DELETED)
    if stock_type:
        query["stock_type"] = stock_type
    stock = await db.stock.find(query, {"_id": 0}).to_list(500)
    return stock

@api_router.post("/stock", response_model=dict)
async def create_stock_item(stock_data: StockItemBase, current_user: dict = Depends(get_current_user)):
    # Validacao: deve ter product_id (legado) OU name (matéria-prima independente)
    if not stock_data.product_id and not (stock_data.name and stock_data.name.strip()):
        raise HTTPException(status_code=400, detail="Informe um produto (cardápio) ou um nome para o item de estoque")
    stock_item = StockItem(**stock_data.model_dump())
    stock_dict = stock_item.model_dump()
    stock_dict["last_updated"] = stock_dict["last_updated"].isoformat()
    await db.stock.insert_one(stock_dict)
    return {k: v for k, v in stock_dict.items() if k != "_id"}

@api_router.put("/stock/{stock_id}")
async def update_stock(stock_id: str, stock_data: dict, current_user: dict = Depends(get_current_user)):
    # Exclusão e restauração só pelas rotas próprias (motivo, autor e histórico).
    stock_data = {k: v for k, v in stock_data.items() if k not in DELETION_FIELDS and k not in ("id", "_id")}
    if "unit_cost" in stock_data:
        try:
            stock_data["unit_cost"] = cmv.round_unit_cost(stock_data["unit_cost"])
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="Custo unitário inválido")
    stock_data["last_updated"] = datetime.now(timezone.utc).isoformat()
    await db.stock.update_one({"id": stock_id}, {"$set": stock_data})
    return {"message": "Stock updated"}


async def _stock_usage(stock_id: str) -> dict:
    """Produtos (não excluídos) que usam o insumo na receita ou têm o item como estoque próprio."""
    recipe_products, own_products = [], []
    async for recipe in db.recipes.find({"ingredients.stock_item_id": stock_id}, {"_id": 0}):
        product = await db.products.find_one({"id": recipe.get("product_id")}, {"_id": 0})
        if product and not product.get("deleted"):
            recipe_products.append({"id": product["id"], "name": product.get("name", "")})
    stock_item = await db.stock.find_one({"id": stock_id}, {"_id": 0})
    if stock_item and stock_item.get("product_id"):
        product = await db.products.find_one({"id": stock_item["product_id"]}, {"_id": 0})
        if product and not product.get("deleted"):
            own_products.append({"id": product["id"], "name": product.get("name", "")})
    recipe_products.sort(key=lambda p: p["name"])
    return {"recipe_products": recipe_products, "own_products": own_products}


@api_router.get("/stock/deduction-failures", dependencies=[Depends(get_current_user)])
async def list_stock_deduction_failures(include_resolved: bool = False):
    """Falhas de baixa/devolução agrupadas por produto + insumo + tipo (pendentes por padrão)."""
    query = {} if include_resolved else {"resolved": False}
    docs = await db.stock_deduction_failures.find(query, {"_id": 0}).to_list(500)
    for d in docs:
        d["kind_label"] = FAILURE_KINDS.get(d.get("kind"), d.get("kind"))
        last = (d.get("last_orders") or [None])[0]
        order = await db.orders.find_one({"id": last}, {"_id": 0}) if last else None
        d["last_order"] = None if not last else {
            "id": last, "order_number": (order or {}).get("order_number"),
            "business_date": (order or {}).get("business_date"),
            "table_number": (order or {}).get("table_number"),
            "external_order_number": (order or {}).get("external_order_number"),
        }
    return sorted(docs, key=lambda d: d.get("last_seen") or "", reverse=True)


@api_router.post("/stock/deduction-failures/{failure_id}/resolve")
async def resolve_stock_deduction_failure(failure_id: str, current_user: dict = Depends(get_current_user)):
    result = await db.stock_deduction_failures.update_one(
        {"id": failure_id, "resolved": False},
        {"$set": {"resolved": True, "resolved_at": datetime.now(timezone.utc).isoformat(),
                  "resolved_by": _actor(current_user)}})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Falha não encontrada ou já resolvida")
    return {"message": "Falha marcada como resolvida"}


@api_router.get("/stock/deleted", dependencies=[Depends(get_current_user)])
async def get_deleted_stock():
    items = await db.stock.find({"deleted": True}, {"_id": 0}).to_list(1000)
    return sorted(items, key=lambda s: s.get("deleted_at") or "", reverse=True)


@api_router.get("/stock/{stock_id}/usage", dependencies=[Depends(get_current_user)])
async def get_stock_usage(stock_id: str):
    if not await db.stock.find_one({"id": stock_id}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=404, detail="Item de estoque não encontrado")
    return await _stock_usage(stock_id)


@api_router.delete("/stock/{stock_id}")
async def delete_stock_item(stock_id: str, data: DeletionRequest, current_user: dict = Depends(get_current_user)):
    """Exclusão lógica do item de estoque. Se o insumo está em receita, exige confirm=true.

    Item excluído sai das listas e alertas e não recebe mais baixa; o custo das
    receitas que ainda o usam continua com o último custo cadastrado.
    """
    if not await db.stock.find_one({"id": stock_id}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=404, detail="Item de estoque não encontrado")
    usage = await _stock_usage(stock_id)
    if usage["recipe_products"] and not data.confirm:
        raise HTTPException(status_code=409, detail={
            "message": "Este insumo é usado em receitas. Confirme para excluir.",
            "recipe_products": usage["recipe_products"]})
    item = await _soft_delete(db.stock, stock_id, data.reason, current_user)
    logger.info("[ESTOQUE] Item %s excluído por %s: %s", stock_id, current_user.get("name"), data.reason)
    return {"message": "Item de estoque excluído", "item": item, "usage": usage}


@api_router.post("/stock/{stock_id}/restore")
async def restore_stock_item(stock_id: str, data: RestoreRequest, current_user: dict = Depends(get_current_user)):
    item = await _restore(db.stock, stock_id, data.reason, current_user)
    logger.info("[ESTOQUE] Item %s restaurado por %s", stock_id, current_user.get("name"))
    return {"message": "Item de estoque restaurado", "item": item}

@api_router.get("/stock/alerts", dependencies=[Depends(get_current_user)])
async def get_stock_alerts():
    pipeline = [
        {"$match": {"$expr": {"$lte": ["$quantity", "$min_quantity"]}, "deleted": {"$ne": True}}},
        {"$project": {"_id": 0}}
    ]
    alerts = await db.stock.aggregate(pipeline).to_list(100)
    return alerts

@api_router.get("/stock/risk-alerts")
async def get_stock_risk_alerts(current_user: dict = Depends(get_current_user)):
    """Detecta produtos com risco de falta baseado no consumo médio diário."""
    # Calcular consumo dos últimos 7 dias
    seven_days_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    pipeline = [
        {"$match": {"is_closed": True, "closed_at": {"$gte": seven_days_ago}}},
        {"$unwind": "$items"},
        {"$match": {"items.status": "delivered"}},
        {"$group": {
            "_id": "$items.product_id",
            "product_name": {"$first": "$items.product_name"},
            "total_consumed": {"$sum": "$items.quantity"}
        }}
    ]
    consumption = await db.orders.aggregate(pipeline).to_list(500)
    consumption_map = {c["_id"]: c for c in consumption}

    # Comparar com estoque atual
    stock_items = await db.stock.find(NOT_DELETED, {"_id": 0}).to_list(500)
    risk_alerts = []
    for s in stock_items:
        pid = s["product_id"]
        cons = consumption_map.get(pid)
        daily_avg = (cons["total_consumed"] / 7) if cons else 0
        product = await db.products.find_one({"id": pid}, {"_id": 0})
        product_name = product["name"] if product else (cons["product_name"] if cons else pid)

        if daily_avg > 0 and s["quantity"] < daily_avg:
            msg = (
                f"⚠️ Estoque baixo\n"
                f"Produto: {product_name}\n"
                f"Quantidade atual: {s['quantity']}\n"
                f"Consumo médio: {daily_avg:.1f}/dia\n"
                f"Risco de falta hoje"
            )
            risk_alerts.append({
                "product_id": pid,
                "product_name": product_name,
                "current_quantity": s["quantity"],
                "daily_avg_consumption": round(daily_avg, 1),
                "days_remaining": round(s["quantity"] / daily_avg, 1) if daily_avg > 0 else None,
                "message": msg
            })
            await send_whatsapp_message(ADMIN_PHONE, msg)

    return risk_alerts

# ==================== CASH REGISTER ROUTES ====================
@api_router.get("/cash-register/current", dependencies=[Depends(get_current_user)])
async def get_current_register():
    register = await db.cash_registers.find_one({"is_open": True}, {"_id": 0})
    return register

@api_router.post("/cash-register/open")
async def open_register(register_data: CashRegisterBase, current_user: dict = Depends(get_current_user)):
    existing = await db.cash_registers.find_one({"is_open": True})
    if existing:
        raise HTTPException(status_code=400, detail="A register is already open")
    
    # A autoria do caixa vem do usuário autenticado, não do texto do navegador.
    register = CashRegister(**{**register_data.model_dump(),
                               "opened_by": current_user.get("name", "Operador")})
    reg_dict = register.model_dump()
    reg_dict["opened_by_id"] = current_user.get("id")
    reg_dict["opened_at"] = reg_dict["opened_at"].isoformat()
    await db.cash_registers.insert_one(reg_dict)
    return {k: v for k, v in reg_dict.items() if k != "_id"}
# Campos financeiros conferidos/impressos antes de encerrar o caixa.
# Não incluir generated_at nem preview_token, pois variam entre consultas.
_CLOSE_PREVIEW_FIELDS = (
    "register_id", "payment_methods", "total_sales", "total_change",
    "closed_orders", "open_orders", "online_completed", "online_open",
    "initial_amount", "deposits", "withdrawals", "expected_cash", "warnings",
    "item_discount_total", "item_courtesy_total", "item_promo_total",
    "employee_receipts",
)


def _add_site_sale(acc: dict, order: dict, total_cents: int) -> None:
    """Parte das vendas do caixa que veio do próprio site (informativo: já está no total)."""
    if nostfood.is_own_site(order):
        acc["orders"] += 1
        acc["gross"] += total_cents


def _new_adjustments() -> dict:
    return {"discount": 0, "courtesy": 0, "promo": 0, "promos": {}}


def _add_adjustments(acc: dict, order: dict) -> None:
    """Soma (em centavos) desconto manual, cortesia e promoção dos itens de um pedido vendido."""
    for item in billing.active_items(order):
        acc["discount"] += billing.line_discount_cents(item)
        acc["courtesy"] += billing.line_courtesy_cents(item)
        promo = billing.line_promo_cents(item)
        if promo:
            acc["promo"] += promo
            name = item.get("promo_name") or "Promoção"
            acc["promos"][name] = acc["promos"].get(name, 0) + promo


def _serialize_adjustments(acc: dict) -> dict:
    return {
        "item_discount_total": billing.money(acc["discount"]),
        "item_courtesy_total": billing.money(acc["courtesy"]),
        "item_promo_total": billing.money(acc["promo"]),
        "item_promo_by_name": {k: billing.money(v) for k, v in sorted(acc["promos"].items())},
    }


async def _open_partial_payments_summary() -> dict:
    orders = 0
    amount = 0
    async for order in db.orders.find({"is_closed": False, "paid_amount": {"$gt": 0}}, {"_id": 0}):
        orders += 1
        amount += billing.paid_cents(order)
    return {"orders": orders, "amount": billing.money(amount)}


def _closing_preview_hash(report: dict) -> str:
    content = {key: report.get(key) for key in _CLOSE_PREVIEW_FIELDS}
    encoded = json.dumps(content, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _make_closing_preview_token(report: dict, user_id: str) -> str:
    return jwt.encode({
        "purpose": "cash_close_preview",
        "register_id": report["register_id"],
        "operator_id": user_id,
        "digest": _closing_preview_hash(report),
        "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
    }, SECRET_KEY, algorithm=ALGORITHM)

# Prévia do fechamento - somente leitura
# Não encerra o caixa nem altera vendas ou pagamentos.

@api_router.get("/cash-register/preview")
async def preview_cash_register(
    current_user: dict = Depends(get_current_user)
):
    register = await db.cash_registers.find_one(
        {"is_open": True}, {"_id": 0}
    )
    if not register:
        raise HTTPException(
            status_code=404,
            detail="Nenhum caixa aberto"
        )

    opened_at = register["opened_at"]
    generated_at = datetime.now(timezone.utc).isoformat()

    def cents(value):
        return round(float(value or 0) * 100)

    def money(value):
        return round(value / 100, 2)

    methods = {
        key: 0
        for key in ("cash", "pix", "credit", "debit", "card", "voucher")
    }

    total_sales = 0
    site_sales = {"orders": 0, "gross": 0}
    total_change = 0
    closed_orders = 0
    warnings = []
    online_completed = {}
    online_open = {}
    adjustments = _new_adjustments()
    def online_bucket(target, order):
        platform = order.get("platform") or order.get("origin") or "other"
        bucket = target.setdefault(platform, {"orders": 0, "gross": 0})
        bucket["orders"] += 1
        bucket["gross"] += cents(order.get("total"))


    cursor = db.orders.find({
        "is_closed": True,
        "closed_at": {
            "$gte": opened_at,
            "$lte": generated_at
        }
    }, {"_id": 0})

    async for order in cursor:
        if order.get("status") == "cancelled" or order.get("is_comp"):
            continue

        if nostfood.excluded_from_cash(order):  # teste ou "Não recebido"
            continue

        if nostfood.settles_on_platform(order):
            online_bucket(online_completed, order)
            continue

        order_total = cents(order.get("total"))

        payments = await db.payments.find(
            {"order_id": order["id"]},
            {"_id": 0}
        ).to_list(length=None)

        paid = sum(cents(p.get("amount")) for p in payments)
        change = paid - order_total

        cash_received = sum(
            cents(p.get("amount"))
            for p in payments
            if p.get("method") == "cash"
        )

        if (
            paid < order_total
            or change < 0
            or change > cash_received
            or any(p.get("method") not in methods for p in payments)
        ):
            warnings.append(
                f"Comanda {order.get('tab_number') or order['id']}: "
                "pagamentos inconsistentes"
            )
            continue

        for p in payments:
            methods[p["method"]] += cents(p.get("amount"))

        methods["cash"] -= change
        total_change += change
        total_sales += order_total
        closed_orders += 1
        _add_site_sale(site_sales, order, order_total)
        _add_adjustments(adjustments, order)

    initial = cents(register.get("initial_amount"))
    deposits = cents(register.get("deposits"))
    withdrawals = cents(register.get("withdrawals"))
    employee_receipts = _employee_receipts(register)

    troco_ajuste, troco_pendentes = await _delivery_change_for_register(register["id"])
    open_orders = await db.orders.count_documents(nostfood.OPEN_CASH_ORDERS_QUERY)
    online_cursor = db.orders.find({
        "is_closed": False,
        "source": "online",
        "status": {"$ne": "cancelled"},
        "payment_status": {"$ne": "to_collect"},
        "is_test": {"$ne": True},
    }, {"_id": 0})
    async for order in online_cursor:
        online_bucket(online_open, order)
    def serialize_online(source):
        return {
            name: {"orders": data["orders"], "gross": money(data["gross"])}
            for name, data in source.items()
        }


    report = {
        "register_id": register["id"],
        "opened_at": opened_at,
        "generated_at": generated_at,
        "payment_methods": {
            key: money(value)
            for key, value in methods.items()
        },
        "total_sales": money(total_sales),
        "site_sales": {**site_sales, "gross": money(site_sales["gross"])},  # já somado em total_sales
        "total_change": money(total_change),
        "closed_orders": closed_orders,
        "open_orders": open_orders,
        "online_completed": serialize_online(online_completed),
        "online_open": serialize_online(online_open),
        "initial_amount": money(initial),
        "deposits": money(deposits),
        "withdrawals": money(withdrawals),
        "employee_receipts": _serialize_employee_receipts(employee_receipts),
        "expected_cash": money(
            initial + methods["cash"] + deposits - withdrawals + employee_receipts["cash"] + troco_ajuste
        ),
        "delivery_change_adjustment": money(troco_ajuste),
        "delivery_change_pending": troco_pendentes,
        "warnings": warnings,
        # Descontos manuais, cortesias e promoções dos itens, separados.
        **_serialize_adjustments(adjustments),
        # Só informativo: comandas abertas com parte paga (o fechamento é bloqueado com comanda aberta).
        "open_partial_payments": await _open_partial_payments_summary(),
        # NostFood: a cobrar na entrega ainda abertos (bloqueiam) e marcados "Não recebido".
        "pending_to_collect": await nostfood.pending_to_collect(),
        "not_received": await nostfood.not_received_between(opened_at, generated_at),
        "service_fee_removed": await _service_fee_removed_between(opened_at, generated_at),
    }
    report["preview_token"] = _make_closing_preview_token(report, current_user["id"])
    return report

@api_router.post("/cash-register/close")
async def close_register(
    close_data: dict,
    current_user: dict = Depends(
        require_role([UserRole.ADMIN, UserRole.CASHIER])
    )
):
    register = await db.cash_registers.find_one(
        {"is_open": True}, {"_id": 0}
    )
    if not register:
        raise HTTPException(
            status_code=400,
            detail="Nenhum caixa aberto"
        )

    # Não permite fechar com comandas pendentes.
    pending = await db.orders.count_documents(nostfood.OPEN_CASH_ORDERS_QUERY)
    if pending:
        raise HTTPException(
            status_code=409,
            detail=f"Existem {pending} comandas abertas"
        )

    # A via provisória deve ter sido solicitada, impressa e conferida.
    # O navegador NÃO consegue confirmar automaticamente que houve papel.
    if close_data.get("printed_confirmed") is not True:
        raise HTTPException(status_code=400, detail="Confirme a impressão e conferência da prévia")

    # Dinheiro contado na gaveta (gaveta.py): obrigatório; a diferença é conferida mais abaixo.
    try:
        counted_cents = gaveta.contado_em_centavos(close_data.get("counted_cash"))
    except gaveta.GavetaError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    preview_token = close_data.get("preview_token")
    if not isinstance(preview_token, str) or not preview_token:
        raise HTTPException(status_code=400, detail="Gere a prévia antes de encerrar o caixa")

    try:
        token = jwt.decode(preview_token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=409, detail="Prévia inválida ou expirada. Imprima novamente")

    if (token.get("purpose") != "cash_close_preview"
            or token.get("register_id") != register["id"]
            or token.get("operator_id") != current_user["id"]):
        raise HTTPException(status_code=409, detail="Prévia não corresponde a este caixa/operador")

    # Recalcula os dados no servidor: se houve pagamento, venda, sangria,
    # reforço ou pedido online novo, a prévia impressa fica desatualizada.
    fresh = await preview_cash_register(current_user)
    if token.get("digest") != _closing_preview_hash(fresh):
        raise HTTPException(status_code=409, detail="Os valores mudaram após a impressão. Gere outra prévia")
    if fresh.get("warnings") or fresh.get("open_orders", 0):
        raise HTTPException(status_code=409, detail="Há inconsistências ou comandas presenciais em aberto")

    opened_at = register["opened_at"]
    closed_at = datetime.now(timezone.utc).isoformat()

    def cents(value):
        return round(float(value or 0) * 100)

    def money(value):
        return round(value / 100, 2)

    methods = {
        "cash": 0,
        "pix": 0,
        "credit": 0,
        "debit": 0,
        "card": 0,
        "voucher": 0,
    }

    online_completed = {}
    def online_bucket(order):
        platform = order.get("platform") or order.get("origin") or "other"
        bucket = online_completed.setdefault(platform, {"orders": 0, "gross": 0})
        bucket["orders"] += 1
        bucket["gross"] += cents(order.get("total"))

    total_sales = 0
    site_sales = {"orders": 0, "gross": 0}
    closed_orders = 0
    cancelled_orders = 0
    courtesy_orders = 0
    courtesy_amount = 0
    adjustments = _new_adjustments()
    missing_payments = []
    payment_errors = []
    total_change = 0

    cursor = db.orders.find({
        "is_closed": True,
        "closed_at": {
            "$gte": opened_at,
            "$lte": closed_at
        }
    }, {"_id": 0})

    async for order in cursor:
        if nostfood.excluded_from_cash(order):  # teste ou "Não recebido"
            continue

        if order.get("status") == "cancelled":
            cancelled_orders += 1
            continue

        if order.get("is_comp"):
            courtesy_orders += 1
            courtesy_amount += cents(order.get("total"))
            continue

        if nostfood.settles_on_platform(order):
            online_bucket(order)
            continue

        order_total = cents(order.get("total"))

        payments = await db.payments.find(
            {"order_id": order["id"]},
            {"_id": 0}
        ).to_list(length=None)

        if not payments and order_total > 0:
            missing_payments.append(order["id"])
            continue

        paid = sum(cents(p.get("amount")) for p in payments)

        if paid < order_total:
            payment_errors.append(order["id"])
            continue

        # Pagamento acima do total só é conciliado
        # quando há dinheiro suficiente para o troco.
        change = paid - order_total
        cash_received = sum(
            cents(p.get("amount"))
            for p in payments
            if p.get("method") == "cash"
        )

        if change > cash_received:
            payment_errors.append(order["id"])
            continue

        for payment in payments:
            method = payment.get("method")
            if method not in methods:
                payment_errors.append(order["id"])
                break
        else:
            for payment in payments:
                method = payment["method"]
                methods[method] += cents(payment.get("amount"))

            methods["cash"] -= change
            total_change += change
            total_sales += order_total
            closed_orders += 1
            _add_site_sale(site_sales, order, order_total)
            _add_adjustments(adjustments, order)

    # Não encerra o caixa se houver pagamentos
    # que não podem ser conciliados corretamente.
    if missing_payments or payment_errors:
        raise HTTPException(
            status_code=409,
            detail={
                "message": (
                    "Fechamento bloqueado: existem "
                    "pagamentos que precisam de conferência"
                ),
                "sem_pagamento": missing_payments,
                "pagamento_inconsistente": payment_errors,
            }
        )

    initial = cents(register.get("initial_amount"))
    deposits = cents(register.get("deposits"))
    withdrawals = cents(register.get("withdrawals"))

    employee_receipts = _employee_receipts(register)
    troco_ajuste, troco_pendentes = await _delivery_change_for_register(register["id"])
    expected_cash = (
        initial
        + methods["cash"]
        + deposits
        - withdrawals
        + employee_receipts["cash"]
        + troco_ajuste
    )

    report = {
        "register_id": register["id"],
        "opened_at": opened_at,
        "closed_at": closed_at,
        "opened_by": register.get("opened_by"),
        "closed_by": current_user.get("name"),
        "payment_methods": {
            key: money(value)
            for key, value in methods.items()
        },
        "total_sales": money(total_sales),
        "site_sales": {**site_sales, "gross": money(site_sales["gross"])},  # já somado em total_sales
        "online_completed": {
            name: {"orders": data["orders"], "gross": money(data["gross"])}
            for name, data in online_completed.items()
        },
        "online_open": fresh.get("online_open", {}),
        "online_gross_total": money(sum(x["gross"] for x in online_completed.values())),
        "gross_total_all_channels": money(total_sales + sum(x["gross"] for x in online_completed.values())),
        "closed_orders": closed_orders,
        "cancelled_orders": cancelled_orders,
        "courtesy_orders": courtesy_orders,
        "courtesy_amount": money(courtesy_amount),
        **_serialize_adjustments(adjustments),
        "total_change": money(total_change),
        "initial_amount": money(initial),
        "deposits": money(deposits),
        "withdrawals": money(withdrawals),
        "employee_receipts": _serialize_employee_receipts(employee_receipts),
        "expected_cash": money(expected_cash),
        "delivery_change_adjustment": money(troco_ajuste),
        "delivery_change_pending": troco_pendentes,
        "not_received": await nostfood.not_received_between(opened_at, closed_at),
        "service_fee_removed": await _service_fee_removed_between(opened_at, closed_at),
    }

    if (report["total_sales"] != fresh["total_sales"]
            or report["expected_cash"] != fresh["expected_cash"]
            or report["online_completed"] != fresh["online_completed"]
            or report["payment_methods"] != fresh["payment_methods"]):
        raise HTTPException(status_code=409, detail="Valores alterados durante o fechamento. Imprima novamente")

    # Checagem final para reduzir o risco de uma movimentação concorrente
    # entre a conferência e a gravação do relatório definitivo.
    if await db.orders.count_documents(nostfood.OPEN_CASH_ORDERS_QUERY):
        raise HTTPException(status_code=409, detail="Nova comanda presencial aberta; reimprima a prévia")
    latest = await preview_cash_register(current_user)
    if token.get("digest") != _closing_preview_hash(latest):
        raise HTTPException(status_code=409, detail="Movimentação detectada; reimprima a prévia")

    try:
        contagem = gaveta.conferir(counted_cents, expected_cash, close_data.get("difference_justification"))
    except gaveta.GavetaError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    report.update(contagem)

    result = await db.cash_registers.update_one(
        {
            "id": register["id"],
            "is_open": True
        },
        {
            "$set": {
                "is_open": False,
                "closed_at": closed_at,
                "closed_by": current_user.get("name"),
                "closed_by_id": current_user.get("id"),
                "final_amount": money(expected_cash),
                "total_sales": money(total_sales),
                "closing_report": report,
                **contagem,
            }
        }
    )

    if result.modified_count != 1:
        raise HTTPException(
            status_code=409,
            detail="Este caixa já foi encerrado"
        )

    return {
        "message": "Caixa fechado com sucesso",
        "final_amount": money(expected_cash),
        "report": report,
    }


@api_router.get("/cash-register/history")
async def cash_register_history(
    limit: int = 30,
    current_user: dict = Depends(get_current_user)
):
    """Histórico do caixa: últimos fechamentos com esperado, contado, diferença e justificativa."""
    limit = max(1, min(int(limit or 30), 200))
    regs = await db.cash_registers.find({"is_open": False}, {"_id": 0}).sort("closed_at", -1).to_list(limit)
    return [gaveta.linha_historico(r) for r in regs]


@api_router.get("/cash-register/last-closed/report")
async def last_closed_cash_report(
    current_user: dict = Depends(get_current_user)
):
    closed = await db.cash_registers.find_one(
        {"is_open": False, "closing_report": {"$exists": True}},
        {"_id": 0, "id": 1, "closing_report": 1},
        sort=[("closed_at", -1)],
    )
    if not closed:
        raise HTTPException(status_code=404, detail="Nenhum fechamento anterior encontrado")
    return closed["closing_report"]


@api_router.get("/cash-register/{register_id}/closing-report")
async def get_closed_cash_report(
    register_id: str,
    current_user: dict = Depends(get_current_user)
):
    closed = await db.cash_registers.find_one(
        {"id": register_id, "is_open": False},
        {"_id": 0, "closing_report": 1},
    )
    if not closed or not closed.get("closing_report"):
        raise HTTPException(status_code=404, detail="Fechamento ainda não disponível")
    return closed["closing_report"]


def _employee_receipts(register: dict) -> dict:
    """Quitações de consumo de funcionários neste caixa (employee_credit.py), em centavos.

    Não são vendas: ficam fora do total vendido, dos 10% e do faturamento.
    Só o dinheiro entra no esperado da gaveta.
    """
    values = {m: int(register.get(f"employee_receipts_{m}_cents") or 0) for m in ("cash", "pix", "card")}
    return {**values, "total": sum(values.values())}


def _serialize_employee_receipts(receipts: dict) -> dict:
    return {k: round(v / 100, 2) for k, v in receipts.items()}


@api_router.post("/cash-register/withdrawal")
async def register_withdrawal(movement_data: dict, current_user: dict = Depends(get_current_user)):
    """Sangria. Body: {amount, reason, pin, device_id}; admin logado não digita PIN."""
    amount = movement_data.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount <= 0:
        raise HTTPException(status_code=400, detail="Informe um valor de sangria maior que zero")
    reason = movement_data.get("reason")
    reason = reason.strip() if isinstance(reason, str) else ""
    if not reason:
        raise HTTPException(status_code=400, detail="Informe o motivo da sangria")
    register = await db.cash_registers.find_one({"is_open": True}, {"_id": 0})
    if not register:
        raise HTTPException(status_code=400, detail="Abra o caixa antes de registrar a sangria")
    admin = await _authorize_admin(current_user, movement_data, "Sangria")
    
    movement = CashMovement(
        register_id=register["id"],
        type="withdrawal",
        amount=amount,
        reason=reason,
        created_by=current_user["id"]
    )
    mov_dict = movement.model_dump()
    mov_dict.update({"created_by_name": current_user.get("name"),
                     "authorized_by_id": admin.get("id"), "authorized_by_name": admin.get("name")})
    mov_dict["created_at"] = mov_dict["created_at"].isoformat()
    
    await db.cash_movements.insert_one(mov_dict)
    await db.cash_registers.update_one(
        {"id": register["id"]},
        {"$inc": {"withdrawals": amount}}
    )
    logger.info(f"[SANGRIA] valor={amount} por={current_user.get('name')} "
                f"autorizado_por={admin.get('name')} — {reason}")
    return {"message": "Sangria registrada", "authorized_by": admin.get("name")}

@api_router.post("/cash-register/deposit")
async def register_deposit(movement_data: dict, current_user: dict = Depends(get_current_user)):
    register = await db.cash_registers.find_one({"is_open": True}, {"_id": 0})
    if not register:
        raise HTTPException(status_code=400, detail="No open register")
    
    movement = CashMovement(
        register_id=register["id"],
        type="deposit",
        amount=movement_data["amount"],
        reason=movement_data["reason"],
        created_by=current_user["id"]
    )
    mov_dict = movement.model_dump()
    mov_dict["created_at"] = mov_dict["created_at"].isoformat()
    
    await db.cash_movements.insert_one(mov_dict)
    await db.cash_registers.update_one(
        {"id": register["id"]},
        {"$inc": {"deposits": movement_data["amount"]}}
    )
    return {"message": "Deposit registered"}

# ==================== INVOICE ROUTES (MOCK) ====================
@api_router.get("/invoices", response_model=List[dict], dependencies=[Depends(get_current_user)])
async def get_invoices():
    invoices = await db.invoices.find({}, {"_id": 0}).to_list(500)
    return [invoice_view(i) for i in invoices]

def mask_cpf(cpf) -> Optional[str]:
    """CPF mascarado: só os 3 dígitos do meio aparecem (***.456.***-**)."""
    if not cpf:
        return cpf
    digits = "".join(ch for ch in str(cpf) if ch.isdigit())
    if len(digits) != 11:
        return "***"  # formato inesperado: não mostra nada
    return f"***.{digits[3:6]}.***-**"

def invoice_view(invoice: dict) -> dict:
    """Nota para a tela: o CPF completo nunca sai da API."""
    return {**invoice, "customer_cpf": mask_cpf(invoice.get("customer_cpf"))}

@api_router.post("/invoices", dependencies=[Depends(get_current_user)])
async def create_invoice(invoice_data: InvoiceBase):
    order = await db.orders.find_one({"id": invoice_data.order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    
    invoice = Invoice(**invoice_data.model_dump(), total=order["total"])
    inv_dict = invoice.model_dump()
    inv_dict["created_at"] = inv_dict["created_at"].isoformat()
    await db.invoices.insert_one(inv_dict)
    return invoice_view({k: v for k, v in inv_dict.items() if k != "_id"})

# ==================== REPORTS ROUTES ====================
def _sold_orders_match(start_date) -> dict:
    """Pedidos que contam como venda: fechados, sem cancelado, cortesia, teste ou "Não recebido"."""
    return {"is_closed": True, "closed_at": {"$gte": start_date.isoformat()},
            "is_comp": {"$ne": True}, "status": {"$ne": "cancelled"},
            "is_test": {"$ne": True}, "payment_status": {"$ne": "not_received"}}

@api_router.get("/reports/sales")
async def get_sales_report(period: str = "daily", current_user: dict = Depends(get_current_user)):
    today = datetime.now(timezone.utc)
    
    if period == "daily":
        start_date = today.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "weekly":
        start_date = today - timedelta(days=7)
    elif period == "monthly":
        start_date = today - timedelta(days=30)
    else:
        start_date = today - timedelta(days=1)
    
    # Pedido cancelado não é venda (se começou a ser feito, o custo vai para stock_losses).
    sold = _sold_orders_match(start_date)
    pipeline = [
        {"$match": sold},
        {"$group": {
            "_id": None,
            "total_sales": {"$sum": "$total"},
            "total_orders": {"$sum": 1},
            "avg_ticket": {"$avg": "$total"},
            # Separados: desconto manual, cortesia de item e promoção (pedido antigo sem o campo soma 0).
            "item_discount_total": {"$sum": {"$ifNull": ["$item_discount_total", 0]}},
            "item_courtesy_total": {"$sum": {"$ifNull": ["$item_courtesy_total", 0]}},
            "item_promo_total": {"$sum": {"$ifNull": ["$item_promo_total", 0]}},
        }}
    ]
    
    result = await db.orders.aggregate(pipeline).to_list(1)
    
    # Get top products
    product_pipeline = [
        {"$match": sold},
        {"$unwind": "$items"},
        {"$match": {"items.status": {"$ne": "cancelled"}}},
        {"$group": {
            "_id": "$items.product_name",
            "quantity": {"$sum": "$items.quantity"},
            "revenue": {"$sum": {"$multiply": ["$items.unit_price", "$items.quantity"]}}
        }},
        {"$sort": {"quantity": -1}},
        {"$limit": 10}
    ]
    top_products = await db.orders.aggregate(product_pipeline).to_list(10)
    
    return {
        "period": period,
        "summary": result[0] if result else {"total_sales": 0, "total_orders": 0, "avg_ticket": 0,
                                             "item_discount_total": 0, "item_courtesy_total": 0,
                                             "item_promo_total": 0},
        "top_products": top_products
    }

@api_router.get("/reports/profit")
async def get_profit_report(period: str = "daily", current_user: dict = Depends(get_current_user)):
    today = datetime.now(timezone.utc)
    
    if period == "daily":
        start_date = today.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "weekly":
        start_date = today - timedelta(days=7)
    else:
        start_date = today - timedelta(days=30)
    
    # Get sales
    # Mesmo filtro de /reports/sales (cancelado, teste e "Não recebido" não são venda).
    # Cortesia continua contando aqui, como antes deste ajuste.
    sold = _sold_orders_match(start_date)
    sold.pop("is_comp")
    sales_pipeline = [
        {"$match": sold},
        {"$group": {"_id": None, "total": {"$sum": "$total"}}}
    ]
    sales = await db.orders.aggregate(sales_pipeline).to_list(1)
    total_sales = sales[0]["total"] if sales else 0
    
    # Estimate costs (simplified - in real app would track actual costs)
    estimated_cost = total_sales * 0.35  # Assuming 35% cost
    profit = total_sales - estimated_cost
    margin = (profit / total_sales * 100) if total_sales > 0 else 0
    
    return {
        "period": period,
        "total_sales": total_sales,
        "estimated_cost": estimated_cost,
        "profit": profit,
        "margin_percentage": margin
    }

# ==================== SOCKET.IO EVENTS ====================
# Toda conexão exige token JWT válido de usuário ativo (auth = {"token": ...}).
# Cada conexão entra nas salas "staff", "role:<perfil>" e "user:<id>"; o
# servidor escolhe as salas, o navegador não.
SOCKET_STAFF_ROOM = "staff"
# Salas por código (PR 3): cada conexão entra em "cod:<código>" para cada código que tem,
# em "area:gestao" se tem algum código de Gestão, e em UMA só sala de pedidos:
# "pedidos:completa" (com dados do cliente) ou "pedidos:restrita". Assim ninguém recebe
# o mesmo pedido duas vezes, nem a versão sem telefone apaga a completa.
SOCKET_PEDIDOS_COMPLETA = "pedidos:completa"
SOCKET_PEDIDOS_RESTRITA = "pedidos:restrita"
SOCKET_GESTAO_ROOM = "area:gestao"
# Campos do pedido que só a sala completa recebe.
# customer_address, latitude e longitude: endereço dos pedidos da NostFood.
ORDER_PRIVATE_FIELDS = ("customer_phone", "address", "change_for", "delivery_cash", "customer_address", "latitude", "longitude")
# "Item pronto" sai das telas da Cozinha e do Bar (KitchenPage, BarPage).
SOCKET_ITEM_READY_CODIGOS = ("cozinha", "bar", "churrasqueira")
SOCKET_CLEANING_CODIGOS = ("mesas",)


def socket_codigo_room(codigo: str) -> str:
    return f"cod:{codigo}"


def socket_rooms_for(user: dict) -> list:
    """Salas de uma conexão, decididas pelo servidor a partir dos códigos da pessoa."""
    codigos = permissoes.codigos(user)
    rooms = [SOCKET_STAFF_ROOM, socket_user_room(user["id"]),
             SOCKET_PEDIDOS_COMPLETA if permissoes.ve_dados_cliente(user) else SOCKET_PEDIDOS_RESTRITA]
    rooms += [socket_codigo_room(c) for c in sorted(codigos)]
    if any(permissoes.area(c) == "gestao" for c in codigos):
        rooms.append(SOCKET_GESTAO_ROOM)
    return rooms


def socket_user_room(user_id: str) -> str:
    return f"user:{user_id}"


def strip_customer_data(data):
    """Pedido (ou lista de pedidos) sem telefone, endereço e troco, e só com
    o primeiro nome do cliente. Não altera o objeto original."""
    if isinstance(data, list):
        return [strip_customer_data(item) for item in data]
    if not isinstance(data, dict):
        return data
    clean = {k: v for k, v in data.items() if k not in ORDER_PRIVATE_FIELDS}
    name = clean.get("customer_name")
    if isinstance(name, str) and name.strip():
        clean["customer_name"] = name.strip().split()[0]
    return clean


# Página pública de acompanhar: espaço próprio, sem login. O cliente entra só na sala do pedido do
# link dele e recebe só "mudou", sem dados; a tela busca o andamento pela rota pública.
TRACKING_NAMESPACE = "/acompanhar"
TRACKING_EVENTS = ("order_updated", "order_closed", "order_cancelled")


async def _tell_customer(event, data):
    order_id = data.get("order_id") or data.get("id") if isinstance(data, dict) else None
    if event in TRACKING_EVENTS and order_id:
        await sio.emit("mudou", {}, room=f"pedido:{order_id}", namespace=TRACKING_NAMESPACE)


@sio.on("connect", namespace=TRACKING_NAMESPACE)
async def tracking_connect(sid, environ, auth=None):
    codigo = auth.get("codigo") if isinstance(auth, dict) else None
    order = None
    if isinstance(codigo, str) and len(codigo) >= TRACKING_TOKEN_MIN_LEN:
        scope = environ.get("asgi.scope")
        if scope and await _rate_limited("acompanhar-socket", _client_ip(HTTPConnection(scope)), *PUBLIC_TRACKING_LIMIT):
            raise socketio.exceptions.ConnectionRefusedError("limite")
        order = await db.orders.find_one({"tracking_token": codigo}, {"_id": 0, "id": 1})
    if not order:
        raise socketio.exceptions.ConnectionRefusedError("nao_encontrado")
    await sio.enter_room(sid, f"pedido:{order['id']}", namespace=TRACKING_NAMESPACE)


async def emit_staff(event, data):
    """Evento sem dados pessoais: todos os usuários logados."""
    await sio.emit(event, data, room=SOCKET_STAFF_ROOM)
    await _tell_customer(event, data)


async def emit_admins(event, data):
    """Evento de gestão (ex.: estoque, custos, avisos da NostFood): quem tem algum código de Gestão."""
    await sio.emit(event, data, room=SOCKET_GESTAO_ROOM)


async def emit_orders(event, data):
    """Pedidos: completos para quem tem caixa ou pedidos online; sem dados pessoais
    para os outros. Cada conexão está em uma só das duas salas."""
    await sio.emit(event, data, room=SOCKET_PEDIDOS_COMPLETA)
    await sio.emit(event, strip_customer_data(data), room=SOCKET_PEDIDOS_RESTRITA)
    await _tell_customer(event, data)


async def _socket_user_from_auth(auth):
    """Usuário ativo dono do token em auth["token"], ou None."""
    token = auth.get("token") if isinstance(auth, dict) else None
    if not token or not isinstance(token, str):
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None
    user_id = payload.get("sub")
    if not user_id:
        return None
    if aparelhos.e_aparelho(user_id):
        return await aparelhos.para_socket(payload)
    user = await db.users.find_one({"id": user_id}, {"_id": 0, "id": 1, "role": 1, "is_active": 1, "token_version": 1,
                                                     "liberados": 1, "retirados": 1})
    if not user or user.get("is_active", True) is False:
        return None
    if not token_version_matches(payload, user):
        return None
    if not permissoes.codigos(user):
        return None
    return user


async def _socket_codigos(sid) -> set:
    try:
        session = await sio.get_session(sid)
    except KeyError:
        return set()
    return set((session or {}).get("codigos") or [])


async def disconnect_user_sockets(user_id: str):
    """Derruba as conexões em tempo real abertas de um usuário (ex.: ao
    desativá-lo ou trocar o perfil). Ele só volta com um token válido."""
    room = socket_user_room(user_id)
    sids = [sid for sid, _ in sio.manager.get_participants("/", room)]
    for sid in sids:
        await sio.disconnect(sid)
    return len(sids)


@sio.event
async def connect(sid, environ, auth=None):
    user = await _socket_user_from_auth(auth)
    if user is None:
        logger.info("Socket recusado (sem token válido): %s", sid)
        # O frontend trata "unauthorized" levando ao login.
        raise socketio.exceptions.ConnectionRefusedError("unauthorized")
    await sio.save_session(sid, {"user_id": user["id"], "role": user["role"],
                                 "codigos": sorted(permissoes.codigos(user))})
    for room in socket_rooms_for(user):
        await sio.enter_room(sid, room)
    logger.info("Socket conectado: %s (perfil %s)", sid, user["role"])
    await sio.emit('connection_established', {'sid': sid}, room=sid)

@sio.event
async def disconnect(sid):
    logger.info(f"Client disconnected: {sid}")

@sio.event
async def join_room(sid, data):
    # Mantido só por compatibilidade com o frontend: as salas são definidas
    # pelo servidor na conexão. Pedidos de sala vindos do navegador são ignorados.
    return None

@sio.event
async def leave_room(sid, data):
    return None

@sio.event
async def item_ready(sid, data):
    """Notifica garçom que item está pronto"""
    if not await _socket_codigos(sid) & set(SOCKET_ITEM_READY_CODIGOS):
        return None
    data = data if isinstance(data, dict) else {}
    table_number = data.get('tableNumber')
    product_name = data.get('productName')
    item_type = data.get('type', 'food')
    
    # Emite para todos os usuários logados (o garçom filtra na tela)
    await emit_staff('waiter_notification', {
        'tableNumber': table_number,
        'productName': product_name,
        'type': item_type,
        'message': f'{product_name} pronto para Mesa {table_number}'
    })
    logger.info(f"Item ready notification: {product_name} for table {table_number}")

@sio.event
async def request_cleaning(sid, data):
    """Solicita limpeza da mesa (grava no banco: só quem tem Mesas)."""
    if not await _socket_codigos(sid) & set(SOCKET_CLEANING_CODIGOS):
        return None
    data = data if isinstance(data, dict) else {}
    table_id = data.get('tableId')
    table_number = data.get('tableNumber')
    
    if table_id:
        await db.tables.update_one(
            {"id": table_id},
            {"$set": {"status": "cleaning"}}
        )
        tables = await get_tables()
        await emit_staff('tables_updated', tables)
        logger.info(f"Cleaning requested for table {table_number}")

# ==================== TECHNICAL SHEETS ROUTES ====================
@api_router.get("/technical-sheets")
async def get_technical_sheets(current_user: dict = Depends(get_current_user)):
    sheets = await db.technical_sheets.find({}, {"_id": 0}).to_list(500)
    return sheets

@api_router.get("/technical-sheets/by-product/{product_id}")
async def get_sheet_by_product(product_id: str, current_user: dict = Depends(get_current_user)):
    sheet = await db.technical_sheets.find_one({"product_id": product_id}, {"_id": 0})
    if not sheet:
        raise HTTPException(status_code=404, detail="Ficha técnica não encontrada")
    return sheet

@api_router.get("/technical-sheets/{sheet_id}")
async def get_technical_sheet(sheet_id: str, current_user: dict = Depends(get_current_user)):
    sheet = await db.technical_sheets.find_one({"id": sheet_id}, {"_id": 0})
    if not sheet:
        raise HTTPException(status_code=404, detail="Ficha técnica não encontrada")
    return sheet

@api_router.post("/technical-sheets")
async def create_technical_sheet(data: dict, current_user: dict = Depends(get_current_user)):
    existing = await db.technical_sheets.find_one({"product_id": data["product_id"]})
    if existing:
        raise HTTPException(status_code=400, detail="Já existe ficha técnica para este produto")
    sheet = {
        "id": str(uuid.uuid4()),
        "product_id": data["product_id"],
        "product_name": data.get("product_name", ""),
        "image_url": data.get("image_url", ""),
        "ingredients": data.get("ingredients", []),
        "assembly_steps": data.get("assembly_steps", []),
        "notes": data.get("notes", ""),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.technical_sheets.insert_one(sheet)
    sheet.pop("_id", None)
    return sheet

@api_router.put("/technical-sheets/{sheet_id}")
async def update_technical_sheet(sheet_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    update = {k: v for k, v in data.items() if k not in ("id", "_id", "created_at")}
    update["updated_at"] = datetime.now(timezone.utc).isoformat()
    result = await db.technical_sheets.update_one({"id": sheet_id}, {"$set": update})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Ficha técnica não encontrada")
    sheet = await db.technical_sheets.find_one({"id": sheet_id}, {"_id": 0})
    return sheet

@api_router.delete("/technical-sheets/{sheet_id}")
async def delete_technical_sheet(sheet_id: str, current_user: dict = Depends(get_current_user)):
    result = await db.technical_sheets.delete_one({"id": sheet_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Ficha técnica não encontrada")
    return {"message": "Ficha técnica excluída"}

# ==================== RECIPES (CMV) ROUTES ====================
# Regras puras (origem do custo, unidades, margem por canal) ficam em cmv.py.

async def _stock_names(stock_items: list) -> dict:
    """Nome de cada item de estoque (stock.name ou o produto vinculado), sem N consultas."""
    linked = {s.get("product_id") for s in stock_items if not s.get("name") and s.get("product_id")}
    prods = {}
    if linked:
        async for p in db.products.find({"id": {"$in": list(linked)}}, {"_id": 0, "id": 1, "name": 1}):
            prods[p["id"]] = p.get("name")
    return {s["id"]: s.get("name") or prods.get(s.get("product_id")) or s.get("product_id") or s["id"]
            for s in stock_items if s.get("id")}


async def _compute_recipe_cost(recipe: dict, stock_by_id: Optional[dict] = None, names: Optional[dict] = None) -> dict:
    """Custo da receita (total_cost, ingredients_detail, incomplete_ingredients) com conversão de unidades.

    Inclui insumos excluídos (custo continua o último cadastrado). stock_by_id e
    names permitem calcular muitas receitas com uma só leitura do estoque.
    """
    if stock_by_id is None:
        ids = [i.get("stock_item_id") for i in recipe.get("ingredients", []) if i.get("stock_item_id")]
        items = await db.stock.find({"id": {"$in": ids}}, {"_id": 0}).to_list(None) if ids else []
        stock_by_id = {s["id"]: s for s in items}
        names = await _stock_names(items)
    return cmv.recipe_cost(recipe.get("ingredients", []), stock_by_id, names)


async def _clean_ingredients(raw) -> list:
    """Valida os ingredientes enviados: insumo existente, quantidade > 0 e unidade compatível."""
    if not isinstance(raw, list):
        raise HTTPException(status_code=422, detail="ingredients deve ser uma lista")
    clean = []
    for idx, ing in enumerate(raw, start=1):
        if not isinstance(ing, dict):
            raise HTTPException(status_code=422, detail=f"Ingrediente {idx} inválido")
        sid = ing.get("stock_item_id")
        try:
            qty = float(ing.get("quantity") or 0)
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail=f"Ingrediente {idx}: quantidade inválida")
        if not sid or qty <= 0:
            raise HTTPException(status_code=422, detail=f"Ingrediente {idx}: informe o insumo e a quantidade")
        stock_item = await db.stock.find_one({"id": sid}, {"_id": 0})
        if not stock_item:
            raise HTTPException(status_code=422, detail=f"Ingrediente {idx}: insumo não encontrado no estoque")
        item = {"stock_item_id": sid, "quantity": qty}
        unit = cmv.normalize_unit(ing.get("unit"))
        if unit:
            try:
                cmv.to_stock_qty(qty, unit, stock_item.get("unit"))
            except cmv.UnitError as exc:
                name = await _stock_item_name(stock_item)
                raise HTTPException(status_code=422, detail=f"{name}: {exc}")
            item["unit"] = unit
        clean.append(item)
    return clean


@api_router.get("/recipes")
async def list_recipes(current_user: dict = Depends(get_current_user)):
    recipes = await db.recipes.find({}, {"_id": 0}).to_list(1000)
    return recipes

@api_router.get("/recipes/unit-check", dependencies=[Depends(get_current_user)])
async def recipes_unit_check():
    """Receitas com quantidade sem unidade que parece estar em outra escala (ex.: 150 num insumo em kg).

    Só lista; nada é alterado. Corrigir é abrir a receita e escolher a unidade do ingrediente.
    """
    recipes = await db.recipes.find({}, {"_id": 0}).to_list(None)
    stock_items = await db.stock.find({}, {"_id": 0}).to_list(None)
    stock_by_id = {s["id"]: s for s in stock_items}
    names = await _stock_names(stock_items)
    products = {p["id"]: p async for p in db.products.find({}, {"_id": 0, "id": 1, "name": 1, "deleted": 1})}
    out = []
    for recipe in recipes:
        product = products.get(recipe.get("product_id"))
        if not product or product.get("deleted"):
            continue
        for ing in recipe.get("ingredients", []):
            stock = stock_by_id.get(ing.get("stock_item_id"))
            if not stock:
                continue
            reason = cmv.suspicious_unit(ing.get("quantity"), ing.get("unit"), stock.get("unit"))
            if reason:
                out.append({"recipe_id": recipe.get("id"), "product_id": product["id"],
                            "product_name": product.get("name", ""), "stock_item_id": stock["id"],
                            "ingredient_name": names.get(stock["id"], ""), "quantity": ing.get("quantity"),
                            "stock_unit": stock.get("unit"), "reason": reason})
    return sorted(out, key=lambda r: (r["product_name"], r["ingredient_name"]))

@api_router.get("/recipes/by-product/{product_id}")
async def get_recipe_by_product(product_id: str, current_user: dict = Depends(get_current_user)):
    recipe = await db.recipes.find_one({"product_id": product_id}, {"_id": 0})
    if not recipe:
        raise HTTPException(status_code=404, detail="Receita não encontrada")
    detail = await _compute_recipe_cost(recipe)
    return {**recipe, **detail}

@api_router.get("/recipes/{recipe_id}")
async def get_recipe(recipe_id: str, current_user: dict = Depends(get_current_user)):
    recipe = await db.recipes.find_one({"id": recipe_id}, {"_id": 0})
    if not recipe:
        raise HTTPException(status_code=404, detail="Receita não encontrada")
    detail = await _compute_recipe_cost(recipe)
    return {**recipe, **detail}

@api_router.post("/recipes")
async def create_recipe(data: dict, current_user: dict = Depends(get_current_user)):
    if not data.get("product_id"):
        raise HTTPException(status_code=400, detail="product_id é obrigatório")
    existing = await db.recipes.find_one({"product_id": data["product_id"]})
    if existing:
        raise HTTPException(status_code=400, detail="Já existe receita para este produto. Use PUT para atualizar.")
    recipe = {
        "id": str(uuid.uuid4()),
        "product_id": data["product_id"],
        "ingredients": await _clean_ingredients(data.get("ingredients", [])),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.recipes.insert_one(recipe)
    recipe.pop("_id", None)
    detail = await _compute_recipe_cost(recipe)
    return {**recipe, **detail}

@api_router.put("/recipes/{recipe_id}")
async def update_recipe(recipe_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    update = {
        "ingredients": await _clean_ingredients(data.get("ingredients", [])),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    result = await db.recipes.update_one({"id": recipe_id}, {"$set": update})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Receita não encontrada")
    recipe = await db.recipes.find_one({"id": recipe_id}, {"_id": 0})
    detail = await _compute_recipe_cost(recipe)
    return {**recipe, **detail}

@api_router.delete("/recipes/{recipe_id}")
async def delete_recipe(recipe_id: str, current_user: dict = Depends(get_current_user)):
    result = await db.recipes.delete_one({"id": recipe_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Receita não encontrada")
    return {"message": "Receita excluída"}


async def _platform_fee_pcts() -> dict:
    """Taxas de plataforma (%) configuradas no Financeiro (iFood e 99)."""
    from finance_module import DEFAULT_SETTINGS
    doc = await db.finance_settings.find_one({"_id": "config"}) or {}
    return {**DEFAULT_SETTINGS["taxa_plataforma_pct"], **(doc.get("taxa_plataforma_pct") or {})}


def _cmv_row(product: dict, recipe: Optional[dict], detail: Optional[dict], own_stock: Optional[dict],
             fee_pcts: dict, category: Optional[dict], side: Optional[dict] = None) -> dict:
    """side = {"name", "cost"} do acompanhamento incluso no site (custo None se sem custo)."""
    price = float(product.get("price", 0) or 0)
    origin = cmv.product_cost(product, recipe, detail, own_stock)
    cost = origin["cost"]
    # Pedido direto: preço do site e o custo do acompanhamento incluso (batata 100 g).
    channels = cmv.channel_margins(price, cost, fee_pcts,
                                   site_price=_site_price(product),
                                   site_extra_cost=(side or {}).get("cost") if side else 0.0)
    has_recipe = bool(recipe and recipe.get("ingredients"))
    return {
        "product_id": product["id"],
        "product_name": product.get("name", ""),
        "category_id": product.get("category_id"),
        "category_name": (category or {}).get("name") or "Sem categoria",
        "category_icon": (category or {}).get("icon"),
        "sale_price": price,
        "site_price": _site_price(product),
        "site_price_set": product.get("site_price") not in (None, ""),
        "site_side": side,
        "cost": cost,
        "has_cost": cost is not None,
        "cost_source": origin["cost_source"],
        "manual_cost": float(product.get("cost", 0) or 0),
        "own_stock_cost": float((own_stock or {}).get("unit_cost", 0) or 0) if own_stock else None,
        "incomplete_ingredients": origin["incomplete_ingredients"],
        # Salão (sem taxa): mantidos para quem lê o formato antigo (aba Cardápio).
        "profit": channels["salao"]["profit"],
        "margin": channels["salao"]["margin"],
        "channels": channels,
        "has_recipe": has_recipe,
        "recipe_id": (recipe or {}).get("id"),
        "ingredients_detail": (detail or {}).get("ingredients_detail", []) if has_recipe else [],
    }


@api_router.get("/products/{product_id}/cmv")
async def get_product_cmv(product_id: str, current_user: dict = Depends(get_current_user)):
    product = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not product:
        raise HTTPException(status_code=404, detail="Produto não encontrado")
    recipe = await db.recipes.find_one({"product_id": product_id}, {"_id": 0})
    detail = await _compute_recipe_cost(recipe) if recipe else None
    own_stock = await db.stock.find_one({"product_id": product_id, **NOT_DELETED}, {"_id": 0})
    category = await db.categories.find_one({"id": product.get("category_id")}, {"_id": 0})
    side = None
    side_product = await _site_side(product)
    if side_product:
        s_recipe = await db.recipes.find_one({"product_id": side_product["id"]}, {"_id": 0})
        s_detail = await _compute_recipe_cost(s_recipe) if s_recipe else None
        s_stock = await db.stock.find_one({"product_id": side_product["id"], **NOT_DELETED}, {"_id": 0})
        side = {"name": side_product.get("name", ""),
                "cost": cmv.product_cost(side_product, s_recipe, s_detail, s_stock)["cost"]}
    return _cmv_row(product, recipe, detail, own_stock, await _platform_fee_pcts(), category, side)


@api_router.get("/cmv/report")
async def cmv_report(current_user: dict = Depends(get_current_user)):
    """CMV de todos os produtos do cardápio (excluídos ficam de fora).

    Custo: receita > item de estoque próprio > custo manual (cmv.product_cost).
    Margem por canal: preço - taxa da plataforma (Financeiro) - custo; sem 10%.
    Produto sem custo vem com cost=None, profit/margin None: não entra em médias.
    """
    products = await db.products.find(NOT_DELETED, {"_id": 0}).to_list(1000)
    recipes = await db.recipes.find({}, {"_id": 0}).to_list(1000)
    recipe_map = {r["product_id"]: r for r in recipes}
    stock_items = await db.stock.find({}, {"_id": 0}).to_list(None)
    stock_by_id = {s["id"]: s for s in stock_items}
    names = await _stock_names(stock_items)
    own_stock = {s["product_id"]: s for s in stock_items if s.get("product_id") and not s.get("deleted")}
    categories = {c["id"]: c for c in await db.categories.find({}, {"_id": 0}).to_list(None)}
    fee_pcts = await _platform_fee_pcts()
    details = {}
    for p in products:
        recipe = recipe_map.get(p["id"])
        details[p["id"]] = await _compute_recipe_cost(recipe, stock_by_id, names) if recipe else None
    by_id = {p["id"]: p for p in products}

    def side_of(p):
        sp = by_id.get(p.get("site_side_product_id") or "")
        if not sp:
            return None
        origin = cmv.product_cost(sp, recipe_map.get(sp["id"]), details.get(sp["id"]), own_stock.get(sp["id"]))
        return {"name": sp.get("name", ""), "cost": origin["cost"]}

    rows = []
    for p in products:
        rows.append(_cmv_row(p, recipe_map.get(p["id"]), details[p["id"]], own_stock.get(p["id"]), fee_pcts,
                             categories.get(p.get("category_id")), side_of(p)))
    return rows

# ==================== PRODUCTION ROUTES ====================
# Reaproveita: stock (item produzido recebe quantity++), recipes (CMV), products (catalogo)
# Nova collection: productions (registro auditavel de cada producao)
#
# Fluxo:
#   1. Selecione o stock_item de SAIDA (o produto que sera produzido, ex: "Hamburguer 100g")
#   2. Liste os ingredientes consumidos (stock_item_id + quantidade)
#   3. Sistema valida saldo, baixa ingredientes, soma quantidade ao item produzido,
#      recalcula unit_cost (custo medio ponderado) e registra a producao.
@api_router.post("/productions")
async def create_production(data: dict, current_user: dict = Depends(get_current_user)):
    # Modo 1 (NOVO): produzir via fórmula -> production_recipe_id + batches
    recipe_id = data.get("production_recipe_id")
    batches = float(data.get("batches", 0) or 0)
    if recipe_id and batches > 0:
        recipe = await db.production_recipes.find_one({"id": recipe_id}, {"_id": 0})
        if not recipe:
            raise HTTPException(status_code=404, detail="Receita de produção não encontrada")
        produced_id = recipe["produced_stock_item_id"]
        yield_qty = float(recipe.get("yield_quantity", 1) or 1)
        quantity = yield_qty * batches
        consumed = [
            {"stock_item_id": ing["stock_item_id"], "quantity": float(ing.get("quantity", 0) or 0) * batches}
            for ing in recipe.get("ingredients", [])
        ]
        notes = data.get("notes", "") or f"Produção via fórmula (×{batches} lote{'s' if batches != 1 else ''})"
    else:
        # Modo 2 (legado): payload direto com ingredients
        produced_id = data.get("produced_stock_item_id")
        quantity = float(data.get("quantity", 0) or 0)
        consumed = data.get("ingredients", [])
        notes = data.get("notes", "")

    if not produced_id or quantity <= 0:
        raise HTTPException(status_code=400, detail="produced_stock_item_id e quantity > 0 sao obrigatorios")
    if not consumed:
        raise HTTPException(status_code=400, detail="Informe pelo menos um ingrediente consumido")

    produced_stock = await db.stock.find_one({"id": produced_id}, {"_id": 0})
    if not produced_stock:
        raise HTTPException(status_code=404, detail="Item de estoque (saida) nao encontrado")

    # Valida e calcula custo total dos ingredientes consumidos
    total_cost = 0.0
    shortages = []
    detail = []
    for ing in consumed:
        sid = ing.get("stock_item_id")
        qty = float(ing.get("quantity", 0) or 0)
        if not sid or qty <= 0:
            continue
        stock = await db.stock.find_one({"id": sid}, {"_id": 0})
        if not stock:
            shortages.append(f"ingrediente desconhecido (id {sid})")
            continue
        # Nome: prioriza stock.name (materia-prima), senao busca em products
        name = stock.get("name") or ""
        if not name and stock.get("product_id"):
            prod = await db.products.find_one({"id": stock.get("product_id")}, {"_id": 0})
            name = prod["name"] if prod else sid
        if not name:
            name = sid
        available = float(stock.get("quantity", 0) or 0)
        unit_cost = float(stock.get("unit_cost", 0) or 0)
        if available < qty:
            shortages.append(f"{name}: solicitado {qty}, disponivel {available}")
            continue
        line_cost = qty * unit_cost
        total_cost += line_cost
        detail.append({
            "stock_item_id": sid,
            "name": name,
            "quantity": qty,
            "unit_cost": unit_cost,
            "line_cost": round(line_cost, 2),
        })

    if shortages:
        raise HTTPException(status_code=400, detail="Estoque insuficiente: " + "; ".join(shortages))

    # Baixa ingredientes
    now_iso = datetime.now(timezone.utc).isoformat()
    for d in detail:
        await db.stock.update_one(
            {"id": d["stock_item_id"]},
            {"$inc": {"quantity": -d["quantity"]}, "$set": {"last_updated": now_iso}}
        )

    # Atualiza estoque do item produzido (quantidade + custo medio ponderado)
    old_qty = float(produced_stock.get("quantity", 0) or 0)
    old_cost = float(produced_stock.get("unit_cost", 0) or 0)
    new_qty = old_qty + quantity
    new_unit_cost = round(total_cost / quantity, 4) if quantity > 0 else 0
    weighted = round(((old_qty * old_cost) + total_cost) / new_qty, 4) if new_qty > 0 else new_unit_cost
    await db.stock.update_one(
        {"id": produced_id},
        {"$set": {"quantity": new_qty, "unit_cost": weighted, "last_updated": now_iso}}
    )

    # Nome do produto produzido (para exibicao)
    # Nome do produto produzido: prioriza stock.name (materia-prima/semi-acabado independente)
    produced_name = produced_stock.get("name") or ""
    if not produced_name and produced_stock.get("product_id"):
        produced_product = await db.products.find_one({"id": produced_stock.get("product_id")}, {"_id": 0})
        produced_name = produced_product["name"] if produced_product else produced_stock.get("product_id", "")
    if not produced_name:
        produced_name = produced_id

    production = {
        "id": str(uuid.uuid4()),
        "produced_stock_item_id": produced_id,
        "produced_product_id": produced_stock.get("product_id"),
        "produced_product_name": produced_name,
        "quantity": quantity,
        "ingredients_consumed": detail,
        "total_cost": round(total_cost, 2),
        "unit_cost": new_unit_cost,
        "weighted_unit_cost": weighted,
        "notes": notes,
        "user_id": current_user.get("id"),
        "user_name": current_user.get("name", ""),
        "created_at": now_iso,
    }
    await db.productions.insert_one(production)
    production.pop("_id", None)

    # Emite atualizacao de estoque em tempo real
    stock_list = await db.stock.find(NOT_DELETED, {"_id": 0}).to_list(500)
    await emit_admins('stock_updated', stock_list)

    logger.info(f"[PRODUCTION] {current_user.get('name','-')} produziu {quantity}x {produced_name} (custo R$ {total_cost:.2f})")
    return production

@api_router.get("/productions")
async def list_productions(current_user: dict = Depends(get_current_user)):
    productions = await db.productions.find({}, {"_id": 0}).sort("created_at", -1).to_list(500)
    return productions

@api_router.get("/productions/dashboard")
async def production_dashboard(current_user: dict = Depends(get_current_user)):
    """Resumo: produzido x vendido x estoque restante x custo total."""
    productions = await db.productions.find({}, {"_id": 0}).to_list(2000)
    # Agrega producao por stock_item_id
    produced_map = {}  # stock_item_id -> {qty, cost, name}
    for p in productions:
        sid = p.get("produced_stock_item_id")
        if not sid:
            continue
        agg = produced_map.setdefault(sid, {"qty": 0, "cost": 0, "name": p.get("produced_product_name", "")})
        agg["qty"] += float(p.get("quantity", 0) or 0)
        agg["cost"] += float(p.get("total_cost", 0) or 0)

    # Estoque atual + consumo via pedidos delivered (apenas items que tem receita usando esses stock_items)
    stock_items = await db.stock.find({}, {"_id": 0}).to_list(1000)
    stock_by_id = {s["id"]: s for s in stock_items}

    # Consumo: percorre pedidos entregues (delivered) e somatoria receitas
    recipes = await db.recipes.find({}, {"_id": 0}).to_list(1000)
    recipe_by_product = {r["product_id"]: r for r in recipes}
    consumption = {}  # stock_item_id -> qty consumida
    orders = await db.orders.find({"items.status": "delivered"}, {"_id": 0}).to_list(5000)
    for o in orders:
        for it in o.get("items", []):
            if it.get("status") != "delivered":
                continue
            recipe = recipe_by_product.get(it.get("product_id"))
            if not recipe:
                continue
            sold_qty = float(it.get("quantity", 0) or 0)
            for ing in recipe.get("ingredients", []):
                sid = ing.get("stock_item_id")
                qty = float(ing.get("quantity", 0) or 0) * sold_qty
                if sid:
                    consumption[sid] = consumption.get(sid, 0) + qty

    rows = []
    total_produced_cost = 0
    for sid, agg in produced_map.items():
        s = stock_by_id.get(sid, {})
        consumed = consumption.get(sid, 0)
        current = float(s.get("quantity", 0) or 0)
        total_produced_cost += agg["cost"]
        rows.append({
            "stock_item_id": sid,
            "name": agg["name"] or s.get("product_id", sid),
            "produced": round(agg["qty"], 2),
            "consumed": round(consumed, 2),
            "current_stock": round(current, 2),
            "total_cost": round(agg["cost"], 2),
            "unit_cost": float(s.get("unit_cost", 0) or 0),
        })

    return {
        "rows": rows,
        "total_productions": len(productions),
        "total_produced_cost": round(total_produced_cost, 2),
    }

# ==================== PRODUCTION RECIPES CRUD ====================
@api_router.get("/production-recipes")
async def list_production_recipes(current_user: dict = Depends(get_current_user)):
    recipes = await db.production_recipes.find({}, {"_id": 0}).to_list(500)
    return recipes

@api_router.get("/production-recipes/by-stock/{stock_id}")
async def get_production_recipe_by_stock(stock_id: str, current_user: dict = Depends(get_current_user)):
    recipe = await db.production_recipes.find_one({"produced_stock_item_id": stock_id}, {"_id": 0})
    if not recipe:
        raise HTTPException(status_code=404, detail="Receita de produção não encontrada")
    return recipe

@api_router.get("/production-recipes/{recipe_id}")
async def get_production_recipe(recipe_id: str, current_user: dict = Depends(get_current_user)):
    recipe = await db.production_recipes.find_one({"id": recipe_id}, {"_id": 0})
    if not recipe:
        raise HTTPException(status_code=404, detail="Receita não encontrada")
    return recipe

@api_router.post("/production-recipes")
async def create_production_recipe(data: dict, current_user: dict = Depends(get_current_user)):
    produced_id = data.get("produced_stock_item_id")
    if not produced_id:
        raise HTTPException(status_code=400, detail="produced_stock_item_id é obrigatório")
    if not data.get("ingredients"):
        raise HTTPException(status_code=400, detail="Adicione ao menos um ingrediente")
    existing = await db.production_recipes.find_one({"produced_stock_item_id": produced_id})
    if existing:
        raise HTTPException(status_code=400, detail="Já existe receita de produção para este item. Use PUT.")
    produced_stock = await db.stock.find_one({"id": produced_id}, {"_id": 0})
    produced_name = (produced_stock or {}).get("name", "")
    if not produced_name and produced_stock and produced_stock.get("product_id"):
        prod = await db.products.find_one({"id": produced_stock["product_id"]}, {"_id": 0})
        produced_name = prod["name"] if prod else ""
    now_iso = datetime.now(timezone.utc).isoformat()
    recipe = {
        "id": str(uuid.uuid4()),
        "produced_stock_item_id": produced_id,
        "produced_name": produced_name or produced_id,
        "yield_quantity": float(data.get("yield_quantity", 1) or 1),
        "ingredients": data.get("ingredients", []),
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    await db.production_recipes.insert_one(recipe)
    recipe.pop("_id", None)
    return recipe

@api_router.put("/production-recipes/{recipe_id}")
async def update_production_recipe(recipe_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    update = {
        "yield_quantity": float(data.get("yield_quantity", 1) or 1),
        "ingredients": data.get("ingredients", []),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    result = await db.production_recipes.update_one({"id": recipe_id}, {"$set": update})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Receita não encontrada")
    return await db.production_recipes.find_one({"id": recipe_id}, {"_id": 0})

@api_router.delete("/production-recipes/{recipe_id}")
async def delete_production_recipe(recipe_id: str, current_user: dict = Depends(get_current_user)):
    result = await db.production_recipes.delete_one({"id": recipe_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Receita não encontrada")
    return {"message": "Receita excluída"}

# ==================== RESERVAS (reservations.py) ====================
# Equipe: admin, caixa e garçom criam, editam e marcam "Chegou". Aprovar,
# recusar, cancelar e "Não compareceu" só admin e caixa. Conflito de mesa e
# falta de lugar no ambiente dão 409; admin e caixa podem forçar informando um
# motivo, que vai para o `history`. Nada é apagado.
# Página pública (/api/public/reservas): só cria pedido PENDENTE e não devolve
# nenhuma reserva, mesa, contagem ou ocupação, nem nas mensagens de erro.
MAX_FORCE_REASON = reservations.MAX_REASON
PUBLIC_RESERVATION_LIMIT = 5             # pedidos por IP
PUBLIC_RESERVATION_LIMIT_SECONDS = 3600  # por hora
PUBLIC_MAX_PENDING_PER_PHONE = 2
FORM_MIN_SECONDS = 4
FORM_MAX_SECONDS = 2 * 3600
PRIVACY_POLICY_VERSION = "2026-12-rascunho-5"


def _reservation_or_400(data: dict) -> dict:
    try:
        return reservations.normalize(data)
    except reservations.ReservationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _reservation_event(action: str, user: Optional[dict], **extra) -> dict:
    user = user or {}
    return {"action": action, "at": datetime.now(timezone.utc).isoformat(),
            "by_id": user.get("id"), "by_name": user.get("name") or "Página de reservas", **extra}


async def _store_hours() -> dict:
    """Horário único da loja (store_hours.py). Sem o documento novo, vem das reservas."""
    store_doc = await db.settings.find_one({"_id": "store_hours"}, {"_id": 0})
    res_doc = None if store_doc else await db.settings.find_one({"_id": "reservations"}, {"_id": 0})
    return store_hours.from_docs(store_doc, res_doc)


async def _save_store_hours(hours: dict, user_name: Optional[str]) -> None:
    """Grava o horário e o espelha nas reservas (a versão anterior lê de lá: rollback seguro)."""
    stamp = {"updated_at": datetime.now(timezone.utc).isoformat(), "updated_by_name": user_name}
    await db.settings.update_one({"_id": "store_hours"}, {"$set": {**hours, **stamp}}, upsert=True)
    await db.settings.update_one({"_id": "reservations"}, {"$set": dict(hours)}, upsert=True)


async def _reservation_settings() -> dict:
    doc = await db.settings.find_one({"_id": "reservations"}, {"_id": 0})
    settings = reservations.settings_from_doc(doc)
    settings.update(await _store_hours())
    return settings


async def _reservation_table_or_400(table_id: Optional[str]) -> Optional[dict]:
    if not table_id:
        return None
    table = await db.tables.find_one({"id": table_id}, {"_id": 0})
    if not table:
        raise HTTPException(status_code=400, detail="Mesa não encontrada")
    return table


def _reason(data: dict, key: str = "force_reason") -> str:
    reason = data.get(key)
    if reason is None:
        return ""
    if not isinstance(reason, str):
        raise HTTPException(status_code=400, detail="Motivo inválido")
    reason = " ".join(reason.split())
    if len(reason) > MAX_FORCE_REASON:
        raise HTTPException(status_code=400, detail=f"Motivo muito longo (máximo {MAX_FORCE_REASON} caracteres)")
    return reason


async def _reservations_near(day_iso: str, extra: Optional[dict] = None) -> list:
    return await db.reservations.find({
        "date": {"$in": reservations.neighbor_days(day_iso)}, **(extra or {}),
    }, {"_id": 0}).to_list(None)


async def _check_reservation(fields: dict, table: Optional[dict], user: dict, reason: str, settings: dict,
                             ignore_id: Optional[str] = None) -> list:
    """Conflito de mesa e capacidade do ambiente. Devolve os eventos de "forçado"
    para o history, ou levanta 409 (sem motivo) / 403 (garçom tentando forçar)."""
    near = await _reservations_near(fields["date"])
    window = settings["conflict_window_minutes"]
    found = reservations.conflicts(fields, near, window, ignore_id=ignore_id)
    full = reservations.capacity_problem(fields, near, settings, ignore_id=ignore_id)
    if not found and not full:
        return []
    can_force = permissoes.tem(user, "caixa")  # quem gere reservas: caixa e gerente
    if reason:
        if not can_force:
            raise HTTPException(status_code=403, detail="Só admin e caixa podem forçar uma reserva com conflito")
        events = []
        if found:
            events.append(_reservation_event("forced_conflict", user, reason=reason,
                                             conflict_ids=[r["id"] for r in found]))
        if full:
            events.append(_reservation_event("forced_capacity", user, reason=reason, area=fields["area"]))
        return events
    messages = []
    if found:
        messages.append(reservations.conflict_message(found, (table or {}).get("number")))
    if full:
        messages.append(full)
    raise HTTPException(status_code=409, detail={
        "message": " ".join(messages),
        "can_force": can_force,
        "window_minutes": window,
        "conflicts": [{"id": r["id"], "date": r["date"], "time": r["time"],
                       "customer_name": r.get("customer_name")} for r in found],
        "capacity": bool(full),
    })


def _reservation_view(res: dict, tables_by_id: dict, settings: dict) -> dict:
    table = tables_by_id.get(res.get("table_id")) or {}
    night = reservations.night_of(res, settings)
    return {**res, "table_number": table.get("number"),
            "status_label": reservations.STATUS_LABELS.get(res.get("status"), res.get("status")),
            "area_label": reservations.AREA_LABELS.get(res.get("area")),
            "night": night, "after_midnight": night != res.get("date")}


async def _tables_by_id() -> dict:
    tables = await db.tables.find({}, {"_id": 0, "id": 1, "number": 1, "area": 1, "capacity": 1}).to_list(None)
    return {t["id"]: t for t in tables}


async def _one_reservation_view(res_id: str) -> dict:
    res = await db.reservations.find_one({"id": res_id}, {"_id": 0})
    return _reservation_view(res, await _tables_by_id(), await _reservation_settings())


async def _emit_reservations_changed():
    # Sem dados pessoais: as telas só recarregam a lista.
    await emit_staff("reservations_updated", {})


def _reservation_day_or_400(value: str):
    try:
        return reservations.parse_day(value)
    except reservations.ReservationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@api_router.get("/reservations/settings")
async def get_reservation_settings(current_user: dict = Depends(get_current_user)):
    settings = await _reservation_settings()
    return {**settings, "default_window_minutes": reservations.DEFAULT_WINDOW_MINUTES,
            "min_window_minutes": reservations.MIN_WINDOW_MINUTES,
            "max_window_minutes": reservations.MAX_WINDOW_MINUTES,
            "areas": [{"key": a, "label": reservations.AREA_LABELS[a]} for a in reservations.AREAS]}


@api_router.put("/reservations/settings")
async def save_reservation_settings(data: dict, current_user: dict = Depends(get_current_user)):
    """Admin: horário, datas fechadas, tolerância, capacidades, janela e reservas online.
    Campos não enviados ficam como estão."""
    try:
        settings = reservations.normalize_settings(data, await _reservation_settings())
    except reservations.ReservationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await db.settings.update_one({"_id": "reservations"}, {"$set": {
        **settings, "updated_at": datetime.now(timezone.utc).isoformat(),
        "updated_by_name": current_user.get("name")}}, upsert=True)
    if "schedule" in data or "closed_dates" in data:
        # Telas antigas ainda mandam o horário por aqui: vale para a loja toda.
        await _save_store_hours({"schedule": settings["schedule"], "closed_dates": settings["closed_dates"]},
                                current_user.get("name"))
    return settings


@api_router.get("/reservations/upcoming")
async def upcoming_reservations(hours: int = 2, current_user: dict = Depends(get_current_user)):
    """Reservas confirmadas com mesa nas próximas `hours` horas (aviso na tela de Mesas).
    Inclui as atrasadas dentro da tolerância, que ainda podem chegar."""
    if not 1 <= hours <= 12:
        raise HTTPException(status_code=400, detail="Horas inválidas (de 1 a 12)")
    settings = await _reservation_settings()
    now = reservations.now_local()
    since, until = now - timedelta(minutes=settings["tolerance_minutes"]), now + timedelta(hours=hours)
    days = sorted({since.date().isoformat(), now.date().isoformat(), until.date().isoformat()})
    found = await db.reservations.find({
        "date": {"$in": days}, "status": "confirmed", "table_id": {"$ne": None},
    }, {"_id": 0}).to_list(None)
    found = [r for r in found if since <= reservations.starts_at(r) <= until]
    found.sort(key=reservations.starts_at)
    keep = ("id", "table_id", "date", "time", "people", "customer_name")
    return [{k: r.get(k) for k in keep} for r in found]


@api_router.get("/reservations/occupancy")
async def reservation_occupancy(date: Optional[str] = None, current_user: dict = Depends(get_current_user)):
    """Só a EQUIPE: pessoas por ambiente em cada horário da noite (ex.: Área externa 20h: 14 de 20)."""
    night = _reservation_day_or_400(date) if date else reservations.now_local().date()
    settings = await _reservation_settings()
    near = await _reservations_near((night + timedelta(days=1)).isoformat())
    return {"date": night.isoformat(), "window_minutes": settings["conflict_window_minutes"],
            "areas": reservations.occupancy(near, settings, night)}


@api_router.get("/reservations")
async def list_reservations(date: Optional[str] = None, status: Optional[str] = None,
                            current_user: dict = Depends(get_current_user)):
    """Reservas da NOITE de operação `date` (sem data: hoje), com a madrugada junto.
    `status=pending` sem data: todos os pedidos pendentes, de qualquer dia."""
    if status is not None and status not in reservations.STATUSES:
        raise HTTPException(status_code=400, detail="Status inválido")
    settings = await _reservation_settings()
    if status == "pending" and not date:
        found = await db.reservations.find({"status": "pending"}, {"_id": 0}).to_list(None)
    else:
        night = _reservation_day_or_400(date) if date else reservations.now_local().date()
        found = await db.reservations.find(
            {"date": {"$in": [night.isoformat(), (night + timedelta(days=1)).isoformat()]}},
            {"_id": 0}).to_list(None)
        found = [r for r in found if reservations.night_of(r, settings) == night.isoformat()]
        if status:
            found = [r for r in found if r.get("status") == status]
    found.sort(key=lambda r: (reservations.starts_at(r), r.get("created_at") or ""))
    tables_by_id = await _tables_by_id()
    return [_reservation_view(r, tables_by_id, settings) for r in found]


@api_router.post("/reservations", status_code=201)
async def create_reservation(data: dict, current_user: dict = Depends(get_current_user)):
    fields = _reservation_or_400(data)
    if fields["date"] < reservations.now_local().date().isoformat():
        raise HTTPException(status_code=400, detail="Não dá para reservar numa data que já passou")
    table = await _reservation_table_or_400(fields["table_id"])
    settings = await _reservation_settings()
    forced = await _check_reservation(fields, table, current_user, _reason(data), settings)
    now_iso = datetime.now(timezone.utc).isoformat()
    res = {
        "id": str(uuid.uuid4()), **fields, "status": "confirmed", "origin": "interna",
        "created_at": now_iso, "created_by_id": current_user.get("id"), "created_by_name": current_user.get("name"),
        "updated_at": now_iso, "updated_by_id": current_user.get("id"), "updated_by_name": current_user.get("name"),
        "history": [_reservation_event("created", current_user), *forced],
    }
    await db.reservations.insert_one(dict(res))
    await _emit_reservations_changed()
    return _reservation_view(res, await _tables_by_id(), settings)


@api_router.put("/reservations/{reservation_id}")
async def update_reservation(reservation_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    existing = await db.reservations.find_one({"id": reservation_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Reserva não encontrada")
    if existing.get("status") not in ("pending", "confirmed"):
        raise HTTPException(status_code=409, detail="Só reserva pendente ou confirmada pode ser editada")
    fields = _reservation_or_400(data)
    if fields["date"] != existing.get("date") and fields["date"] < reservations.now_local().date().isoformat():
        raise HTTPException(status_code=400, detail="Não dá para mover a reserva para uma data que já passou")
    if existing["status"] == "pending" and fields["table_id"]:
        raise HTTPException(status_code=400, detail="A mesa é escolhida ao aprovar o pedido de reserva")
    table = await _reservation_table_or_400(fields["table_id"])
    settings = await _reservation_settings()
    forced = await _check_reservation(fields, table, current_user, _reason(data), settings,
                                      ignore_id=reservation_id)
    changed = sorted(k for k, v in fields.items() if existing.get(k) != v)
    events = [_reservation_event("edited", current_user, fields=changed,
                                 before={k: existing.get(k) for k in changed}), *forced]
    result = await db.reservations.update_one({"id": reservation_id, "status": existing["status"]}, {
        "$set": {**fields, "updated_at": events[0]["at"], "updated_by_id": current_user.get("id"),
                 "updated_by_name": current_user.get("name")},
        "$push": {"history": {"$each": events}},
    })
    if result.matched_count == 0:
        raise HTTPException(status_code=409, detail="A reserva mudou de status; recarregue a lista")
    await _emit_reservations_changed()
    return await _one_reservation_view(reservation_id)


@api_router.patch("/reservations/{reservation_id}/status")
async def set_reservation_status(reservation_id: str, data: dict,
                                 current_user: dict = Depends(get_current_user)):
    """Aprovar (confirmed, com mesa), recusar (rejected, com motivo), Chegou (abre a mesa),
    Cancelada ou Não compareceu. Cada um só a partir do status certo (TRANSITIONS)."""
    new_status = data.get("status")
    if new_status not in reservations.TRANSITIONS:
        raise HTTPException(status_code=400,
                            detail="Status inválido (use confirmed, rejected, arrived, cancelled ou no_show)")
    if new_status != "arrived" and not permissoes.tem(current_user, "caixa"):
        raise HTTPException(status_code=403,
                            detail="Só admin e caixa podem aprovar, recusar, cancelar ou marcar 'Não compareceu'")
    note = data.get("note")
    if note is not None and (not isinstance(note, str) or len(note) > MAX_FORCE_REASON):
        raise HTTPException(status_code=400, detail="Observação inválida")
    existing = await db.reservations.find_one({"id": reservation_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Reserva não encontrada")
    allowed_from = reservations.TRANSITIONS[new_status]
    if existing.get("status") not in allowed_from:
        label = reservations.STATUS_LABELS.get(existing.get("status"), existing.get("status"))
        raise HTTPException(status_code=409, detail=f"A reserva está como '{label}'")

    extra_set, events = {}, []
    note_clean = " ".join(note.split()) if note else ""
    if new_status == "rejected":
        if not note_clean:
            raise HTTPException(status_code=400, detail="Informe o motivo da recusa")
    if new_status == "confirmed":
        # Aprovar o pedido: a equipe escolhe a mesa; conflito e capacidade valem aqui.
        table_id = data.get("table_id")
        if not isinstance(table_id, str) or not table_id.strip():
            raise HTTPException(status_code=400, detail="Escolha a mesa para aprovar a reserva")
        table = await _reservation_table_or_400(table_id.strip())
        candidate = {**existing, "table_id": table["id"]}
        settings = await _reservation_settings()
        events += await _check_reservation(candidate, table, current_user, _reason(data), settings,
                                           ignore_id=reservation_id)
        extra_set["table_id"] = table["id"]

    table = None
    table_had_open_order = False
    if new_status == "arrived" and existing.get("table_id"):
        table = await db.tables.find_one({"id": existing["table_id"]}, {"_id": 0})
        if table:
            table_had_open_order = bool(await db.orders.find_one(
                {"table_id": table["id"], "is_closed": False}, {"_id": 0, "id": 1}))

    event = _reservation_event(new_status, current_user, **({"note": note_clean} if note_clean else {}),
                               **({"table_id": extra_set["table_id"]} if "table_id" in extra_set else {}))
    events.insert(0, event)
    result = await db.reservations.update_one({"id": reservation_id, "status": existing["status"]}, {
        "$set": {"status": new_status, **extra_set, "updated_at": event["at"],
                 "updated_by_id": current_user.get("id"), "updated_by_name": current_user.get("name")},
        "$push": {"history": {"$each": events}},
    })
    if result.matched_count == 0:
        raise HTTPException(status_code=409, detail="A reserva mudou de status; recarregue a lista")

    # "Chegou" abre a mesa escolhida. Se ela já tem comanda aberta, fica como está.
    if table and not table_had_open_order:
        await db.tables.update_one({"id": table["id"]}, {"$set": {"status": TableStatus.OCCUPIED.value}})
        table["status"] = TableStatus.OCCUPIED.value
        await emit_staff("tables_updated", await get_tables())
    await _emit_reservations_changed()
    view = await _one_reservation_view(reservation_id)
    await reservations_notify.on_status_change(view, existing["status"], new_status)
    return {**view, "table": table, "table_had_open_order": table_had_open_order}


# ---------- Página pública /reservar ----------
def _client_ip(request: HTTPConnection) -> str:
    """O Render acrescenta o IP real no FIM do X-Forwarded-For; o começo pode ser forjado."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        last = forwarded.split(",")[-1].strip()
        if last:
            return last
    return request.client.host if request.client else "desconhecido"


def _ip_hash(ip: str) -> str:
    # Só o hash (com a SECRET_KEY) vai para o banco, e some em 1 h.
    return hashlib.sha256(f"{SECRET_KEY}:{ip}".encode()).hexdigest()[:32]


async def _rate_limited(bucket: str, ip: str, limit: int, seconds: int) -> bool:
    now = datetime.now(timezone.utc)
    window_start = int(now.timestamp()) // seconds * seconds
    key = f"{bucket}:{_ip_hash(ip)}:{window_start}"
    doc = await db.public_rate_limits.find_one_and_update(
        {"_id": key},
        {"$inc": {"count": 1},
         "$setOnInsert": {"expires_at": datetime.fromtimestamp(window_start + seconds, timezone.utc)}},
        upsert=True, return_document=True)
    return int((doc or {}).get("count") or 0) > limit


def _whatsapp_digits(value) -> str:
    """WhatsApp da loja: só dígitos, com DDD (10 a 13). Vazio apaga. Sem o 55, acrescenta."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return ""
    digits = re.sub(r"\D", "", str(value))
    if not 10 <= len(digits) <= 13:
        raise HTTPException(status_code=400, detail="WhatsApp da loja: coloque o DDD e o número, ex.: (16) 99999-9999.")
    return "55" + digits if len(digits) <= 11 else digits


async def _store_whatsapp() -> Optional[str]:
    """Número da loja salvo nas configurações públicas (nunca um número do código)."""
    config = await db.settings.find_one({"_id": "public_config"}, {"_id": 0, "whatsapp": 1})
    digits = re.sub(r"\D", "", str((config or {}).get("whatsapp") or ""))
    if not 10 <= len(digits) <= 13:
        return None
    return "55" + digits if len(digits) <= 11 else digits


@api_router.get("/public/reservas/config")
async def public_reservation_config():
    """Só configuração: dias e horários abertos, tolerância, ambientes e WhatsApp da loja.
    Nenhuma reserva, mesa, contagem, capacidade ou ocupação."""
    settings = await _reservation_settings()
    now = reservations.now_local()
    calendar = reservations.public_calendar(settings, now)
    return {
        "enabled": bool(calendar),
        "message": None if calendar else reservations.PUBLIC_UNAVAILABLE,
        "tolerance_minutes": settings["tolerance_minutes"],
        "max_people": settings["online_max_people"],
        "areas": [{"key": a, "label": reservations.AREA_LABELS[a]} for a in reservations.AREAS],
        "days": calendar,
        "whatsapp": await _store_whatsapp(),
        "privacy_policy_version": PRIVACY_POLICY_VERSION,
        "form_token": reservations.make_form_token(SECRET_KEY, now),
    }


@api_router.post("/public/reservas", status_code=201)
async def public_create_reservation(data: dict, request: Request):
    """Cria só um pedido PENDENTE. A resposta não traz id nem nenhum dado do Gestor."""
    ok = {"ok": True}
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Dados inválidos")
    if await _rate_limited("reserva", _client_ip(request), PUBLIC_RESERVATION_LIMIT, PUBLIC_RESERVATION_LIMIT_SECONDS):
        raise HTTPException(status_code=429, detail="Muitas tentativas. Tente de novo mais tarde ou fale com a gente pelo WhatsApp.")
    # Campo isca: gente não vê nem preenche. Robô recebe "sucesso" e nada é gravado.
    if data.get("website"):
        logger.info("[RESERVA PÚBLICA] campo isca preenchido: ignorado")
        return ok
    now = reservations.now_local()
    age = reservations.form_token_age(SECRET_KEY, data.get("form_token"), now)
    if age is None or age > FORM_MAX_SECONDS:
        raise HTTPException(status_code=400, detail="O formulário expirou. Recarregue a página e tente de novo.")
    if age < FORM_MIN_SECONDS:
        raise HTTPException(status_code=400, detail="Confira os dados e toque em Reservar de novo.")
    settings = await _reservation_settings()
    try:
        fields = reservations.normalize_public(data, settings, now)
    except reservations.ReservationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    pending_same_phone = await db.reservations.count_documents(
        {"customer_phone": fields["customer_phone"], "status": "pending"})
    if pending_same_phone >= PUBLIC_MAX_PENDING_PER_PHONE:
        raise HTTPException(status_code=429, detail="Já recebemos pedidos de reserva deste telefone. "
                                                    "Aguarde nossa confirmação pelo WhatsApp.")
    near = await _reservations_near(fields["date"])
    full = reservations.capacity_problem(fields, near, settings)
    if full:
        raise HTTPException(status_code=409, detail=full)  # sem números
    now_iso = datetime.now(timezone.utc).isoformat()
    res = {
        "id": str(uuid.uuid4()), **fields, "status": "pending", "origin": "online",
        "consent": {"at": now_iso, "policy_version": PRIVACY_POLICY_VERSION},
        "created_at": now_iso, "created_by_id": None, "created_by_name": "Página de reservas",
        "updated_at": now_iso, "updated_by_id": None, "updated_by_name": "Página de reservas",
        "history": [_reservation_event("requested", None)],
    }
    await db.reservations.insert_one(dict(res))
    await _emit_reservations_changed()
    await reservations_notify.on_new_pending(res)
    return ok


# ==================== PROMOÇÕES (promotions.py) ====================
# Só admin cria, edita, liga e desliga. Nada é apagado: cada mudança vai para o
# `history` da promoção, e os itens já lançados guardam a promoção que tiveram.

def _promotion_view(promo: dict, moment: datetime) -> dict:
    return {**promo, "status": promotions.status(promo, moment),
            "applies_now": promotions.applies_at(promo, moment),
            "schedule_label": promotions.describe_schedule(promo)}


def _promotion_or_400(data: dict) -> dict:
    try:
        return promotions.normalize(data)
    except promotions.PromotionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@api_router.get("/promotions")
async def list_promotions(current_user: dict = Depends(get_current_user)):
    moment = promotions.now_local()
    promos = await db.promotions.find({}, {"_id": 0}).to_list(None)
    promos.sort(key=lambda p: p.get("created_at") or "", reverse=True)
    return [_promotion_view(p, moment) for p in promos]


@api_router.get("/promotions/active")
async def active_promotions(channel: str = "salao", current_user: dict = Depends(get_current_user)):
    """Promoções valendo AGORA no canal (para a tela de lançamento mostrar o preço)."""
    if channel not in promotions.CHANNELS:
        raise HTTPException(status_code=400, detail="Canal inválido")
    moment = promotions.now_local()
    promos = await db.promotions.find({"is_active": True}, {"_id": 0}).to_list(None)
    keep = ("id", "name", "discount_type", "discount_value", "category_ids", "product_ids", "channels")
    return [{k: p.get(k) for k in keep} for p in promos
            if channel in (p.get("channels") or []) and promotions.applies_at(p, moment)]


@api_router.post("/promotions", status_code=201)
async def create_promotion(data: dict, current_user: dict = Depends(get_current_user)):
    fields = _promotion_or_400(data)
    now_iso = datetime.now(timezone.utc).isoformat()
    promo = {
        "id": str(uuid.uuid4()), **fields,
        "is_active": data.get("is_active", True) is not False,
        "created_at": now_iso, "created_by_id": current_user.get("id"), "created_by_name": current_user.get("name"),
        "updated_at": now_iso, "updated_by_id": current_user.get("id"), "updated_by_name": current_user.get("name"),
        "history": [{"action": "created", "at": now_iso, "by_id": current_user.get("id"),
                     "by_name": current_user.get("name")}],
    }
    await db.promotions.insert_one(dict(promo))
    return _promotion_view(promo, promotions.now_local())


async def _combo_settings(products: list, categories: list) -> dict:
    """{discount, snacks: lanches que aceitam a regra, excluded: ids em que o combo não é oferecido}."""
    doc = await db.settings.find_one({"_id": combo.SETTINGS_ID}, {"_id": 0}) or {}
    snacks = combo.candidates(products, categories)
    return {"discount": float(doc.get("discount") or 0), "snacks": snacks,
            "excluded": combo.excluded_ids(doc.get("excluded_product_ids"), snacks)}


async def _all_categories() -> list:
    return await db.categories.find({}, _projection(("id", "name", "sort_order"))).to_list(None)


async def _combo_view() -> dict:
    products = await db.products.find(
        NOT_DELETED, _projection(PUBLIC_PRODUCT_FIELDS + SITE_PRODUCT_FIELDS)).to_list(None)
    current = await _combo_settings(products, await _all_categories())
    return {"discount": current["discount"], "excluded_product_ids": current["excluded"],
            "snacks": [{"id": p["id"], "name": (p.get("name") or "").strip()} for p in current["snacks"]]}


# Antes de /promotions/{promo_id}: "combo" não é o id de uma promoção.
@api_router.get("/promotions/combo")
async def get_combo_settings(current_user: dict = Depends(get_current_user)):
    return await _combo_view()


@api_router.put("/promotions/combo")
async def save_combo_settings(data: dict, current_user: dict = Depends(get_current_user)):
    """Desconto do combo (R$) e lanches sem combo; só muda o que vier. Pedido já feito não muda."""
    fields = {}
    try:
        if "discount" in data:
            fields["discount"] = combo.normalize_discount(data["discount"])
        if "excluded_product_ids" in data:
            fields["excluded_product_ids"] = combo.normalize_excluded(
                data["excluded_product_ids"], (await _combo_view())["snacks"])
    except combo.ComboError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not fields:
        raise HTTPException(status_code=400, detail="Nada para salvar")
    await db.settings.update_one({"_id": combo.SETTINGS_ID}, {"$set": {
        **fields, "updated_at": datetime.now(timezone.utc).isoformat(),
        "updated_by_id": current_user.get("id"), "updated_by_name": current_user.get("name")}}, upsert=True)
    return await _combo_view()


@api_router.put("/promotions/{promo_id}")
async def update_promotion(promo_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    """Edita a regra. Itens já lançados não mudam (guardam a promoção que tiveram)."""
    existing = await db.promotions.find_one({"id": promo_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Promoção não encontrada")
    fields = _promotion_or_400(data)
    now_iso = datetime.now(timezone.utc).isoformat()
    changed = sorted(k for k, v in fields.items() if existing.get(k) != v)
    await db.promotions.update_one({"id": promo_id}, {
        "$set": {**fields, "updated_at": now_iso, "updated_by_id": current_user.get("id"),
                 "updated_by_name": current_user.get("name")},
        "$push": {"history": {"action": "edited", "at": now_iso, "by_id": current_user.get("id"),
                              "by_name": current_user.get("name"), "fields": changed,
                              "before": {k: existing.get(k) for k in changed}}},
    })
    return _promotion_view(await db.promotions.find_one({"id": promo_id}, {"_id": 0}), promotions.now_local())


@api_router.patch("/promotions/{promo_id}/active")
async def toggle_promotion(promo_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    """Liga/desliga sem apagar nada. Desligada não entra em item novo; os já lançados mantêm."""
    is_active = data.get("is_active")
    if not isinstance(is_active, bool):
        raise HTTPException(status_code=400, detail="Informe is_active (true ou false)")
    now_iso = datetime.now(timezone.utc).isoformat()
    result = await db.promotions.update_one({"id": promo_id}, {
        "$set": {"is_active": is_active, "updated_at": now_iso, "updated_by_id": current_user.get("id"),
                 "updated_by_name": current_user.get("name")},
        "$push": {"history": {"action": "activated" if is_active else "deactivated", "at": now_iso,
                              "by_id": current_user.get("id"), "by_name": current_user.get("name")}},
    })
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Promoção não encontrada")
    return _promotion_view(await db.promotions.find_one({"id": promo_id}, {"_id": 0}), promotions.now_local())


def _local_day_bounds(start: Optional[str], end: Optional[str]):
    today = promotions.now_local().date()
    try:
        start_day = datetime.strptime(start, "%Y-%m-%d").date() if start else today
        end_day = datetime.strptime(end, "%Y-%m-%d").date() if end else today
    except ValueError:
        raise HTTPException(status_code=400, detail="Data inválida (use AAAA-MM-DD)")
    if end_day < start_day:
        raise HTTPException(status_code=400, detail="A data final é antes da inicial")
    if (end_day - start_day).days > 366:
        raise HTTPException(status_code=400, detail="Período máximo: 1 ano")
    to_utc = lambda d: datetime.combine(d, datetime.min.time(), promotions.LOCAL_TZ).astimezone(timezone.utc)
    return start_day, end_day, to_utc(start_day).isoformat(), to_utc(end_day + timedelta(days=1)).isoformat()


@api_router.get("/reports/promotions")
async def promotions_report(start: Optional[str] = None, end: Optional[str] = None,
                            current_user: dict = Depends(get_current_user)):
    """Total concedido por promoção e por dia, separado do desconto manual e da cortesia.
    Período em datas do restaurante (AAAA-MM-DD, inclusive); padrão: hoje."""
    start_day, end_day, start_iso, end_iso = _local_day_bounds(start, end)
    query = {"is_closed": True, "closed_at": {"$gte": start_iso, "$lt": end_iso},
             "is_comp": {"$ne": True}, "status": {"$ne": "cancelled"},
             "is_test": {"$ne": True}, "payment_status": {"$ne": "not_received"}}
    by_promo, by_day = {}, {}
    totals = _new_adjustments()
    async for order in db.orders.find(query, {"_id": 0}):
        _add_adjustments(totals, order)
        try:
            day = datetime.fromisoformat(order["closed_at"]).astimezone(promotions.LOCAL_TZ).date().isoformat()
        except (TypeError, ValueError):
            day = str(order.get("closed_at"))[:10]
        day_acc = by_day.setdefault(day, _new_adjustments())
        _add_adjustments(day_acc, order)
        seen = set()
        for item in billing.active_items(order):
            amount = billing.line_promo_cents(item)
            if not amount:
                continue
            row = by_promo.setdefault(item["promo_id"], {"promo_id": item["promo_id"], "name": item.get("promo_name"),
                                                          "units": 0, "amount": 0, "orders": 0})
            row["units"] += billing.qty(item)
            row["amount"] += amount
            if item["promo_id"] not in seen:
                row["orders"] += 1
                seen.add(item["promo_id"])
    return {
        "start": start_day.isoformat(), "end": end_day.isoformat(),
        "by_promotion": [{**r, "amount": billing.money(r["amount"])}
                         for r in sorted(by_promo.values(), key=lambda r: -r["amount"])],
        "by_day": [{"date": d, "promo": billing.money(a["promo"]), "discount": billing.money(a["discount"]),
                    "courtesy": billing.money(a["courtesy"])} for d, a in sorted(by_day.items())],
        "totals": {"promo": billing.money(totals["promo"]), "discount": billing.money(totals["discount"]),
                   "courtesy": billing.money(totals["courtesy"])},
    }

# ==================== SETTINGS ROUTES ====================
@api_router.get("/settings")
async def get_settings(current_user: dict = Depends(get_current_user)):
    info = await db.settings.find_one({"_id": "restaurant_info"}, {"_id": 0})
    ops = await db.settings.find_one({"_id": "operations"}, {"_id": 0})
    fiscal = await db.settings.find_one({"_id": "fiscal"}, {"_id": 0})
    return {
        "restaurant": info or {},
        "operations": ops or {},
        "fiscal": fiscal_settings_view(fiscal),
    }

@api_router.get("/settings/store-hours")
async def get_store_hours(current_user: dict = Depends(get_current_user)):
    """Horário de funcionamento (delivery, retirada e reservas) e a situação agora."""
    hours = await _store_hours()
    return {**hours, "status": store_hours.status(hours)}


@api_router.put("/settings/store-hours")
async def save_store_hours(data: dict, current_user: dict = Depends(get_current_user)):
    try:
        if isinstance(data, dict) and "delivery_only_days" not in data:
            # Tela antiga, sem o campo: mantém os dias só de delivery já salvos.
            data = {**data, "delivery_only_days": (await _store_hours())["delivery_only_days"]}
        hours = store_hours.normalize(data)
    except store_hours.HoursError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await _save_store_hours(hours, current_user.get("name"))
    return {**hours, "status": store_hours.status(hours)}


# ---- Bairros e taxas de entrega (delivery_zones.py) ----
async def _zone_name_taken(name: str, ignore_id: Optional[str] = None) -> bool:
    key = delivery_zones.name_key(name)
    for z in await db.delivery_zones.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(1000):
        if z.get("id") != ignore_id and delivery_zones.name_key(z.get("name", "")) == key:
            return True
    return False


@api_router.get("/delivery-settings")
async def get_delivery_settings(current_user: dict = Depends(get_current_user)):
    return await _delivery_settings()


@api_router.put("/delivery-settings")
async def update_delivery_settings(data: dict, current_user: dict = Depends(get_current_user)):
    """Entrega ligada, pedido mínimo e maior troco do site."""
    try:
        rules = delivery_zones.normalize_settings(data, await _delivery_settings())
    except delivery_zones.ZoneError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    antes = await _delivery_settings()
    await db.settings.update_one({"_id": delivery_zones.SETTINGS_ID}, {"$set": {
        **rules, "updated_at": datetime.now(timezone.utc).isoformat(),
        "updated_by_name": current_user.get("name")}}, upsert=True)
    if bool(antes.get("enabled")) != bool(rules.get("enabled")):
        await _registrar_entrega(current_user, antes.get("enabled"), rules.get("enabled"), "configuracoes")
    return rules


async def _registrar_entrega(current_user: dict, antes, depois, onde: str) -> None:
    """delivery_audit: quem ligou ou desligou a entrega, quando, e de que tela."""
    await db.delivery_audit.insert_one({
        "id": str(uuid.uuid4()), "acao": "ligar" if depois else "desligar",
        "antes": bool(antes), "depois": bool(depois), "onde": onde,
        "por_id": current_user["id"], "por_name": current_user.get("name"),
        "em": datetime.now(timezone.utc).isoformat(),
    })


@api_router.put("/delivery-settings/ativa")
async def toggle_delivery(data: dict, current_user: dict = Depends(get_current_user)):
    """Botão da tela do Caixa (código entrega_ligar): só liga ou desliga a entrega do site.
    Pedido mínimo, troco, bairros e taxas continuam só em Configurações (superadmin)."""
    enabled = (data or {}).get("enabled")
    if not isinstance(enabled, bool) or set(data) != {"enabled"}:
        raise HTTPException(status_code=400, detail="Mande só enabled: verdadeiro ou falso")
    antes = await _delivery_settings()
    if bool(antes.get("enabled")) != enabled:
        await db.settings.update_one({"_id": delivery_zones.SETTINGS_ID}, {"$set": {
            "enabled": enabled, "updated_at": datetime.now(timezone.utc).isoformat(),
            "updated_by_name": current_user.get("name")}}, upsert=True)
        await _registrar_entrega(current_user, antes.get("enabled"), enabled, "caixa")
    return await _delivery_settings()


@api_router.get("/delivery-settings/historico")
async def delivery_history(current_user: dict = Depends(get_current_user)):
    """Últimas vezes que a entrega foi ligada ou desligada."""
    return await db.delivery_audit.find({}, {"_id": 0}).sort("em", -1).to_list(20)


@api_router.get("/delivery-zones")
async def list_delivery_zones(current_user: dict = Depends(get_current_user)):
    zones = await db.delivery_zones.find({}, {"_id": 0}).to_list(1000)
    zones.sort(key=lambda z: delivery_zones.name_key(z.get("name", "")))
    return zones


@api_router.post("/delivery-zones", status_code=201)
async def create_delivery_zone(data: dict, current_user: dict = Depends(get_current_user)):
    try:
        zone = delivery_zones.normalize(data)
    except delivery_zones.ZoneError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if await _zone_name_taken(zone["name"]):
        raise HTTPException(status_code=409, detail="Esse bairro já está cadastrado")
    now = datetime.now(timezone.utc).isoformat()
    zone.update({"id": str(uuid.uuid4()), "created_at": now, "updated_at": now,
                 "updated_by_name": current_user.get("name")})
    await db.delivery_zones.insert_one(dict(zone))
    return zone


@api_router.put("/delivery-zones/{zone_id}")
async def update_delivery_zone(zone_id: str, data: dict, current_user: dict = Depends(get_current_user)):
    current = await db.delivery_zones.find_one({"id": zone_id}, {"_id": 0})
    if not current:
        raise HTTPException(status_code=404, detail="Bairro não encontrado")
    try:
        zone = delivery_zones.normalize(data, current)
    except delivery_zones.ZoneError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if await _zone_name_taken(zone["name"], ignore_id=zone_id):
        raise HTTPException(status_code=409, detail="Esse bairro já está cadastrado")
    zone.update({"updated_at": datetime.now(timezone.utc).isoformat(), "updated_by_name": current_user.get("name")})
    await db.delivery_zones.update_one({"id": zone_id}, {"$set": zone})
    return {**current, **zone}


@api_router.delete("/delivery-zones/{zone_id}")
async def delete_delivery_zone(zone_id: str, current_user: dict = Depends(get_current_user)):
    """Pedidos antigos guardam cópia do bairro e da taxa: excluir não mexe neles."""
    result = await db.delivery_zones.delete_one({"id": zone_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Bairro não encontrado")
    return {"message": "Bairro excluído"}


FISCAL_SECRET_FIELDS = ("taxApiKey",)

def fiscal_settings_view(fiscal: Optional[dict]) -> dict:
    """Configuração fiscal sem a chave da API: só diz se ela está configurada."""
    view = {k: v for k, v in (fiscal or {}).items() if k not in FISCAL_SECRET_FIELDS}
    view["taxApiKeyConfigured"] = bool(str((fiscal or {}).get("taxApiKey") or "").strip())
    return view

def fiscal_settings_update(data: dict) -> dict:
    """Monta o update da configuração fiscal.

    A chave da API nunca volta para a tela, então o formulário a envia vazia:
    vazio mantém a chave salva. Só `taxApiKeyClear: true` remove a chave.
    """
    fields = {k: v for k, v in (data or {}).items() if k not in ("taxApiKeyConfigured", "taxApiKeyClear")}
    key = str(fields.pop("taxApiKey", "") or "").strip()
    update = {}
    if key:
        fields["taxApiKey"] = key
    if fields:
        update["$set"] = fields
    if (data or {}).get("taxApiKeyClear") is True and not key:
        update["$unset"] = {"taxApiKey": ""}
    return update

@api_router.put("/settings")
async def save_settings(data: dict, current_user: dict = Depends(get_current_user)):
    # Valida antes de gravar qualquer bloco (nada é salvo pela metade).
    ops = dict(data.get("operations") or {})
    if order_numbers.SETTING_KEY in ops:
        hour = order_numbers.valid_start_hour(ops[order_numbers.SETTING_KEY])
        if hour is None:
            raise HTTPException(status_code=400, detail="Virada do dia de operação: hora inteira de 0 a 23")
        ops[order_numbers.SETTING_KEY] = hour
    restaurant = dict(data.get("restaurant") or {})
    if "whatsapp" in restaurant:
        restaurant["whatsapp"] = _whatsapp_digits(restaurant["whatsapp"])
    if "restaurant" in data:
        await db.settings.update_one({"_id": "restaurant_info"}, {"$set": restaurant}, upsert=True)
        # Sincronizar nome e endereço na config pública
        pub_update = {}
        if "name" in data["restaurant"]:
            pub_update["restaurant_name"] = data["restaurant"]["name"]
        if "address" in data["restaurant"]:
            pub_update["address"] = data["restaurant"]["address"]
        if "cnpj" in data["restaurant"]:
            pub_update["cnpj"] = data["restaurant"]["cnpj"]
        if "whatsapp" in restaurant:
            # Número da loja usado pela página /reservar (e, depois, pelo cardápio online).
            pub_update["whatsapp"] = restaurant["whatsapp"]
        if pub_update:
            await db.settings.update_one({"_id": "public_config"}, {"$set": pub_update}, upsert=True)
    if "operations" in data:
        await db.settings.update_one({"_id": "operations"}, {"$set": ops}, upsert=True)
    if "fiscal" in data:
        fiscal_update = fiscal_settings_update(data["fiscal"])
        if fiscal_update:
            await db.settings.update_one({"_id": "fiscal"}, fiscal_update, upsert=True)
    return {"message": "Configurações salvas"}

# ==================== TAREFAS OPERACIONAIS ====================
# Gestor Resto - Tarefas e checklists
# Colecao MongoDB: operations_tasks

@api_router.get("/operations/tasks")
async def list_operation_tasks(
    sector: Optional[str] = None,
    task_status: Optional[str] = Query(None, alias="status"),
    current_user: dict = Depends(get_current_user)
):
    query = {}

    if sector and sector.lower() not in ("all", "todos"):
        query["sector"] = sector

    if task_status and task_status.lower() not in ("all", "todos"):
        query["status"] = task_status

    return await db.operations_tasks.find(
        query, {"_id": 0}
    ).sort("created_at", -1).to_list(2000)


@api_router.post("/operations/tasks", status_code=201)
async def create_operation_task(
    data: dict,
    current_user: dict = Depends(
        require_role([UserRole.ADMIN])
    )
):
    name = data.get("name") or data.get("title")

    if not isinstance(name, str) or not name.strip():
        raise HTTPException(
            status_code=422,
            detail="Informe o nome da tarefa"
        )

    now = datetime.now(timezone.utc).isoformat()

    # Preserva os campos enviados pelo frontend.
    protected = {
        "id", "_id", "status", "created_at",
        "updated_at", "completed_at",
        "completed_by_id", "completed_by_name",
        "created_by_id", "created_by_name"
    }

    task = {
        k: v for k, v in data.items()
        if k not in protected
        and not k.startswith("$")
        and "." not in k
    }

    task.update({
        "id": str(uuid.uuid4()),
        "name": name.strip(),
        "title": name.strip(),
        "status": "pending",
        "created_at": now,
        "updated_at": now,
        "created_by_id": current_user["id"],
        "created_by_name": current_user.get("name", "")
    })

    await db.operations_tasks.insert_one(task.copy())

    return task


@api_router.put("/operations/tasks/{task_id}")
@api_router.patch("/operations/tasks/{task_id}")
async def update_operation_task(
    task_id: str,
    data: dict,
    current_user: dict = Depends(
        require_role([UserRole.ADMIN])
    )
):
    protected = {
        "id", "_id", "status", "created_at",
        "created_by_id", "created_by_name",
        "completed_at", "completed_by_id",
        "completed_by_name"
    }

    update = {
        k: v for k, v in data.items()
        if k not in protected
        and not k.startswith("$")
        and "." not in k
    }

    if "name" in update or "title" in update:
        name = update.get("name") or update.get("title")
        if not isinstance(name, str) or not name.strip():
            raise HTTPException(
                status_code=422,
                detail="Nome da tarefa inválido"
            )
        update["name"] = name.strip()
        update["title"] = name.strip()

    if not update:
        raise HTTPException(
            status_code=400,
            detail="Nenhum campo para atualizar"
        )

    update["updated_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    result = await db.operations_tasks.update_one(
        {"id": task_id},
        {"$set": update}
    )

    if result.matched_count == 0:
        raise HTTPException(
            status_code=404,
            detail="Tarefa não encontrada"
        )

    return await db.operations_tasks.find_one(
        {"id": task_id}, {"_id": 0}
    )


@api_router.patch("/operations/tasks/{task_id}/complete")
async def complete_operation_task(
    task_id: str,
    current_user: dict = Depends(get_current_user)
):
    now = datetime.now(timezone.utc).isoformat()

    result = await db.operations_tasks.update_one(
        {"id": task_id, "status": {"$ne": "completed"}},
        {"$set": {
            "status": "completed",
            "completed_at": now,
            "completed_by_id": current_user["id"],
            "completed_by_name": current_user.get("name", ""),
            "updated_at": now
        }}
    )

    task = await db.operations_tasks.find_one(
        {"id": task_id}, {"_id": 0}
    )

    if not task:
        raise HTTPException(
            status_code=404,
            detail="Tarefa não encontrada"
        )

    return task


@api_router.delete("/operations/tasks/{task_id}")
async def delete_operation_task(
    task_id: str,
    current_user: dict = Depends(
        require_role([UserRole.ADMIN])
    )
):
    result = await db.operations_tasks.delete_one(
        {"id": task_id}
    )

    if result.deleted_count == 0:
        raise HTTPException(
            status_code=404,
            detail="Tarefa não encontrada"
        )

    return {"message": "Tarefa excluída com sucesso"}

# ==================== SETUP ====================
@api_router.get("/")
async def root():
    return {"message": "Gestor Restô - API de Gestão para Restaurante"}

# ==================== PUBLIC ROUTES (Cliente Online) ====================
# Rotas sem autenticação — acessíveis pelo frontend do cliente

class PublicOrderItem(BaseModel):
    product_id: str
    name: str
    price: float
    quantity: int
    # Escolhas do cliente {group_id: [option_id, ...]} e observação para a cozinha.
    choices: Optional[Dict[str, List[str]]] = None
    notes: Optional[str] = None
    combo_drink_id: Optional[str] = None  # "Transformar em combo": a bebida escolhida (combo.py)

class PublicOrderCreate(BaseModel):
    customer_name: str
    customer_phone: Optional[str] = None  # obrigatório: conferido na rota, com mensagem clara
    delivery_type: str  # "retirada" | "delivery"
    address: Optional[str] = None
    delivery_zone_id: Optional[str] = None  # bairro (delivery_zones); obrigatório na entrega
    payment_method: str  # credit | debit | voucher | cash | pix_online (cobranca.FORMAS)
    voucher_brand: Optional[str] = None  # alelo | pluxee | vr | ticket, só com voucher
    change_for: Optional[float] = None
    items: List[PublicOrderItem]
    # Fidelidade (fidelidade.py). Ignorados enquanto cupons e pontos estão desligados.
    cupom: Optional[str] = None
    recompensa_id: Optional[str] = None  # exige o cabeçalho X-Loja-Token

async def generate_order_code():
    """Gera código curto incremental: EM-0001, EM-0002..."""
    last = await db.order_counters.find_one_and_update(
        {"_id": "public_order"},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=True,
        projection={"_id": 0}
    )
    seq = last.get("seq", 1) if last else 1
    return f"EM-{seq:04d}"

# Campos do cardápio que o site pode ver (nada de custo, receita, estoque ou flags internas).
PUBLIC_PRODUCT_FIELDS = ("id", "name", "description", "price", "image_url", "category_id", "is_available")
PUBLIC_CATEGORY_FIELDS = ("id", "name", "icon")
# Lidos do produto para montar o cardápio do site; não vão na resposta pública.
SITE_PRODUCT_FIELDS = ("type", "option_groups", "site_price", "site_side_product_id", "site_visible",
                       "site_featured", "site_featured_label")
# Limites por IP (só o hash do IP vai para o banco, por no máximo 1 h).
PUBLIC_ORDER_LIMIT = (10, 3600)        # criar pedido: 10 por hora
# Acompanhar: a tela consulta a cada 15 s (40 em 10 min) e vários clientes podem sair pelo mesmo IP
# (operadora, Wi-Fi da loja). O código do link tem 128 bits: não dá para achar por tentativa.
PUBLIC_TRACKING_LIMIT = (600, 600)
PUBLIC_ORDER_NOT_FOUND = "Peça o link do seu pedido pelo WhatsApp."
TRACKING_TOKEN_MIN_LEN = 20


def _projection(fields) -> dict:
    return {"_id": 0, **{f: 1 for f in fields}}


def _only(docs, fields) -> list:
    """Resposta pública montada só com os campos permitidos (não depende da projeção do banco)."""
    return [{f: d[f] for f in fields if f in d} for d in docs]


async def _public_limit(request: Request, bucket: str, limit: tuple) -> None:
    if await _rate_limited(bucket, _client_ip(request), *limit):
        raise HTTPException(status_code=429, detail="Muitas tentativas. Espere alguns minutos e tente de novo.")


async def _delivery_settings() -> dict:
    return delivery_zones.settings_view(await db.settings.find_one({"_id": delivery_zones.SETTINGS_ID}, {"_id": 0}))


async def _public_delivery_zones() -> list:
    return delivery_zones.public_view(await db.delivery_zones.find({}, {"_id": 0}).to_list(1000))


@api_router.get("/public/config")
async def get_public_config():
    """Configurações públicas da loja. Nada da loja fica no código: nome, WhatsApp,
    endereço, bairros e taxas vêm das Configurações (vazio se não preenchido)."""
    doc = await db.settings.find_one({"_id": "public_config"}, {"_id": 0}) or {}
    zones = await _public_delivery_zones()
    delivery = await _delivery_settings()
    hours = await _store_hours()
    return {
        "restaurant_name": doc.get("restaurant_name") or "",
        "whatsapp": doc.get("whatsapp") or "",
        "address": doc.get("address") or "",
        "delivery_zones": zones,
        # Entrega desligada ou sem bairro ativo: só retirada (Configurações › Entrega).
        "delivery_enabled": delivery["enabled"] and bool(zones),
        "delivery_min_order": delivery["min_order"],
        "delivery_max_change": delivery["max_change"],
        # Pix pelo site (Mercado Pago): escondido até a chave ser ligada.
        "online_pix_enabled": cobranca.pix_online_ligado(),
        # Falso na noite "só delivery" (Configurações › Funcionamento).
        "pickup_enabled": not store_hours.delivery_only(hours),
        # Situação pelo horário único da loja (Configurações › Funcionamento).
        "store_status": store_hours.status(hours),
    }

@api_router.get("/public/cardapio/categorias")
async def get_public_categories():
    """Lista categorias públicas."""
    categories = await db.categories.find({}, _projection(PUBLIC_CATEGORY_FIELDS)).to_list(100)
    return _only(categories, PUBLIC_CATEGORY_FIELDS)

@api_router.get("/public/cardapio")
async def get_public_menu():
    """Retorna cardápio público (sem custo/margem)."""
    all_products, reasons, _, groups = await _site_catalog()
    products = [p for p in all_products if reasons[p["id"]] is None]
    # Promoção vigente do canal "cardapio": a mesma conta do pedido (_apply_launch_promotions).
    promos = await db.promotions.find({"is_active": True}, {"_id": 0}).to_list(None)
    moment = promotions.now_local()
    public = []
    for product, view in zip(products, _only(products, PUBLIC_PRODUCT_FIELDS)):
        view["option_groups"] = groups[product["id"]]
        # Preço do pedido direto e o que acompanha ("Acompanha batata 100 g").
        view["price"] = _site_price(product)
        best = promotions.best_for(promos, product, billing.cents(view["price"]), "cardapio", moment)
        view["original_price"] = view["price"] if best else None
        if best:
            view["price"] = round(best[1] / 100, 2)
        side = await _site_side(product)
        view["accompaniment"] = product_options.side_label(side["name"]) if side else None
        # Destaque no carrossel do topo (sem produto marcado, o carrossel não aparece).
        view["featured"] = product.get("site_featured") is True
        view["featured_label"] = (product.get("site_featured_label") or "DESTAQUE") if view["featured"] else None
        public.append(view)
    # "Transformar em combo": quais lanches aceitam e as bebidas, com o preço já descontado.
    all_categories = await _all_categories()
    combo_now = await _combo_settings(all_products, all_categories)
    discount = combo_now["discount"]
    can_combo = {p["id"] for p in combo_now["snacks"]} - set(combo_now["excluded"])
    views = {v["id"]: v for v in public}
    drinks = []
    for drink in combo.drinks(products, reasons, all_categories):
        price, on_promo = views[drink["id"]]["price"], views[drink["id"]]["original_price"] is not None
        drinks.append({"id": drink["id"], "name": (drink.get("name") or "").strip(), "menu_price": price, "on_promo": on_promo,
                       "price": billing.money(combo.price_cents(billing.cents(price), discount))})
    for product in products:
        views[product["id"]]["combo"] = bool(drinks) and product["id"] in can_combo
    # Só as categorias com algum produto na loja (sem aba "Adicionais" vazia).
    with_products = {p.get("category_id") for p in public}
    categories = await db.categories.find(
        {}, _projection(PUBLIC_CATEGORY_FIELDS + ("sort_order",))).to_list(100)
    return {"products": public, "categories": _only(
        [c for c in site_catalog.in_order(categories) if c.get("id") in with_products], PUBLIC_CATEGORY_FIELDS),
        "combo": {"discount": discount, "drinks": drinks}}

@api_router.post("/public/pedido")
async def create_public_order(order_data: PublicOrderCreate, request: Request):
    """Cria pedido online — integra com sistema existente."""
    await _public_limit(request, "pedido", PUBLIC_ORDER_LIMIT)
    store_status = store_hours.status(await _store_hours())
    if not store_status["is_open"]:
        raise HTTPException(status_code=409, detail=f"{store_status['label']}. Não estamos recebendo pedidos agora.")
    if not order_data.items:
        raise HTTPException(status_code=400, detail="Pedido deve ter pelo menos 1 item")
    try:
        customer_phone = telefone.normalizar(order_data.customer_phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if order_data.delivery_type not in ("delivery", "retirada"):
        raise HTTPException(status_code=400, detail="Escolha entrega ou retirada")
    if order_data.delivery_type == "retirada" and store_hours.delivery_only(await _store_hours()):
        raise HTTPException(status_code=409, detail="Hoje atendemos só por delivery, sem retirada. Escolha entrega.")
    try:
        voucher_brand = cobranca.conferir_escolha(order_data.payment_method, order_data.voucher_brand)
    except cobranca.PagamentoError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    zone = None
    delivery_rules = await _delivery_settings()
    if order_data.delivery_type == "delivery":
        if not delivery_rules["enabled"]:
            raise HTTPException(status_code=400, detail="No momento, só retirada no balcão")
        if not (order_data.address or "").strip():
            raise HTTPException(status_code=400, detail="Endereço obrigatório para entrega")
        zone = next((z for z in await _public_delivery_zones() if z["id"] == order_data.delivery_zone_id), None)
        if not zone:
            raise HTTPException(status_code=400, detail="Escolha um bairro atendido pela entrega")

    # Preço e nome vêm SEMPRE do cadastro: o "price" e o "name" enviados pelo
    # navegador são ignorados. Produto inexistente ou indisponível é recusado.
    # Escolhas e acréscimos também vêm do cadastro (product_options.resolve).
    site_products, site_reasons, _, _ = await _site_catalog(with_groups=False)
    products, selections, notes, combo_drinks = [], [], [], []
    combo_menu = {}
    if any(item.combo_drink_id for item in order_data.items):
        all_categories = await _all_categories()
        combo_now = await _combo_settings(site_products, all_categories)
        can_combo = {p["id"] for p in combo_now["snacks"]} - set(combo_now["excluded"])
        combo_menu = {d["id"]: d for d in combo.drinks(site_products, site_reasons, all_categories)}
    for item in order_data.items:
        if item.quantity < 1:
            raise HTTPException(status_code=400, detail="Quantidade inválida")
        product = await db.products.find_one({"id": item.product_id}, {"_id": 0})
        # Adicional sozinho ou produto fora da loja também é recusado (sacola antiga, chamada direta).
        if not _sellable(product) or site_reasons.get(item.product_id):
            raise HTTPException(status_code=400, detail="Produto indisponível no cardápio")
        groups = product.get("option_groups") or []
        try:
            available = await _option_availability(product_options.linked_product_ids(groups))
            selections.append(product_options.resolve(product.get("name") or "", groups, item.choices, available))
            notes.append(product_options.clean_notes(item.notes))
        except product_options.OptionsError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        drink = None
        if item.combo_drink_id:
            drink = combo_menu.get(item.combo_drink_id)
            if not drink:
                raise HTTPException(status_code=400, detail="A bebida do combo não está mais disponível. Escolha outra.")
            if product["id"] not in can_combo:
                raise HTTPException(status_code=400, detail=f"{product.get('name')} não pode virar combo.")
        combo_drinks.append(drink)
        products.append(product)

    # Validar estoque usando items como dicts compatíveis com validate_stock
    stock_items = []
    for item, product, selected, drink in zip(order_data.items, products, selections, combo_drinks):
        parts = product_options.stock_parts({"product_id": item.product_id, "options": selected})
        if product.get("site_side_product_id"):
            parts.append(product["site_side_product_id"])
        if drink:
            parts.append(drink["id"])
        for pid in parts:
            stock_items.append(type('obj', (object,), {
                'product_id': pid,
                'quantity': item.quantity,
                'product_name': product.get("name") or item.product_id,
            })())
    # Falta de saldo não recusa o pedido do site (só registra no log).
    for warning in (await validate_stock(stock_items)) or []:
        logger.warning("[STOCK] pedido do site: %s", warning)

    # Montar items no formato do sistema existente
    order_items = []
    for item, product, selected, note, drink in zip(order_data.items, products, selections, notes, combo_drinks):
        side = await _site_side(product)
        if side:
            # Acompanhamento incluso no preço do site (batata 100 g): R$ 0,00, baixa no estoque.
            selected = selected + [product_options.included_side(side)]
        order_items.append({
            "id": str(uuid.uuid4()),
            "product_id": item.product_id,
            "product_name": product.get("name") or item.product_id,
            "quantity": item.quantity,
            # Preço do pedido direto (site/WhatsApp); vazio = preço do salão.
            "unit_price": _site_price(product),
            "type": product.get("type", "food"),
            "status": "pending",
            "notes": note,
            # Cópia das escolhas (nome, acréscimo, produto que baixa no estoque).
            "options": selected,
            "options_total": product_options.options_total(selected),
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        if drink:
            # Bebida do combo: item próprio, para o bar ver e o estoque baixar o produto certo.
            order_items.append({
                "id": str(uuid.uuid4()),
                "product_id": drink["id"],
                "product_name": drink.get("name") or drink["id"],
                "quantity": item.quantity,
                "unit_price": _site_price(drink),
                "type": drink.get("type") or "drink",
                "status": "pending",
                "notes": None,
                "options": [],
                "options_total": 0.0,
                "combo": combo.link(order_items[-1]),
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
    # Cardápio próprio: promoção do canal "cardapio" sobre o preço do cadastro.
    await _apply_launch_promotions(order_items, "cardapio")
    if combo_menu:
        for oi in order_items:
            if oi.get("combo"):
                combo.apply_discount(oi, combo_now["discount"])
    # Cupom e troca de pontos: None com tudo desligado (o padrão).
    beneficio = await fidelidade.preparar(order_data, request, customer_phone, order_items)
    await _prepare_for_kds(order_items, site=True)
    # Acréscimos das escolhas somam depois da promoção (a promoção vale para o lanche).
    # Com promoção, soma também no preço cheio e no promocional: o desconto fica o mesmo.
    for oi in order_items:
        extra = oi["options_total"]
        if extra:
            oi["unit_price"] = round(float(oi["unit_price"]) + extra, 2)
            if oi.get("promo_id"):
                oi["promo_original_price"] = round(float(oi["promo_original_price"]) + extra, 2)
                oi["promo_price"] = oi["unit_price"]
    fidelidade.descontar(beneficio, order_items)

    subtotal = sum(i["unit_price"] * i["quantity"] for i in order_items)
    if beneficio:
        subtotal = round(subtotal, 2)

    # Taxa de entrega do bairro escolhido (retirada: sem taxa).
    delivery_fee = zone["fee"] if zone else 0.0

    total = subtotal + delivery_fee
    if beneficio:
        total = round(total, 2)
    try:
        if zone:
            delivery_zones.check_minimum(delivery_rules, subtotal)
        change_for = delivery_zones.check_change(delivery_rules, order_data.change_for, total, bool(zone)) \
            if order_data.payment_method == "cash" else None
    except delivery_zones.ZoneError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    order_code = await generate_order_code()
    order_dict = {
        "id": str(uuid.uuid4()),
        "order_code": order_code,
        # Link de acompanhar: aleatório (não adivinhável). O order_code segue
        # sequencial só para a equipe e para o cliente falar do pedido.
        "tracking_token": secrets.token_urlsafe(16),
        "source": "online",
        "origin": "web",
        "table_id": None,
        "table_number": None,
        "waiter_id": None,
        "waiter_name": None,
        "items": order_items,
        "status": "pending",
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "service_fee": 0,
        "service_fee_percentage": 0,
        "total": total,
        "is_closed": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "closed_at": None,
        "customer_name": order_data.customer_name,
        "customer_phone": customer_phone,  # só dígitos, com DDD
        "delivery_type": order_data.delivery_type,
        "address": order_data.address,
        # Cópia do bairro: mudar ou excluir o bairro depois não mexe no pedido.
        "delivery_zone": {"id": zone["id"], "name": zone["name"], "eta_minutes": zone["eta_minutes"]} if zone else None,
        "payment_method": order_data.payment_method,
        "voucher_brand": voucher_brand,
        "payment_status": "pending",
        "change_for": change_for,
    }
    order_dict.update(_item_adjustment_totals(order_dict))

    # Gasta cupom e pontos antes de gravar; se a gravação falhar, devolve.
    await fidelidade.reservar(beneficio, order_dict)
    try:
        # Nº do pedido no Gestor, por dia de operação (order_numbers.py).
        order_dict.update(await order_numbers.assign(db))
        await db.orders.insert_one(order_dict)
    except Exception:
        await fidelidade.desfazer(beneficio, order_dict)
        raise
    await fidelidade.confirmar_cadastro(request, order_dict)

    # Emitir para cozinha/bar via Socket.IO
    await emit_order_updates(order_items)
    await emit_orders('new_online_order', {
        "order_code": order_code,
        "customer_name": order_data.customer_name,
        "delivery_type": order_data.delivery_type,
        "total": total,
        "items_count": len(order_items),
    })

    return {
        "order_code": order_code,
        "tracking_token": order_dict["tracking_token"],
        "order_id": order_dict["id"],
        "total": total,
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "status": "pending",
        "payment_status": "pending",
        **fidelidade.resposta(beneficio),
    }

@api_router.get("/public/pedido/{codigo}")
async def get_public_order_status(codigo: str, request: Request):
    """Status do pedido pelo código secreto do link. O código sequencial (EM-0001)
    não abre nada: qualquer código que não seja o do link recebe a mesma resposta."""
    await _public_limit(request, "acompanhar", PUBLIC_TRACKING_LIMIT)
    order = None
    if len(codigo) >= TRACKING_TOKEN_MIN_LEN:
        order = await db.orders.find_one({"tracking_token": codigo}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail=PUBLIC_ORDER_NOT_FOUND)

    items_status = []
    for item in order.get("items", []):
        line = {
            "name": combo.display_name(item),
            "quantity": item["quantity"],
            "status": item["status"],
        }
        if item.get("options"):
            line["options"] = product_options.option_labels(item["options"])
        items_status.append(line)

    return {
        "order_code": order["order_code"],
        "order_number": order.get("order_number"),
        "status": andamento.etapa(order),
        # Quando terminou: o site tira o cartão "em andamento" 2 h depois.
        "finished_at": order.get("cancelled_at") or order.get("closed_at"),
        "payment_status": order.get("payment_status", "pending"),
        "payment": cobranca.para_cliente(order),
        "items": items_status,
        "total": order["total"],
        "delivery_type": order.get("delivery_type"),
        "created_at": order.get("created_at"),
    }
# Módulo financeiro: 10% e crédito dos funcionários
from financial_modules import register_finance_routes
# lambda: os testes trocam server.db; a quitação usa a mesma autorização de admin do caixa.
register_finance_routes(api_router, lambda: db, require_role, UserRole, _authorize_admin)

# Baixa automática das vendas e entrada por nota ou voz (estoque_auto.py)
estoque_auto.register(api_router, sys.modules[__name__])

# Histórico de pedidos fechados, só leitura (historico_pedidos.py)
import historico_pedidos
historico_pedidos.register(api_router, sys.modules[__name__])

# Financeiro (despesas, folha, recebíveis, projeção): rotas em /api/finance/*
from finance_module import register_finance_module
register_finance_module(api_router, sys.modules[__name__])

# Módulo operacional: tarefas e fotografias
from operational_modules import register_operational_routes
register_operational_routes(
    api_router,
    db,
    require_role,
    UserRole
)

# Atendente virtual do EMAÚS (Fase 5): rotas de teste em /api/bot (só admin)
from bot.rotas import register_bot_routes, verificar_referencias as bot_verificar_referencias
register_bot_routes(api_router, lambda: db, require_role, UserRole)

# WhatsApp oficial (5B): webhook da Meta (desligado por padrão), simulação e atendimento humano
from whatsapp import atendimento as whatsapp_atendimento
whatsapp_atendimento.register(api_router, app, sys.modules[__name__])

# Foto do produto guardada no Gestor (product_images.py)
product_images.register(api_router, lambda: db, require_role, UserRole)

# PIN de autorização e avisos de bloqueio (autorizacao.py)
autorizacao.register(api_router, sys.modules[__name__])

# Aparelho fixo da Cozinha, do Bar e da Churrasqueira (aparelhos.py)
aparelhos.register(api_router, sys.modules[__name__])

# Integração NostFood (iFood/99): rotas em /api/integrations/nostfood
nostfood.register(api_router, app, sys.modules[__name__])

# Cupons e pontos do site (fidelidade.py): desligados por padrão
fidelidade.registrar(api_router, app, sys.modules[__name__])

# Registrar todas as rotas na aplicação
app.include_router(api_router, dependencies=[Depends(conferir_permissao)])
# Cartas aos de EMAÚS: /api/public/cartas/* (sem login) e /api/cartas/* (equipe).
# Router próprio: também passa pela tabela de códigos.
app.include_router(criar_router_cartas(db, get_current_user), prefix="/api",
                   dependencies=[Depends(conferir_permissao)])
app.add_middleware(
    CORSMiddleware,
    # Token vai no cabeçalho Authorization (não em cookie): sem credentials.
    allow_credentials=False,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Shutdown handler (must be registered on FastAPI before wrapping)
@app.on_event("shutdown")
async def shutdown_db_client():
    for task in _background_tasks.values():
        task.cancel()
    client.close()

# Wrap FastAPI with Socket.IO for combined HTTP + WebSocket ASGI app
# This is the final app object that uvicorn will serve
app = socketio.ASGIApp(sio, other_asgi_app=app)

