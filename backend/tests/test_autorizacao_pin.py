"""Autorização das ações protegidas só com PIN (autorizacao.py).

Teste OFFLINE (banco falso em memória, sem servidor e sem rede).
Rodar: cd backend && python -m pytest tests/test_autorizacao_pin.py
"""
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone

import pytest

import autorizacao
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for
from _pin import PIN, pin_hash

SENHA = "senha-forte-123"
HASH = server.get_password_hash(SENHA)
PIN2 = "7306"


def usuario(uid, role, **extra):
    return {"id": uid, "name": uid.title(), "email": f"{uid}@x", "role": role, "is_active": True, "password": HASH, **extra}


def comanda(oid="o1", **extra):
    return {"id": oid, "is_closed": False, "status": "pending", "source": "salon", "table_number": 4,
            "billing_version": 1, "subtotal": 60.0, "service_fee": 6.0, "total": 66.0, "service_fee_percentage": 10,
            "items": [{"id": "i1", "product_id": "p1", "product_name": "Sansão", "quantity": 2, "unit_price": 30.0,
                       "status": "pending", "type": "food"}], **extra}


class Sio:
    def __init__(self):
        self.eventos = []

    async def emit(self, event, data=None, room=None, **kw):
        self.eventos.append((event, data, room))


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [usuario("ana", "admin"), usuario("sol", "superadmin"), usuario("caixa", "cashier"),
                        usuario("garcom", "waiter"), usuario("cozinha", "kitchen")]
    fake.orders.docs.append(comanda())
    fake.cash_registers.docs.append({"id": "cx", "is_open": True, "withdrawals": 0, "total_sales": 0})
    monkeypatch.setattr(server, "db", fake)
    fake.sio = Sio()
    monkeypatch.setattr(server.sio, "emit", fake.sio.emit)
    return fake


def doc(db, uid):
    return next(u for u in db.users.docs if u["id"] == uid)


def dar_pin(db, uid="ana", pin=PIN):
    doc(db, uid)["pin_hash"] = pin_hash(pin)


def como(uid, method, path, body=None):
    return call(method, path, token=token_for(uid), body=body)


def sangria(uid="caixa", device="tablet-1", **auth):
    return como(uid, "POST", "/api/cash-register/withdrawal",
                {"amount": 50, "reason": "troco", "device_id": device, **auth})


# ---------------------------------------------------------------- transição
def test_sem_nenhum_pin_ainda_vale_email_e_senha(db):
    assert como("caixa", "GET", "/api/authorization/mode")[1] == {"mode": "password"}
    assert sangria()[0] == 403
    assert sangria(admin_email="ana@x", admin_password="errada")[0] == 403
    assert sangria(admin_email="caixa@x", admin_password=SENHA)[0] == 403
    status, body = sangria(admin_email="ana@x", admin_password=SENHA)
    assert status == 200 and body["authorized_by"] == "Ana"


def test_transicao_aceita_usuario_curto_e_email_em_maiusculas(db):
    """Login novo (contas.py): o administrador pode se identificar pelo usuário curto."""
    doc(db, "ana")["username"] = "ana.emaus"
    for login in ("ana.emaus", "ANA.Emaus", "ANA@X"):
        status, body = sangria(admin_email=login, admin_password=SENHA)
        assert status == 200 and body["authorized_by"] == "Ana", login


def test_primeiro_pin_desliga_email_e_senha_de_vez(db):
    status, body = como("ana", "PUT", "/api/auth/pin", {"pin": PIN, "password": SENHA})
    assert status == 200 and body["has_pin"] is True
    assert como("caixa", "GET", "/api/authorization/mode")[1] == {"mode": "pin"}
    status, body = sangria(admin_email="ana@x", admin_password=SENHA)
    assert status == 403 and "só com PIN" in body["detail"]
    assert sangria(pin=PIN)[0] == 200
    # Zerar o único PIN não traz a senha de volta.
    assert como("sol", "DELETE", "/api/users/ana/pin")[0] == 200
    assert como("caixa", "GET", "/api/authorization/mode")[1] == {"mode": "pin"}
    assert sangria(admin_email="ana@x", admin_password=SENHA)[0] == 403
    status, body = sangria(pin=PIN)
    assert status == 403 and "Nenhum administrador tem PIN" in body["detail"]


def test_admin_logado_nao_digita_pin_mas_precisa_ter_criado_o_dele(db):
    assert sangria("ana")[0] == 200  # transição: ninguém tem PIN
    dar_pin(db, "sol")
    assert sangria("sol")[0] == 200
    assert sangria("ana")[0] == 428
    dar_pin(db, "ana", PIN2)
    assert sangria("ana")[0] == 200


# ---------------------------------------------------------------- criar PIN
@pytest.mark.parametrize("pin", ["123", "1234567", "12a4", "", None, 4829, "٤٨٢٩", "0000", "1234", "987654"])
def test_pin_invalido_ou_obvio(db, pin):
    assert como("ana", "PUT", "/api/auth/pin", {"pin": pin, "password": SENHA})[0] == 400
    assert "pin_hash" not in doc(db, "ana")


def test_criar_pin_exige_a_senha_da_conta_e_so_admin(db):
    assert como("ana", "PUT", "/api/auth/pin", {"pin": PIN})[0] == 400
    for _ in range(5):
        assert como("ana", "PUT", "/api/auth/pin", {"pin": PIN, "password": "x"})[0] == 403
    assert como("ana", "PUT", "/api/auth/pin", {"pin": PIN, "password": SENHA})[0] == 429
    assert como("caixa", "PUT", "/api/auth/pin", {"pin": PIN, "password": SENHA})[0] == 403


def test_pin_unico_entre_admins_ativos(db):
    dar_pin(db, "ana")
    assert como("sol", "PUT", "/api/auth/pin", {"pin": PIN, "password": SENHA})[0] == 409
    doc(db, "ana")["is_active"] = False
    assert como("sol", "PUT", "/api/auth/pin", {"pin": PIN, "password": SENHA})[0] == 200


@pytest.mark.parametrize("mudanca", [{"role": "cashier"}, {"is_active": False}])
def test_deixar_de_ser_admin_ativo_apaga_o_pin(db, mudanca):
    dar_pin(db, "ana")
    dar_pin(db, "sol", PIN2)
    assert como("sol", "PUT", "/api/users/ana", mudanca)[0] == 200
    assert "pin_hash" not in doc(db, "ana")
    assert sangria(pin=PIN)[0] == 403


def test_excluir_apaga_o_pin_e_trocar_nome_nao(db):
    dar_pin(db, "ana")
    assert como("sol", "PUT", "/api/users/ana", {"name": "Ana B", "is_active": True})[0] == 200
    assert doc(db, "ana")["pin_hash"]
    assert como("sol", "DELETE", "/api/users/ana")[0] == 200
    assert "pin_hash" not in doc(db, "ana")


def test_so_superadmin_zera_pin(db):
    dar_pin(db, "ana")
    for uid in ("ana", "caixa"):
        assert como(uid, "DELETE", "/api/users/ana/pin")[0] == 403
    assert como("sol", "DELETE", "/api/users/ninguem/pin")[0] == 404
    assert como("sol", "DELETE", "/api/users/ana/pin")[1]["has_pin"] is False


# ---------------------------------------------------------------- bloqueio
def test_cinco_erros_bloqueiam_o_aparelho_e_avisam_o_superadmin(db):
    dar_pin(db)
    for restam in (4, 3, 2, 1):
        status, body = sangria(pin="9999")
        assert status == 403 and f"Restam {restam}" in body["detail"]
    assert sangria(pin="9999")[0] == 429
    assert sangria(pin=PIN)[0] == 429  # nem o certo passa
    assert db.cash_movements.docs == []
    assert sangria(device="tablet-2", pin=PIN)[0] == 200  # outro aparelho segue
    avisos = [e for e in db.sio.eventos if e[0] == "pin_blocked"]
    assert len(avisos) == 1 and avisos[0][2] == "role:superadmin"
    assert como("ana", "GET", "/api/security-alerts")[0] == 403
    pendentes = como("sol", "GET", "/api/security-alerts")[1]
    assert [(a["user_name"], a["action"]) for a in pendentes] == [("Caixa", "Sangria")]
    como("sol", "POST", "/api/security-alerts/seen")
    assert como("sol", "GET", "/api/security-alerts")[1] == []


def test_bloqueio_acaba_em_cinco_minutos_e_acerto_zera_a_contagem(db, monkeypatch):
    dar_pin(db)
    for _ in range(5):
        sangria(pin="9999")
    agora = datetime.now(timezone.utc)
    monkeypatch.setattr(autorizacao, "_now", lambda: agora + timedelta(minutes=4))
    assert sangria(pin=PIN)[0] == 429
    monkeypatch.setattr(autorizacao, "_now", lambda: agora + timedelta(minutes=5, seconds=5))
    assert sangria(pin=PIN)[0] == 200
    assert "Restam 4" in sangria(pin="9999")[1]["detail"]


def test_trocar_de_aparelho_nao_fura_o_teto_da_conta(db):
    dar_pin(db)
    status = [sangria(device=f"novo-{i}", pin="9999")[0] for i in range(11)]
    assert status == [403] * 9 + [429, 429]
    assert sangria(device="outro", pin=PIN)[0] == 429


def test_sem_codigo_de_aparelho_o_limite_e_da_conta(db):
    dar_pin(db)
    assert [sangria(device=None, pin="9999")[0] for _ in range(6)] == [403] * 4 + [429, 429]


def test_tentativas_simultaneas_nao_passam_do_limite(db):
    dar_pin(db)

    async def todas():
        async def uma():
            try:
                await autorizacao.autorizar(doc(db, "caixa"), {"pin": "9999", "device_id": "t"}, "Sangria")
            except server.HTTPException as exc:
                return exc.status_code
        return await asyncio.gather(*[uma() for _ in range(20)])

    assert sorted(asyncio.run(todas())) == [403] * 4 + [429] * 16


# ---------------------------------------------------------------- ações protegidas
ACOES = [
    ("PATCH", "/api/orders/o1/cancel", {"reason": "desistiu"}),
    ("PATCH", "/api/orders/o1/item/i1/cancel", {"reason": "desistiu", "quantity": 1}),
    ("PATCH", "/api/orders/o1/item/i1/courtesy", {"is_courtesy": True, "quantity": 1, "reason": "aniversário"}),
    ("PATCH", "/api/orders/o1/item/i1/discount", {"type": "percent", "value": 20, "quantity": 1, "reason": "demora"}),
    ("PATCH", "/api/orders/o1/comp", {"is_comp": True, "comp_reason": "permuta"}),
    ("POST", "/api/cash-register/withdrawal", {"amount": 50, "reason": "troco"}),
]


@pytest.mark.parametrize("method,path,body", ACOES, ids=[a[1] for a in ACOES])
def test_acao_pede_pin_do_caixa_e_so_motivo_do_admin(db, method, path, body):
    dar_pin(db)
    antes = json.dumps([db.orders.docs, db.cash_movements.docs], default=str)
    for auth in ({}, {"pin": "9999"}, {"admin_email": "ana@x", "admin_password": SENHA}):
        assert como("caixa", method, path, {**body, **auth})[0] == 403
    assert json.dumps([db.orders.docs, db.cash_movements.docs], default=str) == antes
    assert como("cozinha", method, path, {**body, "pin": PIN})[0] == 403
    status, resp = como("caixa", method, path, {**body, "pin": PIN, "device_id": "t"})
    assert status == 200, resp
    assert "Ana" in json.dumps([db.orders.docs, db.cash_movements.docs], default=str)


@pytest.mark.parametrize("method,path,body", ACOES, ids=[a[1] for a in ACOES])
def test_admin_logado_faz_com_motivo_e_nunca_sem_ele(db, method, path, body):
    dar_pin(db)
    vazio = {**body, ("comp_reason" if "comp_reason" in body else "reason"): "  "}
    assert como("ana", method, path, vazio)[0] == 400
    assert como("ana", method, path, body)[0] == 200


def test_desconto_ate_dez_por_cento_e_desfazer_cortesia_sem_pin(db):
    dar_pin(db)
    path = "/api/orders/o1/item/i1"
    assert como("caixa", "PATCH", f"{path}/discount", {"type": "percent", "value": 10, "quantity": 2, "reason": "x"})[0] == 200
    assert como("caixa", "PATCH", f"{path}/courtesy", {"is_courtesy": True, "quantity": 2, "reason": "x", "pin": PIN})[0] == 200
    item = db.orders.docs[0]["items"][0]
    assert item["courtesy_by_name"] == "Caixa" and item["courtesy_approved_by_name"] == "Ana"
    assert como("caixa", "PATCH", f"{path}/courtesy", {"is_courtesy": False})[0] == 200
    assert "courtesy_approved_by_name" not in db.orders.docs[0]["items"][0]


def test_garcom_cancela_com_pin_mas_nao_da_cortesia(db):
    dar_pin(db)
    assert como("garcom", "PATCH", "/api/orders/o1/comp", {"comp_reason": "x", "pin": PIN})[0] == 403
    assert como("garcom", "PATCH", "/api/orders/o1/cancel", {"reason": "x", "pin": PIN})[0] == 200


def test_comanda_fechada_nao_vira_cortesia(db):
    dar_pin(db)
    db.orders.docs[0]["is_closed"] = True
    assert como("caixa", "PATCH", "/api/orders/o1/comp", {"comp_reason": "x", "pin": PIN})[0] == 409
    assert "is_comp" not in db.orders.docs[0]


@pytest.mark.parametrize("valor", [0, -10, "50", None, True])
def test_sangria_com_valor_invalido(db, valor):
    dar_pin(db)
    assert como("caixa", "POST", "/api/cash-register/withdrawal", {"amount": valor, "reason": "x", "pin": PIN})[0] == 400


def test_sangria_guarda_quem_pediu_e_quem_autorizou(db):
    dar_pin(db)
    assert sangria(pin=PIN)[0] == 200
    mov = db.cash_movements.docs[0]
    assert (mov["created_by_name"], mov["authorized_by_name"], mov["amount"]) == ("Caixa", "Ana", 50)
    assert db.cash_registers.docs[0]["withdrawals"] == 50


# ---------------------------------------------------------------- segredo
def test_pin_e_hash_nunca_saem_da_api_nem_vao_para_o_log(db, caplog):
    caplog.set_level(logging.DEBUG)
    respostas = [como("ana", "PUT", "/api/auth/pin", {"pin": PIN, "password": SENHA}),
                 call("POST", "/api/auth/login", body={"email": "ana@x", "password": SENHA}),
                 como("ana", "GET", "/api/auth/me"), como("sol", "GET", "/api/users"),
                 como("sol", "PUT", "/api/users/ana", {"name": "Ana"}), sangria(pin=PIN), sangria(pin="9031")]
    texto = json.dumps(respostas, default=str) + caplog.text + json.dumps(db.sio.eventos, default=str)
    for segredo in (PIN, "9031", "pin_hash", doc(db, "ana")["pin_hash"], autorizacao._digest(PIN)):
        assert segredo not in texto
    assert respostas[1][1]["user"]["has_pin"] is True and respostas[2][1]["has_pin"] is True
    por_id = {u["id"]: u for u in respostas[3][1]}
    assert por_id["sol"]["has_pin"] is False and "has_pin" not in por_id["caixa"]
    assert PIN not in json.dumps(db.users.docs, default=str)
