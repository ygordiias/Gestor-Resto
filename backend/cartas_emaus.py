"""
Carta aos de EMAÚS: registro e resgate das 300 cartas (módulo isolado do Gestor Restô).

Integração mínima:

    from cartas_emaus import criar_router_cartas, preparar_cartas
    app.include_router(criar_router_cartas(db, get_current_user), prefix="/api")
    # no startup, depois de conectar ao banco (opcional, mas recomendado):
    await preparar_cartas(db)

Como o uso único é garantido
----------------------------
O resgate é UM insert em `cartas_resgates`, que tem índice único em `codigo_hash` e em
`cpf_hash`. Quem decide é o MongoDB, não uma leitura prévia. A cada resgate os dois
índices são conferidos; sem eles nada é liberado (503 INDISPONIVEL).

Anular x resgatar ao mesmo tempo
--------------------------------
Depois do insert, o resgate marca a carta (`resgate_id`) só se ela NÃO estiver anulada;
a anulação só atinge carta SEM `resgate_id`. As duas escritas são atômicas no mesmo
documento, então apenas uma vence. Se a anulação vencer, o resgate desfaz o próprio
insert e responde CARTA_ANULADA.

O que resta (sempre para o lado seguro, nunca libera drink a mais):
- Entre o insert e o desfazer (milissegundos), outro pedido com o mesmo CPF pode receber
  CPF_JA_USOU; basta tentar de novo.
- Se o servidor cair exatamente nesse intervalo, sobra um resgate sem drink entregue,
  que prende a carta e o CPF. Um administrador resolve com /cartas/estornar.

Anulação feita na faixa errada se desfaz com /cartas/reativar. Cada carta guarda em
`historico` todas as anulações e reativações (ação, quem, quando, motivo).

Bônus do post
-------------
Quem vem à loja, posta foto com a localização e marca o EMAÚS ganha 1 drink na hora, no mesmo
prazo das cartas (25/12 a 15/01). É à parte da carta: não gasta a carta nem o CPF dela.
`cartas_bonus` tem um documento por CPF (índice único); registrar já é entregar. O estorno
marca `retirado: False`, e o próximo registro reaproveita o documento com escrita condicional.

Contato para divulgação
-----------------------
Telefone é opcional e só é guardado com `aceita_contato: true`. Fica em `cartas_contatos`, sem
CPF, sem hash e sem número de carta. É gravado depois do drink liberado: se falhar, o drink
continua valendo e a resposta traz `contato_salvo: false`. O telefone nunca vai para o log
(nem a mensagem do erro do banco, que pode trazê-lo).

CPF
---
O CPF completo nunca é gravado, logado nem devolvido: guardamos HMAC-SHA256 e a máscara.
A chave do HMAC fica em `cartas_config`. NÃO apague essa coleção durante a promoção. Quem
tiver cópia do banco inteiro (chave + hashes) consegue testar CPFs por força bruta.
"""
import asyncio
import hashlib
import hmac
import json
import logging
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pymongo import DESCENDING
from pymongo.errors import BulkWriteError, DuplicateKeyError, PyMongoError

import permissoes
from telefone import normalizar as normalizar_telefone

log = logging.getLogger("cartas_emaus")

BRASILIA = timezone(timedelta(hours=-3))
# Prazo único: retirada das cartas e bônus do post.
INICIO = datetime(2026, 12, 25, 0, 0, tzinfo=BRASILIA)
# Exclusivo: cobre a madrugada do último dia de funcionamento (15/01).
FIM = datetime(2027, 1, 16, 2, 0, tzinfo=BRASILIA)
INICIO_TEXTO = "2026-12-25"
FIM_TEXTO = "2027-01-15"

SEED_PADRAO = Path(__file__).with_name("cartas_seed.json")
ID_CHAVE = "chave_cpf"
TENTATIVAS = 3


class PreparoInvalido(Exception):
    """O módulo não está em condição segura de liberar drinks."""


# ---------------------------------------------------------------- erros

def _erro(http, codigo, mensagem):
    return HTTPException(http, detail={"codigo": codigo, "mensagem": mensagem})


def _carta_nao_existe():
    return _erro(404, "CARTA_NAO_EXISTE", "Carta não encontrada. Confira o código e digite de novo.")


def _carta_anulada():
    return _erro(409, "CARTA_ANULADA", "Esta carta foi anulada e não vale mais o drink.")


def _telefone(valor):
    try:
        return normalizar_telefone(valor)
    except ValueError as exc:  # a mensagem é fixa: não repete o que foi digitado
        raise _erro(422, "TELEFONE_INVALIDO", str(exc)) from None


def _dados_invalidos(mensagem):
    return _erro(422, "DADOS_INVALIDOS", mensagem)


def _indisponivel():
    return _erro(
        503, "INDISPONIVEL",
        "Não foi possível confirmar o registro agora. Não entregue o drink ainda: "
        "confira os últimos registros e tente de novo.",
    )


@contextmanager
def _banco_protegido():
    """Falha de banco vira 503 claro, sem expor detalhes internos."""
    try:
        yield
    except (PyMongoError, PreparoInvalido) as exc:
        log.error("cartas: operação recusada por segurança (%s)", type(exc).__name__)
        raise _indisponivel() from None


# ---------------------------------------------------------------- código, CPF e textos

def normalizar_codigo(codigo):
    if not isinstance(codigo, str) or len(codigo) > 64:
        return ""
    limpo = re.sub(r"[^0-9A-Z]", "", codigo.upper())
    return limpo.replace("O", "0").replace("I", "1").replace("L", "1")


def hash_codigo(codigo):
    return hashlib.sha256(normalizar_codigo(codigo).encode("utf-8")).hexdigest()


def limpar_cpf(cpf):
    """Devolve os 11 dígitos, ou None se o CPF for inválido."""
    if not isinstance(cpf, str) or len(cpf) > 32:
        return None
    digitos = re.sub(r"[.\-\s]", "", cpf)
    if not re.fullmatch(r"[0-9]{11}", digitos) or len(set(digitos)) == 1:
        return None
    for tamanho in (9, 10):
        soma = sum(int(d) * (tamanho + 1 - i) for i, d in enumerate(digitos[:tamanho]))
        if (soma * 10) % 11 % 10 != int(digitos[tamanho]):
            return None
    return digitos


def mascarar_cpf(digitos):
    return f"***.{digitos[3:6]}.{digitos[6:9]}-**"


def _hash_cpf(chave, digitos):
    return hmac.new(chave, digitos.encode("ascii"), hashlib.sha256).hexdigest()


_PARECE_CPF = re.compile(r"(?<![0-9])[0-9]{3}[.\s]?[0-9]{3}[.\s]?[0-9]{3}[-.\s]?[0-9]{2}(?![0-9])")


def _texto(valor, limite):
    """Texto livre curto. Se alguém digitar um CPF aqui, ele é apagado antes de gravar."""
    if not isinstance(valor, str):
        return ""
    return _PARECE_CPF.sub("[CPF removido]", " ".join(valor.split()))[:limite]


def _inteiro(valor):
    if isinstance(valor, str) and re.fullmatch(r"\s*[0-9]{1,6}\s*", valor):
        return int(valor)
    if isinstance(valor, int) and not isinstance(valor, bool) and 0 <= valor <= 999999:
        return valor
    return None


def _utc(momento):
    # O driver devolve datas sem fuso, sempre em UTC.
    if momento.tzinfo is None:
        return momento.replace(tzinfo=timezone.utc)
    return momento.astimezone(timezone.utc)


def _iso(momento):
    return _utc(momento).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------- usuário

def _campo(usuario, *nomes):
    for nome in nomes:
        valor = usuario.get(nome) if isinstance(usuario, dict) else getattr(usuario, nome, None)
        if valor not in (None, ""):
            return valor
    return None


def _exigir_codigo(usuario, codigo):
    """O mesmo código da tabela (rotas_permissoes.py), conferido de novo aqui."""
    papel = _campo(usuario, "role")
    pessoa = {c: _campo(usuario, c) for c in ("liberados", "retirados", "is_device")}
    pessoa["role"] = getattr(papel, "value", papel)  # aceita Enum
    if not permissoes.tem(pessoa, codigo):
        raise _erro(403, "SEM_PERMISSAO", "Seu perfil não tem permissão para esta ação.")


def _autor(usuario):
    ident = _campo(usuario, "id", "_id", "user_id")
    nome = _campo(usuario, "name", "nome", "full_name", "username")
    return (str(ident) if ident is not None else None,
            _texto(str(nome), 80) if nome is not None else "Equipe")


# ---------------------------------------------------------------- preparação

def _ler_seed(seed):
    """Aceita lista pronta, caminho, ou None (arquivo ao lado deste módulo)."""
    if seed is None:
        seed = SEED_PADRAO
    if isinstance(seed, (str, Path)):
        caminho = Path(seed)
        if not caminho.exists():
            return None
        try:
            seed = json.loads(caminho.read_text(encoding="utf-8"))
        except ValueError:
            raise PreparoInvalido("seed ilegível") from None
    try:
        cartas = [(c["numero"], c["codigo_hash"]) for c in seed]
    except (TypeError, KeyError):
        raise PreparoInvalido("seed fora do formato") from None
    for numero, codigo_hash in cartas:
        if type(numero) is not int or numero < 1 or not isinstance(codigo_hash, str) \
                or not re.fullmatch(r"[0-9a-f]{64}", codigo_hash):
            raise PreparoInvalido("seed com carta inválida")
    if len({n for n, _ in cartas}) != len(cartas) or len({h for _, h in cartas}) != len(cartas):
        raise PreparoInvalido("seed com carta repetida")
    return cartas


async def _conferir_indices(db):
    """Sem os dois índices únicos do resgate, ninguém resgata."""
    info = await db["cartas_resgates"].index_information()
    unicos = {
        indice["key"][0][0] for indice in info.values()
        if indice.get("unique") and len(indice["key"]) == 1
        and not indice.get("partialFilterExpression") and not indice.get("sparse")
    }
    if not {"codigo_hash", "cpf_hash"} <= unicos:
        raise PreparoInvalido("índices únicos ausentes")


async def _garantir_chave(db):
    config = db["cartas_config"]
    if await config.find_one({"_id": ID_CHAVE}):
        return
    if await db["cartas_resgates"].find_one({}) or await db["cartas_bonus"].find_one({}):
        # Chave nova mudaria todos os hashes e deixaria o mesmo CPF usar de novo.
        raise PreparoInvalido("chave do CPF sumiu com resgates já gravados")
    try:
        await config.insert_one({
            "_id": ID_CHAVE,
            "chave": secrets.token_hex(32),
            "criada_em": datetime.now(timezone.utc),
        })
    except DuplicateKeyError:
        pass  # outro processo criou primeiro; vale a dele


async def _ler_chave(db):
    doc = await db["cartas_config"].find_one({"_id": ID_CHAVE})
    if not doc or not doc.get("chave"):
        raise PreparoInvalido("chave do CPF ausente")
    return bytes.fromhex(doc["chave"])


async def _indice_contatos(db):
    """Contato é acessório: sem este índice o drink continua sendo liberado."""
    try:
        await db["cartas_contatos"].create_index("telefone", unique=True)
    except Exception as exc:
        # Só o tipo: a mensagem de chave repetida traz o telefone.
        log.error("cartas: índice de contatos não criado (%s)", type(exc).__name__)


def _ler_contato(dados):
    """{telefone, nome} se o cliente aceitou e informou; None se não há o que guardar."""
    telefone = dados.get("telefone")
    if dados.get("aceita_contato") is not True or telefone is None:
        return None
    if isinstance(telefone, str) and not telefone.strip():
        return None
    return {"telefone": _telefone(telefone), "nome": _texto(dados.get("nome"), 60) or None}


async def _salvar_contato(db, contato, origem, usuario, momento):
    """Chamar só depois do drink liberado. Nunca levanta erro: devolve se guardou."""
    if not contato:
        return False
    por_id, por_nome = _autor(usuario)
    muda = {"aceito_em": _utc(momento), "por_id": por_id, "por_nome": por_nome}
    so_novo = {"origem": origem}
    # Sem nome desta vez, mantém o que já estava guardado.
    (muda if contato["nome"] else so_novo)["nome"] = contato["nome"]
    for _ in range(TENTATIVAS):
        try:
            await db["cartas_contatos"].update_one(
                {"telefone": contato["telefone"]},
                {"$set": muda, "$setOnInsert": so_novo}, upsert=True)
            return True
        except DuplicateKeyError:
            continue  # outro pedido criou o mesmo telefone agora: a próxima volta atualiza
        except Exception as exc:
            log.error("cartas: contato não guardado (%s)", type(exc).__name__)
            return False
    log.error("cartas: contato não guardado (disputa repetida)")
    return False


async def _preparar(db, seed):
    cartas = db["cartas"]
    await cartas.create_index("numero", unique=True)
    await cartas.create_index("codigo_hash", unique=True)
    await db["cartas_resgates"].create_index("codigo_hash", unique=True)
    await db["cartas_resgates"].create_index("cpf_hash", unique=True)
    await db["cartas_bonus"].create_index("cpf_hash", unique=True)
    await _conferir_indices(db)
    await _garantir_chave(db)
    await _indice_contatos(db)

    lidas = _ler_seed(seed)
    if not lidas:
        if not await cartas.find_one({}):
            raise PreparoInvalido("sem seed e sem cartas no banco")
        return

    async def gravadas():
        docs = await cartas.find({}, {"numero": 1, "codigo_hash": 1}).to_list(None)
        return {d["numero"]: d["codigo_hash"] for d in docs}

    existentes = await gravadas()
    novas = [
        {"numero": n, "codigo_hash": h, "anulada": False,
         "anulada_por": None, "anulada_em": None, "motivo": None}
        for n, h in lidas if n not in existentes
    ]
    if novas:
        try:
            await cartas.insert_many(novas, ordered=False)
        except BulkWriteError as exc:
            # Repetida = outro processo inseriu junto. Qualquer outro erro é real.
            if any(e.get("code") != 11000 for e in exc.details.get("writeErrors", [])):
                raise
        existentes = await gravadas()
    divergentes = [n for n, h in lidas if existentes.get(n) != h]
    if divergentes:
        # Nunca sobrescreve: as cartas do banco continuam valendo.
        log.error("cartas: %d cartas do seed não batem com o banco (ex.: %s). "
                  "Confira se o seed é o mesmo das cartas impressas.",
                  len(divergentes), divergentes[:5])


async def preparar_cartas(db, seed=None):
    """
    Cria índices, chave e cartas. Pode rodar quantas vezes quiser: não apaga nem sobrescreve.
    Não levanta erro, para nunca derrubar o startup do sistema: devolve False e registra no
    log. O router tenta de novo sozinho e não libera nada enquanto não estiver pronto.
    """
    try:
        await _preparar(db, seed)
        return True
    except Exception as exc:
        log.error("cartas: preparação falhou (%s: %s)", type(exc).__name__, exc)
        return False


# ---------------------------------------------------------------- router

def criar_router_cartas(db, get_current_user, *, agora=None, seed=None):
    """`agora` (função que devolve datetime com fuso) e `seed` existem para testes."""
    router = APIRouter(tags=["cartas"])
    relogio = agora or (lambda: datetime.now(timezone.utc))
    trava = asyncio.Lock()
    pronto = False

    async def garantir_preparo():
        nonlocal pronto
        if pronto:
            return
        async with trava:
            if not pronto:
                if not await preparar_cartas(db, seed):
                    raise PreparoInvalido("preparação pendente")
                pronto = True

    async def corpo(request):
        # Leitura manual: o erro 422 padrão do FastAPI devolveria o CPF digitado.
        try:
            dados = await request.json()
        except (ValueError, RecursionError):
            dados = None
        if not isinstance(dados, dict):
            raise _dados_invalidos("Dados inválidos. Atualize a página e tente de novo.")
        return dados

    def faixa_e_motivo(dados, falta_motivo):
        de, ate = _inteiro(dados.get("de")), _inteiro(dados.get("ate"))
        motivo = _texto(dados.get("motivo"), 300)
        if de is None or ate is None or de < 1 or de > ate:
            raise _dados_invalidos("Informe a faixa de cartas: o primeiro e o último número.")
        if not motivo:
            raise _dados_invalidos(falta_motivo)
        return {"$gte": de, "$lte": ate}, motivo

    async def buscar_carta(codigo):
        normalizado = normalizar_codigo(codigo)
        carta = None
        if len(normalizado) == 12:
            carta = await db["cartas"].find_one({"codigo_hash": hash_codigo(normalizado)})
        if not carta:
            raise _carta_nao_existe()
        return carta

    def carta_usada(resgate, cpf_hash):
        quando = _utc(resgate["em"]).astimezone(BRASILIA).strftime("%d/%m às %H:%M")
        if resgate["cpf_hash"] == cpf_hash:
            texto = (f"Esta carta já foi registrada para este mesmo CPF em {quando}, por "
                     f"{resgate['por_nome']}. Se foi agora, o primeiro toque valeu: "
                     "entregue só 1 drink.")
        else:
            texto = f"Esta carta já foi usada em {quando}. Não entregue outro drink."
        return _erro(409, "CARTA_USADA", texto)

    @router.get("/public/cartas/{codigo}")
    async def consultar_carta(codigo: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        with _banco_protegido():
            await garantir_preparo()
            carta = await buscar_carta(codigo)
            usada = await db["cartas_resgates"].find_one({"codigo_hash": carta["codigo_hash"]})
        momento = relogio()
        if usada:
            status = "usada"
        elif carta.get("anulada"):
            status = "anulada"
        elif momento < INICIO:
            status = "aguardando"
        elif momento >= FIM:
            status = "encerrada"
        else:
            status = "valida"
        return {"numero": carta["numero"], "status": status,
                "inicio": INICIO_TEXTO, "fim": FIM_TEXTO}

    @router.post("/cartas/resgatar")
    async def resgatar_carta(request: Request, usuario=Depends(get_current_user)):
        _exigir_codigo(usuario, "cartas")
        dados = await corpo(request)
        resgates = db["cartas_resgates"]
        with _banco_protegido():
            await garantir_preparo()
            carta = await buscar_carta(dados.get("codigo"))
            if carta.get("anulada"):
                raise _carta_anulada()
            momento = relogio()
            if momento < INICIO:
                raise _erro(409, "FORA_DO_PERIODO",
                            "Ainda não começou: a retirada do drink é de 25/12/2026 a 15/01/2027.")
            if momento >= FIM:
                raise _erro(409, "FORA_DO_PERIODO",
                            "O prazo acabou: a retirada do drink foi de 25/12/2026 a 15/01/2027.")
            cpf = limpar_cpf(dados.get("cpf"))
            if not cpf:
                raise _erro(422, "CPF_INVALIDO", "CPF inválido. Confira os 11 números.")
            contato = _ler_contato(dados)

            await _conferir_indices(db)
            cpf_hash = _hash_cpf(await _ler_chave(db), cpf)
            por_id, por_nome = _autor(usuario)
            em = _utc(momento)
            em = em.replace(microsecond=em.microsecond // 1000 * 1000)  # precisão do MongoDB
            resgate = {
                "numero": carta["numero"], "codigo_hash": carta["codigo_hash"],
                "cpf_hash": cpf_hash, "cpf_mascarado": mascarar_cpf(cpf),
                "drink": _texto(dados.get("drink"), 80) or None,
                "por_id": por_id, "por_nome": por_nome, "em": em,
            }
            for _ in range(TENTATIVAS):
                resgate["_id"] = ObjectId()
                try:
                    await resgates.insert_one(resgate)
                    break
                except DuplicateKeyError:
                    # O índice já recusou. A leitura abaixo só escolhe a mensagem.
                    anterior = await resgates.find_one({"codigo_hash": carta["codigo_hash"]})
                    if anterior:
                        raise carta_usada(anterior, cpf_hash) from None
                    if await resgates.find_one({"cpf_hash": cpf_hash}):
                        raise _erro(409, "CPF_JA_USOU",
                                    "Este CPF já retirou o drink da promoção. "
                                    "É 1 drink por CPF, mesmo com outra carta.") from None
                    # O registro que barrou foi desfeito neste instante: tenta de novo.
            else:
                raise PreparoInvalido("disputa repetida")

            marcada = await db["cartas"].update_one(
                {"_id": carta["_id"], "anulada": {"$ne": True}},
                {"$set": {"resgate_id": resgate["_id"]}},
            )
            if marcada.matched_count == 0:
                await resgates.delete_one({"_id": resgate["_id"]})
                raise _carta_anulada()
        contato_salvo = await _salvar_contato(db, contato, "carta", usuario, momento)
        return {"ok": True, "numero": carta["numero"],
                "cpf_mascarado": resgate["cpf_mascarado"], "em": _iso(em),
                "contato_salvo": contato_salvo}

    @router.get("/cartas/resumo")
    async def resumo_cartas(usuario=Depends(get_current_user)):
        _exigir_codigo(usuario, "cartas")
        with _banco_protegido():
            await garantir_preparo()
            total = await db["cartas"].count_documents({})
            usadas = await db["cartas_resgates"].count_documents({})
            anuladas = await db["cartas"].count_documents({"anulada": True})
            bonus_entregues = await db["cartas_bonus"].count_documents({"retirado": True})
            contatos = await db["cartas_contatos"].count_documents({})
            ultimos = await db["cartas_resgates"].find({}).sort(
                [("em", DESCENDING), ("_id", DESCENDING)]).limit(20).to_list(20)
        return {
            "total": total, "usadas": usadas, "anuladas": anuladas,
            "disponiveis": max(0, total - usadas - anuladas),
            "bonus": {"entregues": bonus_entregues},
            "contatos": contatos,
            "ultimos": [{
                "numero": r["numero"], "cpf_mascarado": r["cpf_mascarado"],
                "drink": r.get("drink"), "por_nome": r.get("por_nome"), "em": _iso(r["em"]),
            } for r in ultimos],
        }

    @router.post("/cartas/anular")
    async def anular_cartas(request: Request, usuario=Depends(get_current_user)):
        _exigir_codigo(usuario, "cartas_gerir")
        dados = await corpo(request)
        faixa, motivo = faixa_e_motivo(dados, "Escreva o motivo da anulação.")
        por_id, por_nome = _autor(usuario)
        por, em = {"id": por_id, "nome": por_nome}, _utc(relogio())
        with _banco_protegido():
            await garantir_preparo()
            # Lê as marcas ANTES dos resgates: marca sem resgate só pode ser estorno
            # interrompido no meio, então é seguro limpá-la.
            marcadas = await db["cartas"].find(
                {"numero": faixa, "resgate_id": {"$ne": None}}).to_list(None)
            usados = await db["cartas_resgates"].find({"numero": faixa}).to_list(None)
            vivos = {r["_id"] for r in usados}
            for carta in marcadas:
                if carta["resgate_id"] not in vivos:
                    await db["cartas"].update_one(
                        {"_id": carta["_id"], "resgate_id": carta["resgate_id"]},
                        {"$set": {"resgate_id": None}})
            resultado = await db["cartas"].update_many(
                {"numero": {**faixa, "$nin": [r["numero"] for r in usados]},
                 "anulada": {"$ne": True}, "resgate_id": None},
                {"$set": {"anulada": True, "anulada_por": por, "anulada_em": em, "motivo": motivo},
                 "$push": {"historico": {"acao": "anulada", "por": por, "em": em,
                                         "motivo": motivo}}})
        return {"anuladas": resultado.modified_count}

    @router.post("/cartas/reativar")
    async def reativar_cartas(request: Request, usuario=Depends(get_current_user)):
        _exigir_codigo(usuario, "cartas_gerir")
        dados = await corpo(request)
        faixa, motivo = faixa_e_motivo(dados, "Escreva o motivo da reativação.")
        por_id, por_nome = _autor(usuario)
        with _banco_protegido():
            await garantir_preparo()
            usados = await db["cartas_resgates"].find({"numero": faixa}).to_list(None)
            # Estado e histórico mudam na mesma escrita. Os campos anulada_por, anulada_em
            # e motivo ficam como estavam: são os da última anulação.
            resultado = await db["cartas"].update_many(
                {"numero": {**faixa, "$nin": [r["numero"] for r in usados]},
                 "anulada": True, "resgate_id": None},
                {"$set": {"anulada": False},
                 "$push": {"historico": {
                     "acao": "reativada", "por": {"id": por_id, "nome": por_nome},
                     "em": _utc(relogio()), "motivo": motivo}}})
        return {"reativadas": resultado.modified_count}

    @router.post("/cartas/estornar")
    async def estornar_carta(request: Request, usuario=Depends(get_current_user)):
        _exigir_codigo(usuario, "cartas_gerir")
        dados = await corpo(request)
        numero = _inteiro(dados.get("numero"))
        motivo = _texto(dados.get("motivo"), 300)
        if numero is None:
            raise _dados_invalidos("Informe o número da carta.")
        if not motivo:
            raise _dados_invalidos("Escreva o motivo do estorno.")
        por_id, por_nome = _autor(usuario)
        nao_usada = _erro(409, "CARTA_NAO_USADA", "Esta carta não tem resgate para estornar.")
        with _banco_protegido():
            await garantir_preparo()
            if not await db["cartas"].find_one({"numero": numero}):
                raise _carta_nao_existe()
            resgate = await db["cartas_resgates"].find_one({"numero": numero})
            if not resgate:
                raise nao_usada
            # Histórico primeiro. O _id do resgate impede histórico em dobro.
            historico = {
                "_id": resgate["_id"], "numero": numero,
                "resgate": {c: resgate.get(c) for c in
                            ("cpf_mascarado", "drink", "por_id", "por_nome", "em")},
                "motivo": motivo, "estornado_por_id": por_id,
                "estornado_por_nome": por_nome, "estornado_em": _utc(relogio()),
            }
            try:
                await db["cartas_estornos"].insert_one(historico)
            except DuplicateKeyError:
                pass  # tentativa anterior parou aqui, ou toque duplo: segue para remover
            removido = await db["cartas_resgates"].delete_one({"_id": resgate["_id"]})
            await db["cartas"].update_one(
                {"numero": numero, "resgate_id": resgate["_id"]},
                {"$set": {"resgate_id": None}})
            if removido.deleted_count == 0:
                raise nao_usada
        return {"ok": True}

    # ------------------------------------------------ bônus do post com localização

    async def cpf_do_bonus(dados):
        cpf = limpar_cpf(dados.get("cpf"))
        if not cpf:
            raise _erro(422, "CPF_INVALIDO", "CPF inválido. Confira os 11 números.")
        info = await db["cartas_bonus"].index_information()
        if not any(i.get("unique") and [c[0] for c in i["key"]] == ["cpf_hash"]
                   for i in info.values()):
            raise PreparoInvalido("índice único do bônus ausente")
        return cpf, _hash_cpf(await _ler_chave(db), cpf)

    @router.post("/cartas/bonus/registrar")
    async def registrar_bonus(request: Request, usuario=Depends(get_current_user)):
        _exigir_codigo(usuario, "cartas")
        dados = await corpo(request)
        with _banco_protegido():
            await garantir_preparo()
            momento = relogio()
            if not INICIO <= momento < FIM:
                raise _erro(409, "FORA_DO_PERIODO",
                            "O bônus do post vale de 25/12/2026 a 15/01/2027.")
            cpf, cpf_hash = await cpf_do_bonus(dados)
            contato = _ler_contato(dados)
            por_id, por_nome = _autor(usuario)
            entrega = {"retirado": True, "retirado_em": _utc(momento), "retirado_por_id": por_id,
                       "retirado_por_nome": por_nome,
                       "drink": _texto(dados.get("drink"), 80) or None}
            try:
                await db["cartas_bonus"].insert_one({
                    "cpf_hash": cpf_hash, "cpf_mascarado": mascarar_cpf(cpf), **entrega})
            except DuplicateKeyError:
                # Só volta a valer se um gerente estornou; a condição garante um único vencedor.
                feito = await db["cartas_bonus"].update_one(
                    {"cpf_hash": cpf_hash, "retirado": False}, {"$set": entrega})
                if feito.matched_count == 0:
                    bonus = await db["cartas_bonus"].find_one({"cpf_hash": cpf_hash})
                    if not bonus:
                        raise PreparoInvalido("disputa no bônus") from None
                    quando = (_utc(bonus["retirado_em"]).astimezone(BRASILIA)
                              .strftime("%d/%m às %H:%M"))
                    raise _erro(409, "BONUS_JA_USADO",
                                f"Este CPF já ganhou o drink do post em {quando}, por "
                                f"{bonus['retirado_por_nome']}. É 1 por CPF.") from None
        contato_salvo = await _salvar_contato(db, contato, "post", usuario, momento)
        return {"ok": True, "cpf_mascarado": mascarar_cpf(cpf), "contato_salvo": contato_salvo}

    @router.post("/cartas/bonus/estornar")
    async def estornar_bonus(request: Request, usuario=Depends(get_current_user)):
        _exigir_codigo(usuario, "cartas_gerir")
        dados = await corpo(request)
        motivo = _texto(dados.get("motivo"), 300)
        if not motivo:
            raise _dados_invalidos("Escreva o motivo.")
        por_id, por_nome = _autor(usuario)
        with _banco_protegido():
            await garantir_preparo()
            _, cpf_hash = await cpf_do_bonus(dados)
            bonus = await db["cartas_bonus"].find_one({"cpf_hash": cpf_hash, "retirado": True})
            desfeito = bonus and await db["cartas_bonus"].update_one(
                {"cpf_hash": cpf_hash, "retirado": True, "retirado_em": bonus["retirado_em"]},
                {"$set": {"retirado": False},
                 "$push": {"historico": {
                     "acao": "estornado", "motivo": motivo, "em": _utc(relogio()),
                     "por": {"id": por_id, "nome": por_nome},
                     "retirado_em": bonus["retirado_em"],
                     "retirado_por_nome": bonus["retirado_por_nome"]}}})
            if not desfeito or desfeito.matched_count == 0:
                raise _erro(409, "BONUS_NAO_USADO", "Este CPF não tem bônus retirado para desfazer.")
        return {"ok": True}

    # ------------------------------------------------ contatos para divulgação

    @router.get("/cartas/contatos")
    async def listar_contatos(response: Response, usuario=Depends(get_current_user)):
        _exigir_codigo(usuario, "cartas_gerir")
        response.headers["Cache-Control"] = "no-store"
        with _banco_protegido():
            docs = await db["cartas_contatos"].find({}).sort(
                [("aceito_em", DESCENDING), ("_id", DESCENDING)]).to_list(None)
        return {"total": len(docs), "contatos": [{
            "telefone": d["telefone"], "nome": d.get("nome"), "origem": d.get("origem"),
            "aceito_em": _iso(d["aceito_em"]),
        } for d in docs]}

    @router.post("/cartas/contatos/remover")
    async def remover_contato(request: Request, usuario=Depends(get_current_user)):
        _exigir_codigo(usuario, "cartas_gerir")
        telefone = _telefone((await corpo(request)).get("telefone"))
        with _banco_protegido():
            # delete_many: se o índice único faltou, não sobra cópia de quem pediu para sair.
            removido = await db["cartas_contatos"].delete_many({"telefone": telefone})
        if removido.deleted_count == 0:
            raise _erro(404, "CONTATO_NAO_EXISTE", "Este telefone não está na lista.")
        return {"ok": True}

    return router
