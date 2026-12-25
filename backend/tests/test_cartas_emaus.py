"""Testes do registro das cartas (banco em memória, sem servidor nem MongoDB).

Só desenvolvimento: pip install pytest pytest-asyncio httpx mongomock-motor
Rodar: cd backend && python -m pytest tests/test_cartas_emaus.py
"""
import asyncio
import json
import logging
import os
import random
import sys
from datetime import datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from mongomock_motor import AsyncMongoMockClient
from pymongo.errors import DuplicateKeyError, OperationFailure

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cartas_emaus as ce  # noqa: E402

pytestmark = pytest.mark.asyncio

CODIGOS = [f"T3ST-A0B1-{n:04d}" for n in range(1, 31)]
SEED = [{"numero": n, "codigo_hash": ce.hash_codigo(c)} for n, c in enumerate(CODIGOS, 1)]
DENTRO = datetime(2027, 1, 2, 20, 0, tzinfo=ce.BRASILIA)


def cpf_valido(n):
    base = f"{n:09d}"
    for _ in range(2):
        resto = sum(int(d) * (len(base) + 1 - i) for i, d in enumerate(base)) * 10 % 11
        base += str(resto % 10)
    return base


CPF = "52998224725"
CPF_PONTUADO = "529.982.247-25"
CPFS = [cpf_valido(123456700 + n) for n in range(30)]


class ColecaoLenta:
    """Cede a vez antes e depois de cada operação, para embaralhar pedidos simultâneos.
    Também permite rodar um gancho ou falhar numa operação específica."""

    def __init__(self, real, nome, banco):
        self._real, self._nome, self._banco = real, nome, banco

    def __getattr__(self, op):
        original = getattr(self._real, op)
        if op in ("find", "with_options", "name"):
            return original

        async def chamada(*args, **kwargs):
            for _ in range(random.randint(0, 4)):
                await asyncio.sleep(0)
            gancho = self._banco.antes.get((self._nome, op))
            if gancho:
                await gancho()
            self._banco.operacoes.append((self._nome, op))
            resultado = await original(*args, **kwargs)
            for _ in range(random.randint(0, 4)):
                await asyncio.sleep(0)
            return resultado
        return chamada


class BancoLento:
    def __init__(self, real):
        self.real, self.antes, self.operacoes = real, {}, []

    def __getitem__(self, nome):
        return ColecaoLenta(self.real[nome], nome, self)


@pytest_asyncio.fixture
async def amb():
    real = AsyncMongoMockClient()["teste"]
    banco = BancoLento(real)
    a = SimpleNamespace(real=real, db=banco, agora=DENTRO,
                        usuario={"id": "u1", "name": "Ana", "role": "admin"})

    async def usuario():
        return a.usuario

    app = FastAPI()
    app.include_router(ce.criar_router_cartas(banco, usuario, agora=lambda: a.agora, seed=SEED),
                       prefix="/api")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://teste/api") as cliente:
        a.http = cliente
        a.resgatar = lambda codigo=CODIGOS[0], cpf=CPF, **extra: cliente.post(
            "/cartas/resgatar", json={"codigo": codigo, "cpf": cpf, **extra})
        a.anular = lambda de, ate, motivo="extravio": cliente.post(
            "/cartas/anular", json={"de": de, "ate": ate, "motivo": motivo})
        a.reativar = lambda de, ate, motivo="faixa errada": cliente.post(
            "/cartas/reativar", json={"de": de, "ate": ate, "motivo": motivo})
        a.estornar = lambda numero, motivo="engano": cliente.post(
            "/cartas/estornar", json={"numero": numero, "motivo": motivo})
        a.status = lambda codigo=CODIGOS[0]: cliente.get(f"/public/cartas/{codigo}")
        yield a


def assert_erro(resposta, http, codigo):
    assert resposta.status_code == http, resposta.text
    detalhe = resposta.json()["detail"]
    assert set(detalhe) == {"codigo", "mensagem"}
    assert detalhe["codigo"] == codigo and detalhe["mensagem"]


async def despejo(real):
    tudo = {}
    for nome in await real.list_collection_names():
        tudo[nome] = await real[nome].find({}).to_list(None)
    return json.dumps(tudo, default=str, ensure_ascii=False)


# ------------------------------------------------------------ CPF

@pytest.mark.parametrize("cpf", [
    "", None, 52998224725, [], "529982247", "52998224724", "52998224715", "529982247250",
    "5299822472a", "٥٢٩٩٨٢٢٤٧٢٥", *[str(d) * 11 for d in range(10)]])
async def test_cpf_invalido(amb, cpf):
    assert_erro(await amb.resgatar(cpf=cpf), 422, "CPF_INVALIDO")
    assert await amb.real.cartas_resgates.count_documents({}) == 0


async def test_cpf_com_e_sem_pontuacao_sao_o_mesmo(amb):
    r = await amb.resgatar(cpf=CPF_PONTUADO, drink="Soda")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "numero": 1, "cpf_mascarado": "***.982.247-**",
                        "em": "2027-01-02T23:00:00Z", "contato_salvo": False}
    assert_erro(await amb.resgatar(CODIGOS[1], CPF), 409, "CPF_JA_USOU")


async def test_cpf_com_digito_verificador_zero(amb):
    cpf = next(c for c in map(cpf_valido, range(1000, 2000)) if c.endswith("0"))
    assert (await amb.resgatar(cpf=cpf)).status_code == 200


async def test_cpf_completo_ausente_do_banco_das_respostas_e_do_log(amb, caplog):
    caplog.set_level(logging.DEBUG)
    respostas = [
        await amb.resgatar(cpf=CPF_PONTUADO, drink=f"Soda {CPF_PONTUADO}"),
        await amb.resgatar(cpf=CPF),
        await amb.resgatar(CODIGOS[1], CPF),
        await amb.estornar(1, f"cliente {CPF} desistiu"),
        await amb.anular(5, 6, f"pedido do {CPF_PONTUADO}"),
        await amb.reativar(5, 6, f"pedido do {CPF}"),
        await amb.resgatar(CODIGOS[2], CPF),
        await amb.http.get("/cartas/resumo"),
        await amb.http.post("/cartas/resgatar", json=[CPF]),
        await amb.http.post("/cartas/resgatar", content=f'{{"cpf": "{CPF}"'),
    ]
    banco = await despejo(amb.real)
    assert "982.247" in banco and "[CPF removido]" in banco  # o despejo enxerga os dados
    for texto in [banco, caplog.text, *(r.text for r in respostas)]:
        assert CPF not in texto and CPF_PONTUADO not in texto


# ------------------------------------------------------------ período

@pytest.mark.parametrize("agora, status", [
    ("2026-12-24T23:59:59.999-03:00", "aguardando"),
    ("2026-12-25T02:59:59+00:00", "aguardando"),
    ("2026-12-25T03:00:00+00:00", "valida"),
    ("2026-12-28T20:00:00-03:00", "valida"),
    ("2027-01-16T01:59:59.999-03:00", "valida"),
    ("2027-01-16T02:00:00-03:00", "encerrada")])
async def test_limites_do_periodo(amb, agora, status):
    amb.agora = datetime.fromisoformat(agora)
    r = await amb.status()
    assert r.json() == {"numero": 1, "status": status,
                        "inicio": "2026-12-25", "fim": "2027-01-15"}
    r = await amb.resgatar()
    if status == "valida":
        assert r.status_code == 200
    else:
        assert_erro(r, 409, "FORA_DO_PERIODO")


# ------------------------------------------------------------ perfis

@pytest.mark.parametrize("perfil, equipe, gestao", [
    ("superadmin", True, True), ("admin", True, True), ("cashier", True, False),
    ("waiter", True, False), ("bar", True, False), ("kitchen", False, False),
    ("", False, False), (None, False, False)])
async def test_perfis(amb, perfil, equipe, gestao):
    amb.usuario = {"id": "x", "name": "X", "role": perfil}
    for pedido, pode in [(amb.resgatar(), equipe), (amb.http.get("/cartas/resumo"), equipe),
                         (amb.anular(9, 9), gestao), (amb.reativar(9, 9), gestao)]:
        r = await pedido
        if pode:
            assert r.status_code == 200
        else:
            assert_erro(r, 403, "SEM_PERMISSAO")
    r = await amb.estornar(1)
    assert r.status_code == 200 if gestao else r.status_code == 403


async def test_usuario_como_objeto(amb):
    amb.usuario = SimpleNamespace(id=7, name="Beto", role=SimpleNamespace(value="cashier"))
    assert (await amb.resgatar()).status_code == 200
    doc = await amb.real.cartas_resgates.find_one({})
    assert (doc["por_id"], doc["por_nome"]) == ("7", "Beto")


# ------------------------------------------------------------ código

@pytest.mark.parametrize("digitado", [
    "ABCD-1010-1111", "abcd10101111", "abcd-IOLO-ilIL", " ABCD 1o1o l1i1 "])
async def test_codigo_com_letras_parecidas_e_hifens(digitado):
    assert ce.normalizar_codigo(digitado) == "ABCD10101111"


async def test_codigo_digitado_com_o_i_l_resgata(amb):
    # Carta 1: T3ST-A0B1-0001
    assert (await amb.status("t3st-aobl-oooi")).json()["numero"] == 1
    assert (await amb.resgatar("t3st aoBI OOOL")).json()["numero"] == 1


@pytest.mark.parametrize("codigo", ["ZZZZ-ZZZZ-ZZZZ", "123", "", None, 5, {"$ne": 1}, "A" * 500])
async def test_carta_nao_existe(amb, codigo):
    assert_erro(await amb.resgatar(codigo), 404, "CARTA_NAO_EXISTE")
    if codigo and isinstance(codigo, str):
        assert_erro(await amb.status(codigo), 404, "CARTA_NAO_EXISTE")


# ------------------------------------------------------------ uso único

async def test_carta_repetida(amb):
    assert (await amb.resgatar()).status_code == 200
    r = await amb.resgatar(cpf=CPFS[0])
    assert_erro(r, 409, "CARTA_USADA")
    assert "mesmo CPF" not in r.json()["detail"]["mensagem"]


async def test_toque_duplo_explica(amb):
    assert (await amb.resgatar()).status_code == 200
    r = await amb.resgatar(cpf=CPF_PONTUADO)
    assert_erro(r, 409, "CARTA_USADA")
    assert "mesmo CPF em 02/01 às 20:00, por Ana" in r.json()["detail"]["mensagem"]


async def test_20_resgates_simultaneos_da_mesma_carta(amb):
    rs = await asyncio.gather(*(amb.resgatar(cpf=c) for c in CPFS[:20]))
    assert sorted(r.status_code for r in rs) == [200] + [409] * 19
    assert {r.json()["detail"]["codigo"] for r in rs if r.status_code == 409} == {"CARTA_USADA"}
    assert await amb.real.cartas_resgates.count_documents({}) == 1


async def test_20_resgates_simultaneos_do_mesmo_cpf(amb):
    rs = await asyncio.gather(*(amb.resgatar(c) for c in CODIGOS[:20]))
    assert sorted(r.status_code for r in rs) == [200] + [409] * 19
    assert {r.json()["detail"]["codigo"] for r in rs if r.status_code == 409} == {"CPF_JA_USOU"}
    assert await amb.real.cartas_resgates.count_documents({}) == 1


async def test_resgate_insere_sem_consultar_resgates_antes(amb):
    await amb.status()
    amb.db.operacoes.clear()
    assert (await amb.resgatar()).status_code == 200
    ops = [op for nome, op in amb.db.operacoes if nome == "cartas_resgates"]
    assert ops == ["index_information", "insert_one"]


# ------------------------------------------------------------ falhar fechado

async def test_sem_poder_criar_indice_nao_resgata(amb):
    async def falha():
        raise OperationFailure("cota do banco")
    amb.db.antes[("cartas_resgates", "create_index")] = falha
    assert_erro(await amb.resgatar(), 503, "INDISPONIVEL")
    assert await amb.real.cartas_resgates.count_documents({}) == 0
    amb.db.antes.clear()  # o banco voltou: o módulo se recupera sozinho
    assert (await amb.resgatar()).status_code == 200


@pytest.mark.parametrize("campo", ["codigo_hash", "cpf_hash"])
async def test_indice_apagado_depois_nao_resgata(amb, campo):
    await amb.status()
    await amb.real.cartas_resgates.drop_index(f"{campo}_1")
    assert_erro(await amb.resgatar(), 503, "INDISPONIVEL")
    assert await amb.real.cartas_resgates.count_documents({}) == 0


async def test_chave_perdida_com_resgates_falha_fechado(amb):
    assert (await amb.resgatar()).status_code == 200
    await amb.real.cartas_config.delete_many({})
    assert_erro(await amb.resgatar(CODIGOS[1]), 503, "INDISPONIVEL")
    assert await ce.preparar_cartas(amb.real, SEED) is False
    assert await amb.real.cartas_config.count_documents({}) == 0


# ------------------------------------------------------------ anular

async def test_anular_faixa_nao_toca_em_usada(amb):
    await amb.resgatar(CODIGOS[2])
    assert (await amb.anular(2, 5)).json() == {"anuladas": 3}
    assert (await amb.anular("2", "5")).json() == {"anuladas": 0}
    assert (await amb.status(CODIGOS[1])).json()["status"] == "anulada"
    assert (await amb.status(CODIGOS[2])).json()["status"] == "usada"
    assert_erro(await amb.resgatar(CODIGOS[1], CPFS[0]), 409, "CARTA_ANULADA")
    doc = await amb.real.cartas.find_one({"numero": 2})
    assert doc["anulada_por"]["nome"] == "Ana" and doc["motivo"] == "extravio"


@pytest.mark.parametrize("de, ate, motivo", [
    (5, 2, "x"), (0, 3, "x"), (None, 3, "x"), (True, 3, "x"), (1, 3, "  "), (1, 3, None)])
async def test_anular_dados_invalidos(amb, de, ate, motivo):
    assert_erro(await amb.anular(de, ate, motivo), 422, "DADOS_INVALIDOS")
    assert_erro(await amb.reativar(de, ate, motivo), 422, "DADOS_INVALIDOS")


async def test_anulacao_no_meio_do_resgate_vence_e_libera_o_cpf(amb):
    await amb.status()

    async def anula():
        amb.db.antes.clear()
        assert (await amb.anular(1, 1)).json() == {"anuladas": 1}
    amb.db.antes[("cartas_resgates", "insert_one")] = anula
    assert_erro(await amb.resgatar(), 409, "CARTA_ANULADA")
    assert await amb.real.cartas_resgates.count_documents({}) == 0
    assert (await amb.resgatar(CODIGOS[1])).status_code == 200


async def test_anulacao_entre_o_insert_e_a_marca_nao_toca_na_carta(amb):
    await amb.status()

    async def anula():
        amb.db.antes.clear()
        assert (await amb.anular(1, 1)).json() == {"anuladas": 0}
    amb.db.antes[("cartas", "update_one")] = anula
    assert (await amb.resgatar()).status_code == 200


async def test_resgate_no_meio_da_anulacao_nao_e_anulado(amb):
    """O resgate entra depois que a anulação já leu a lista de usadas."""
    await amb.status()

    async def resgata():
        amb.db.antes.clear()
        assert (await amb.resgatar()).status_code == 200
    amb.db.antes[("cartas", "update_many")] = resgata
    assert (await amb.anular(1, 1)).json() == {"anuladas": 0}
    assert (await amb.status()).json()["status"] == "usada"


# ------------------------------------------------------------ reativar

async def test_reativar_devolve_a_carta_e_guarda_todo_o_historico(amb):
    await amb.anular(1, 4)
    amb.usuario = {"id": "u2", "name": "Beto", "role": "superadmin"}
    amb.agora = DENTRO + timedelta(hours=1)
    assert (await amb.reativar(2, 30)).json() == {"reativadas": 3}
    assert (await amb.reativar(2, 30)).json() == {"reativadas": 0}
    assert (await amb.status(CODIGOS[0])).json()["status"] == "anulada"
    assert (await amb.status(CODIGOS[1])).json()["status"] == "valida"
    resumo = (await amb.http.get("/cartas/resumo")).json()
    assert (resumo["anuladas"], resumo["disponiveis"]) == (1, 29)

    doc = await amb.real.cartas.find_one({"numero": 2})
    assert (doc["anulada_por"]["nome"], doc["motivo"]) == ("Ana", "extravio")
    assert [(h["acao"], h["por"]["nome"], h["motivo"], ce._iso(h["em"]))
            for h in doc["historico"]] == [
        ("anulada", "Ana", "extravio", "2027-01-02T23:00:00Z"),
        ("reativada", "Beto", "faixa errada", "2027-01-03T00:00:00Z")]

    assert (await amb.anular(2, 2, "agora sim")).json() == {"anuladas": 1}
    doc = await amb.real.cartas.find_one({"numero": 2})
    assert [h["motivo"] for h in doc["historico"]] == ["extravio", "faixa errada", "agora sim"]
    assert (await amb.resgatar(CODIGOS[2])).status_code == 200


async def test_reativar_nao_mexe_em_usada_nem_em_carta_nunca_anulada(amb):
    await amb.resgatar()
    antes = await despejo(amb.real)
    assert (await amb.reativar(1, 30)).json() == {"reativadas": 0}
    assert await despejo(amb.real) == antes


async def test_reativar_pula_carta_com_resgate_preso(amb):
    """Servidor caiu antes de desfazer: carta anulada com resgate. Só o estorno libera."""
    await amb.resgatar()
    await amb.real.cartas.update_one({"numero": 1}, {"$set": {"anulada": True, "resgate_id": None}})
    assert (await amb.reativar(1, 1)).json() == {"reativadas": 0}
    assert (await amb.estornar(1)).json() == {"ok": True}
    assert (await amb.reativar(1, 1)).json() == {"reativadas": 1}
    assert (await amb.resgatar()).status_code == 200


async def test_corrida_embaralhada_anular_e_resgatar(amb):
    vistos = set()
    for i, codigo in enumerate(CODIGOS):
        r, a = await asyncio.gather(amb.resgatar(codigo, CPFS[i]), amb.anular(i + 1, i + 1))
        usado = await amb.real.cartas_resgates.count_documents({"numero": i + 1})
        carta = await amb.real.cartas.find_one({"numero": i + 1})
        # Exatamente um dos dois vence, e a resposta bate com o banco.
        assert usado + carta["anulada"] == 1
        assert (r.status_code == 200) == bool(usado)
        assert a.json()["anuladas"] == int(carta["anulada"])
        vistos.add(r.status_code)
    assert vistos <= {200, 409}


# ------------------------------------------------------------ estornar

async def test_estornar_guarda_historico_e_libera(amb):
    await amb.resgatar(drink="Soda")
    amb.db.operacoes.clear()
    assert (await amb.estornar(1)).json() == {"ok": True}
    escritas = [o for o in amb.db.operacoes if o[1] in ("insert_one", "delete_one")]
    assert escritas == [("cartas_estornos", "insert_one"), ("cartas_resgates", "delete_one")]
    h = await amb.real.cartas_estornos.find_one({})
    assert (h["numero"], h["motivo"], h["resgate"]["drink"], h["estornado_por_nome"]) == (
        1, "engano", "Soda", "Ana")
    assert (await amb.status()).json()["status"] == "valida"
    assert (await amb.resgatar()).status_code == 200


async def test_estornar_sem_historico_nao_remove(amb):
    await amb.resgatar()

    async def falha():
        raise OperationFailure("disco cheio")
    amb.db.antes[("cartas_estornos", "insert_one")] = falha
    assert_erro(await amb.estornar(1), 503, "INDISPONIVEL")
    assert (await amb.status()).json()["status"] == "usada"


async def test_estorno_interrompido_pode_ser_repetido(amb):
    await amb.resgatar()

    async def falha():
        raise OperationFailure("queda")
    amb.db.antes[("cartas_resgates", "delete_one")] = falha
    assert_erro(await amb.estornar(1), 503, "INDISPONIVEL")
    amb.db.antes.clear()
    amb.db.antes[("cartas", "update_one")] = falha  # cai antes de limpar a marca
    assert_erro(await amb.estornar(1), 503, "INDISPONIVEL")
    amb.db.antes.clear()
    assert await amb.real.cartas_estornos.count_documents({}) == 1
    assert (await amb.anular(1, 1)).json() == {"anuladas": 1}  # marca velha não atrapalha


async def test_estornos_simultaneos_um_so_vence(amb):
    await amb.resgatar()
    rs = await asyncio.gather(*(amb.estornar(1) for _ in range(5)))
    assert sorted(r.status_code for r in rs) == [200] + [409] * 4
    assert await amb.real.cartas_estornos.count_documents({}) == 1


async def test_estornar_erros(amb):
    assert_erro(await amb.estornar(1), 409, "CARTA_NAO_USADA")
    assert_erro(await amb.estornar(999), 404, "CARTA_NAO_EXISTE")
    assert_erro(await amb.estornar(None), 422, "DADOS_INVALIDOS")
    assert_erro(await amb.estornar(1, ""), 422, "DADOS_INVALIDOS")


# ------------------------------------------------------------ consulta e resumo

async def test_resposta_publica_sem_cpf(amb):
    await amb.resgatar()
    r = await amb.status()
    assert r.json() == {"numero": 1, "status": "usada",
                        "inicio": "2026-12-25", "fim": "2027-01-15"}
    assert "982" not in r.text and "cpf" not in r.text.lower()
    assert r.headers["cache-control"] == "no-store"


async def test_resumo(amb):
    for i in range(22):
        amb.agora = DENTRO + timedelta(minutes=i)
        assert (await amb.resgatar(CODIGOS[i], CPFS[i], drink="Soda")).status_code == 200
    await amb.anular(29, 30)
    r = (await amb.http.get("/cartas/resumo")).json()
    assert (r["total"], r["usadas"], r["anuladas"], r["disponiveis"]) == (30, 22, 2, 6)
    assert [u["numero"] for u in r["ultimos"]] == list(range(22, 2, -1))
    assert set(r["ultimos"][0]) == {"numero", "cpf_mascarado", "drink", "por_nome", "em"}
    assert r["ultimos"][0]["em"].endswith("Z")


# ------------------------------------------------------------ preparação

async def test_preparar_duas_vezes_nao_apaga_nada(amb):
    assert await ce.preparar_cartas(amb.real, SEED)
    await amb.resgatar()
    await amb.anular(2, 2)
    antes = await despejo(amb.real)
    assert await ce.preparar_cartas(amb.real, SEED)
    assert await despejo(amb.real) == antes


async def test_preparar_simultaneo_e_preguicoso(amb):
    rs = await asyncio.gather(*(amb.status(c) for c in CODIGOS),
                              *(ce.preparar_cartas(amb.db, SEED) for _ in range(5)))
    assert all(r.status_code == 200 for r in rs[:30]) and all(rs[30:])
    assert await amb.real.cartas.count_documents({}) == 30
    assert await amb.real.cartas_config.count_documents({}) == 1


async def test_preparar_completa_seed_parcial_e_nao_sobrescreve(amb, caplog):
    assert await ce.preparar_cartas(amb.real, SEED[:10])
    trocado = [{"numero": 1, "codigo_hash": "a" * 64}, *SEED[1:]]
    assert await ce.preparar_cartas(amb.real, trocado)
    assert "não batem" in caplog.text
    assert await amb.real.cartas.count_documents({}) == 30
    assert (await amb.real.cartas.find_one({"numero": 1}))["codigo_hash"] == SEED[0]["codigo_hash"]


@pytest.mark.parametrize("seed", [
    [], "/nao/existe.json", [{"numero": 1}], [{"numero": 1, "codigo_hash": "x"}],
    [SEED[0], SEED[0]]])
async def test_seed_ruim_sem_cartas_nao_prepara(seed):
    assert await ce.preparar_cartas(AsyncMongoMockClient()["vazio"], seed) is False


async def test_seed_por_arquivo(tmp_path):
    arquivo = tmp_path / "seed.json"
    arquivo.write_text(json.dumps(SEED), encoding="utf-8")
    db = AsyncMongoMockClient()["arquivo"]
    assert await ce.preparar_cartas(db, arquivo)
    assert await db.cartas.count_documents({}) == 30


# ---------------------------------------------------------------- bônus do post

NATAL = datetime(2026, 12, 25, 21, 0, tzinfo=ce.BRASILIA)


def bonus(a, acao="registrar", cpf=CPF, **extra):
    return a.http.post(f"/cartas/bonus/{acao}", json={"cpf": cpf, **extra})


async def test_bonus_e_na_hora_um_por_cpf_e_nao_gasta_a_carta(amb):
    amb.agora = NATAL
    r = await bonus(amb)
    assert r.status_code == 200 and r.json() == {
        "ok": True, "cpf_mascarado": "***.982.247-**", "contato_salvo": False}
    amb.agora = DENTRO
    r = await bonus(amb, cpf=CPF_PONTUADO)
    assert_erro(r, 409, "BONUS_JA_USADO")
    assert "25/12 às 21:00, por Ana" in r.json()["detail"]["mensagem"]
    assert (await amb.resgatar()).status_code == 200  # o drink da carta continua valendo
    resumo = (await amb.http.get("/cartas/resumo")).json()
    assert resumo["bonus"] == {"entregues": 1} and resumo["usadas"] == 1
    assert CPF not in await despejo(amb.real)


async def test_bonus_limites_do_periodo(amb):
    um = timedelta(seconds=1)
    for n, (quando, ok) in enumerate([(ce.INICIO - um, 0), (ce.INICIO, 1), (ce.FIM - um, 1), (ce.FIM, 0)]):
        amb.agora = quando
        r = await bonus(amb, cpf=CPFS[n])
        if ok:
            assert r.status_code == 200
        else:
            assert_erro(r, 409, "FORA_DO_PERIODO")


async def test_bonus_simultaneo_libera_um_inclusive_depois_do_estorno(amb):
    for _ in range(2):
        r = await asyncio.gather(*[bonus(amb) for _ in range(20)])
        assert sorted(x.status_code for x in r) == [200] + [409] * 19
        assert (await bonus(amb, "estornar", motivo="engano")).status_code == 200


async def test_bonus_perfis_cpf_e_estorno(amb):
    amb.usuario = {"id": "k", "name": "Leo", "role": "kitchen"}
    assert_erro(await bonus(amb), 403, "SEM_PERMISSAO")
    amb.usuario = {"id": "g", "name": "Bia", "role": "waiter"}
    assert_erro(await bonus(amb, cpf="11111111111"), 422, "CPF_INVALIDO")
    assert (await bonus(amb)).status_code == 200
    assert_erro(await bonus(amb, "estornar", motivo="engano"), 403, "SEM_PERMISSAO")
    amb.usuario = {"id": "a", "name": "Ana", "role": "admin"}
    assert_erro(await bonus(amb, "estornar"), 422, "DADOS_INVALIDOS")
    assert (await bonus(amb, "estornar", motivo="engano")).status_code == 200
    assert_erro(await bonus(amb, "estornar", motivo="engano"), 409, "BONUS_NAO_USADO")
    assert (await bonus(amb)).status_code == 200


async def test_bonus_protege_a_chave_do_cpf(amb):
    assert (await bonus(amb)).status_code == 200
    await amb.real["cartas_config"].delete_many({})
    assert await ce.preparar_cartas(amb.real, SEED) is False


# ---------------------------------------------------------------- contato (telefone)

FONE = "16976048683"
ACEITE = {"telefone": "(16) 97604-8683", "nome": "Lia", "aceita_contato": True}
ORIGENS = pytest.mark.parametrize("origem", ["carta", "post"])


def pedir(a, origem, n=0, **extra):
    return (a.resgatar(CODIGOS[n], CPFS[n], **extra) if origem == "carta"
            else bonus(a, cpf=CPFS[n], **extra))


async def gastos(a):
    return (await a.real.cartas_resgates.count_documents({})
            + await a.real.cartas_bonus.count_documents({}))


@ORIGENS
@pytest.mark.parametrize("extra", [
    {}, {"aceita_contato": True}, {"aceita_contato": True, "telefone": "  "},
    {"telefone": FONE, "nome": "Lia"}, {"telefone": FONE, "aceita_contato": False},
    {"telefone": FONE, "aceita_contato": "true"}, {"telefone": FONE, "aceita_contato": 1},
    {"telefone": "123", "aceita_contato": False}])
async def test_sem_telefone_ou_sem_aceite_libera_e_nao_guarda(amb, origem, extra):
    r = await pedir(amb, origem, **extra)
    assert r.status_code == 200 and r.json()["contato_salvo"] is False
    assert await amb.real.cartas_contatos.count_documents({}) == 0
    assert FONE not in await despejo(amb.real)


@ORIGENS
@pytest.mark.parametrize("telefone", ["123", "(00) 97604-8683", "abc", 16976048683, {"$ne": 1}])
async def test_aceite_com_telefone_invalido_nao_gasta_nada(amb, origem, telefone):
    r = await pedir(amb, origem, telefone=telefone, aceita_contato=True)
    assert_erro(r, 422, "TELEFONE_INVALIDO")
    assert await gastos(amb) == 0
    assert await amb.real.cartas_contatos.count_documents({}) == 0
    r = await pedir(amb, origem, **ACEITE)  # corrigiu: mesma carta e mesmo CPF valem
    assert r.status_code == 200 and r.json()["contato_salvo"] is True


@ORIGENS
async def test_contato_guardado_sem_nada_do_cpf_nem_da_carta(amb, origem):
    r = await pedir(amb, origem, **{**ACEITE, "nome": f"  Lia  {CPFS[0]} " + "x" * 80})
    assert r.status_code == 200 and r.json()["contato_salvo"] is True
    doc = await amb.real.cartas_contatos.find_one({})
    assert set(doc) == {"_id", "telefone", "nome", "origem", "aceito_em", "por_id", "por_nome"}
    assert (doc["telefone"], doc["origem"], doc["por_id"], doc["por_nome"]) == (
        FONE, origem, "u1", "Ana")
    assert doc["nome"].startswith("Lia [CPF removido] x") and len(doc["nome"]) == 60
    assert ce._iso(doc["aceito_em"]) == "2027-01-02T23:00:00Z"
    gasto = await amb.real[
        "cartas_resgates" if origem == "carta" else "cartas_bonus"].find_one({})
    texto = json.dumps(doc, default=str)
    for proibido in (CPFS[0], gasto["cpf_hash"], gasto["cpf_mascarado"], SEED[0]["codigo_hash"]):
        assert proibido not in texto
    assert FONE not in json.dumps(gasto, default=str)


async def test_mesmo_telefone_em_formatos_diferentes_atualiza_sem_duplicar(amb):
    formatos = ["(16) 97604-8683", "+55 16 97604-8683", "5516976048683", FONE]
    for i, (telefone, nome) in enumerate(zip(formatos, ["Lia", "Lia Souza", "", None])):
        amb.agora = DENTRO + timedelta(hours=i)
        r = await pedir(amb, "post" if i else "carta", i,
                        telefone=telefone, nome=nome, aceita_contato=True)
        assert r.json()["contato_salvo"] is True
    lista = (await amb.http.get("/cartas/contatos")).json()
    assert lista == {"total": 1, "contatos": [{
        "telefone": FONE, "nome": "Lia Souza", "origem": "carta",
        "aceito_em": "2027-01-03T02:00:00Z"}]}


async def test_mesmo_telefone_ao_mesmo_tempo_nao_duplica(amb):
    rs = await asyncio.gather(*(pedir(amb, "carta", n, **ACEITE) for n in range(20)))
    assert all(r.status_code == 200 and r.json()["contato_salvo"] for r in rs)
    assert await amb.real.cartas_contatos.count_documents({}) == 1
    indices = await amb.real.cartas_contatos.index_information()
    assert indices["telefone_1"]["unique"] is True


async def test_disputa_no_contato_tenta_de_novo(amb):
    async def repetida():
        amb.db.antes.clear()
        raise DuplicateKeyError("dup key")
    amb.db.antes[("cartas_contatos", "update_one")] = repetida
    assert (await pedir(amb, "carta", **ACEITE)).json()["contato_salvo"] is True


async def test_drink_recusado_nao_guarda_contato(amb):
    assert (await amb.resgatar()).status_code == 200
    assert_erro(await amb.resgatar(**ACEITE), 409, "CARTA_USADA")
    assert (await bonus(amb)).status_code == 200
    assert_erro(await bonus(amb, **ACEITE), 409, "BONUS_JA_USADO")
    assert await amb.real.cartas_contatos.count_documents({}) == 0


@ORIGENS
@pytest.mark.parametrize("erro", [
    OperationFailure(f"falha {FONE}"), DuplicateKeyError(f"dup key {FONE}"),
    RuntimeError(f"queda {FONE}")])
async def test_falha_ao_guardar_contato_mantem_o_drink(amb, caplog, origem, erro):
    caplog.set_level(logging.DEBUG)

    async def falha():
        raise erro
    amb.db.antes[("cartas_contatos", "update_one")] = falha
    r = await pedir(amb, origem, **ACEITE)
    assert r.status_code == 200 and r.json()["contato_salvo"] is False
    assert await gastos(amb) == 1
    assert "contato não guardado" in caplog.text and FONE not in caplog.text


async def test_indice_de_contatos_falhou_e_o_drink_sai(amb, caplog):
    async def falha():
        raise OperationFailure(f"E11000 dup key: {FONE}")
    amb.db.antes[("cartas_contatos", "create_index")] = falha
    r = await pedir(amb, "carta", **ACEITE)
    assert r.status_code == 200 and r.json()["contato_salvo"] is True
    assert "índice de contatos não criado" in caplog.text and FONE not in caplog.text


@pytest.mark.parametrize("perfil, pode", [
    ("superadmin", True), ("admin", True), ("cashier", False), ("waiter", False),
    ("bar", False), ("kitchen", False), (None, False)])
async def test_contatos_perfis(amb, perfil, pode):
    assert (await pedir(amb, "carta", **ACEITE)).status_code == 200
    amb.usuario = {"id": "x", "name": "X", "role": perfil}
    lista = await amb.http.get("/cartas/contatos")
    remocao = await amb.http.post("/cartas/contatos/remover", json={"telefone": FONE})
    if pode:
        assert lista.json()["total"] == 1 and lista.headers["cache-control"] == "no-store"
        assert remocao.json() == {"ok": True}
    else:
        assert_erro(lista, 403, "SEM_PERMISSAO")
        assert_erro(remocao, 403, "SEM_PERMISSAO")
    assert await amb.real.cartas_contatos.count_documents({}) == (0 if pode else 1)


async def test_contatos_ordem_resumo_e_remocao(amb):
    for n, telefone in enumerate(["16976048683", "16976048684", "1633720000"]):
        amb.agora = DENTRO + timedelta(minutes=n)
        await pedir(amb, "carta", n, telefone=telefone, aceita_contato=True)
    lista = (await amb.http.get("/cartas/contatos")).json()["contatos"]
    assert [c["telefone"] for c in lista] == ["1633720000", "16976048684", "16976048683"]
    assert (await amb.http.get("/cartas/resumo")).json()["contatos"] == 3

    def remover(telefone):
        return amb.http.post("/cartas/contatos/remover", json={"telefone": telefone})
    assert (await remover("+55 (16) 97604-8683")).json() == {"ok": True}
    assert_erro(await remover(FONE), 404, "CONTATO_NAO_EXISTE")
    assert_erro(await remover("12"), 422, "TELEFONE_INVALIDO")
    assert_erro(await remover(None), 422, "TELEFONE_INVALIDO")
    assert (await amb.http.get("/cartas/resumo")).json()["contatos"] == 2
    assert await gastos(amb) == 3  # sair da lista não mexe no drink


async def test_telefone_fora_do_log(amb, caplog):
    caplog.set_level(logging.DEBUG)
    await pedir(amb, "carta", **ACEITE)
    await pedir(amb, "post", **ACEITE)
    await pedir(amb, "carta", 1, telefone=FONE + "99", aceita_contato=True)
    await amb.http.get("/cartas/contatos")
    await amb.http.post("/cartas/contatos/remover", json={"telefone": FONE})
    assert "cartas/contatos" in caplog.text  # o log está sendo capturado
    for trecho in (FONE, "97604-8683", "976048683"):
        assert trecho not in caplog.text
