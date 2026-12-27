"""Foto do produto guardada no Gestor (product_images.py). Teste OFFLINE (banco falso)."""
import base64

import pytest

import product_images
from _fake_mongo import FakeDB
from _offline_app import call, server, token_for

ADMIN = {"id": "u-ad", "name": "Bia", "email": "ad@x", "role": "admin", "is_active": True}
CAIXA = {"id": "u-cx", "name": "Ana", "email": "cx@x", "role": "cashier", "is_active": True}
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"0" * 20
FOTOS = {"image/webp": WEBP, "image/jpeg": b"\xff\xd8\xff\xe0" + b"1" * 20, "image/png": b"\x89PNG\r\n\x1a\n" + b"2" * 20}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    fake.users.docs += [dict(ADMIN), dict(CAIXA)]
    fake.product_images.unique.append((["_id"], None))  # o MongoDB já garante isso no _id
    monkeypatch.setattr(server, "db", fake)
    return fake


def url(tipo, dados):
    return f"data:{tipo};base64,{base64.b64encode(dados).decode()}"


def enviar(dados, user=ADMIN):
    return call("POST", "/api/products/imagem", token=token_for(user["id"]), body={"dados": dados})


@pytest.mark.parametrize("tipo", list(FOTOS))
def test_envia_e_le_a_mesma_foto(db, tipo):
    st, body = enviar(url(tipo, FOTOS[tipo]))
    assert st == 201, body
    assert enviar(url(tipo, FOTOS[tipo]))[1] == body and len(db.product_images.docs) == 1  # repetida
    st, foto, cab = call("GET", f"/api/public/imagens/{body['id']}", with_headers=True, raw_body=True)
    assert (st, foto, cab["content-type"]) == (200, FOTOS[tipo], tipo)
    assert cab["x-content-type-options"] == "nosniff"
    assert cab["cache-control"] == "public, max-age=31536000, immutable"


@pytest.mark.parametrize("dados, status", [
    (None, 400), ("", 400), ("https://x/y.png", 400), (url("image/svg+xml", b"<svg/>"), 400),
    (url("image/png", b"<html>nada</html>"), 400), (url("image/png", WEBP), 400),
    ("data:image/webp;base64,@@@@", 400), (url("image/webp", b""), 400),
    (url("image/webp", WEBP + b"0" * product_images.MAX_BYTES), 413),
])
def test_recusa_o_que_nao_e_foto_ou_e_grande(db, dados, status):
    st, body = enviar(dados)
    assert st == status and isinstance(body["detail"], str) and db.product_images.docs == []


def test_no_limite_exato_passa(db):
    assert enviar(url("image/webp", WEBP + b"0" * (product_images.MAX_BYTES - len(WEBP))))[0] == 201


def test_so_admin_envia(db):
    assert enviar(url("image/webp", WEBP), CAIXA)[0] == 403
    assert call("POST", "/api/products/imagem", body={"dados": url("image/webp", WEBP)})[0] in (401, 403)


@pytest.mark.parametrize("image_id", ["x", "a" * 32, "A" * 32, "$ne"])
def test_imagem_que_nao_existe(db, image_id):
    assert call("GET", f"/api/public/imagens/{image_id}")[0] == 404
