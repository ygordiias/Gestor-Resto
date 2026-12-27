"""Foto do produto guardada no Gestor (coleção `product_images`).

POST /products/imagem (admin) recebe a foto já reduzida pela tela; GET /public/imagens/{id}
devolve os bytes. O id é o hash do conteúdo: a mesma foto não ocupa espaço duas vezes e o
endereço nunca muda de conteúdo (cache longo no navegador).
"""
import base64
import binascii
import hashlib
import re
from datetime import datetime, timezone

from fastapi import Depends, HTTPException
from fastapi.responses import Response
from pymongo.errors import DuplicateKeyError

MAX_BYTES = 500 * 1024
_DATA_URL = re.compile(r"data:(image/(?:webp|jpeg|png));base64,")
_ID = re.compile(r"[0-9a-f]{32}")


def tipo_da_imagem(dados: bytes):
    """Tipo pela assinatura do arquivo (nunca pelo que o navegador disse)."""
    if dados.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if dados.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP":
        return "image/webp"
    return None


def ler(data_url) -> tuple:
    """(bytes, tipo) da foto enviada, ou HTTPException com mensagem para o usuário."""
    inicio = _DATA_URL.match(data_url) if isinstance(data_url, str) else None
    if not inicio:
        raise HTTPException(status_code=400, detail="Envie uma foto em WebP, JPEG ou PNG")
    grande = HTTPException(status_code=413, detail="Foto muito grande: o máximo é 500 KB")
    if len(data_url) - inicio.end() > (MAX_BYTES + 2) // 3 * 4:
        raise grande
    try:
        dados = base64.b64decode(data_url[inicio.end():], validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="Foto inválida. Escolha o arquivo de novo")
    if len(dados) > MAX_BYTES:
        raise grande
    if tipo_da_imagem(dados) != inicio.group(1):
        raise HTTPException(status_code=400, detail="O arquivo não é uma foto WebP, JPEG ou PNG válida")
    return dados, inicio.group(1)


def register(api_router, get_db, require_role, user_role) -> None:
    @api_router.post("/products/imagem", status_code=201)
    async def enviar_imagem(data: dict, current_user: dict = Depends(require_role([user_role.ADMIN]))):
        dados, tipo = ler(data.get("dados"))
        image_id = hashlib.sha256(dados).hexdigest()[:32]
        try:
            await get_db().product_images.insert_one({
                "_id": image_id, "tipo": tipo, "dados": dados, "bytes": len(dados),
                "criada_em": datetime.now(timezone.utc).isoformat(), "criada_por_id": current_user.get("id")})
        except DuplicateKeyError:
            pass  # a mesma foto já está guardada
        return {"id": image_id}

    @api_router.get("/public/imagens/{image_id}")
    async def ver_imagem(image_id: str):
        doc = await get_db().product_images.find_one({"_id": image_id}) if _ID.fullmatch(image_id) else None
        if not doc:
            raise HTTPException(status_code=404, detail="Imagem não encontrada")
        return Response(content=bytes(doc["dados"]), media_type=doc["tipo"], headers={
            "X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=31536000, immutable"})
