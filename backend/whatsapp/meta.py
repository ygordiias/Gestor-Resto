"""WhatsApp oficial (Cloud API da Meta): configuração, assinatura, leitura e envio.

DESLIGADO por padrão. Variáveis no .env do backend:
  WHATSAPP_BOT_ENABLED      "true" liga o bot (guarda e responde) (padrão: false)
  WHATSAPP_TOKEN            token de acesso da Meta (Bearer)
  WHATSAPP_PHONE_NUMBER_ID  id do número na Meta
  WHATSAPP_APP_SECRET       segredo do app: confere X-Hub-Signature-256
  WHATSAPP_VERIFY_TOKEN     texto combinado na verificação do webhook (GET)
  WHATSAPP_API_VERSION      versão da Graph API (padrão v25.0)

Nunca registrar token nem segredo no log.
"""
import hashlib
import hmac
import logging
import os
import re
from typing import List, Optional

import httpx

logger = logging.getLogger("whatsapp")

GRAPH_URL = "https://graph.facebook.com"
VERSAO_PADRAO = "v25.0"


class OcultarVerifyToken(logging.Filter):
    """Tira o hub.verify_token da linha de acesso do uvicorn (a Meta manda o token na URL)."""
    _PADRAO = re.compile(r"(hub(?:\.|%2[eE])verify_token=)[^&\s]*")

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(self._PADRAO.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args)
        return True


def proteger_log_de_acesso() -> None:
    acesso = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, OcultarVerifyToken) for f in acesso.filters):
        acesso.addFilter(OcultarVerifyToken())


def _env(nome: str) -> str:
    return os.environ.get(nome, "").strip()


def ligado() -> bool:
    return _env("WHATSAPP_BOT_ENABLED").lower() == "true"


def configuracao() -> dict:
    """O que está configurado (sem mostrar nenhum valor)."""
    return {
        "ligado": ligado(),
        "token": bool(_env("WHATSAPP_TOKEN")),
        "phone_number_id": bool(_env("WHATSAPP_PHONE_NUMBER_ID")),
        "app_secret": bool(_env("WHATSAPP_APP_SECRET")),
        "verify_token": bool(_env("WHATSAPP_VERIFY_TOKEN")),
    }


def token_de_verificacao_ok(recebido: Optional[str]) -> bool:
    esperado = _env("WHATSAPP_VERIFY_TOKEN")
    return bool(esperado) and hmac.compare_digest((recebido or "").encode(), esperado.encode())


def assinatura_ok(corpo: bytes, cabecalho: Optional[str]) -> bool:
    """X-Hub-Signature-256: "sha256=<hex>" do corpo bruto com o segredo do app."""
    segredo = _env("WHATSAPP_APP_SECRET")
    if not segredo or not cabecalho or not cabecalho.startswith("sha256="):
        return False
    esperado = hmac.new(segredo.encode(), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(cabecalho[len("sha256="):].strip().lower().encode(), esperado.encode())


def ler_webhook(payload: dict) -> dict:
    """Separa mensagens recebidas e atualizações de status do formato da Meta.

    mensagens: [{wa_message_id, wa_id, nome, tipo, texto, timestamp}]
    status:    [{wa_message_id, status}]
    Mensagem de outro número da mesma conta (metadata.phone_number_id) é ignorada.
    """
    meu_numero = _env("WHATSAPP_PHONE_NUMBER_ID")
    mensagens: List[dict] = []
    status: List[dict] = []
    for entrada in (payload or {}).get("entry") or []:
        for mudanca in entrada.get("changes") or []:
            valor = mudanca.get("value") or {}
            numero = (valor.get("metadata") or {}).get("phone_number_id")
            if numero and meu_numero and str(numero) != meu_numero:
                continue
            nomes = {c.get("wa_id"): ((c.get("profile") or {}).get("name") or None)
                     for c in valor.get("contacts") or []}
            for m in valor.get("messages") or []:
                tipo = m.get("type") or "desconhecido"
                texto = (m.get("text") or {}).get("body") if tipo == "text" else None
                if tipo == "button":
                    tipo, texto = "text", (m.get("button") or {}).get("text")
                mensagens.append({"wa_message_id": m.get("id"), "wa_id": m.get("from"),
                                  "nome": nomes.get(m.get("from")), "tipo": tipo,
                                  "texto": texto, "timestamp": m.get("timestamp")})
            for s in valor.get("statuses") or []:
                status.append({"wa_message_id": s.get("id"), "status": s.get("status")})
    return {"mensagens": [m for m in mensagens if m["wa_message_id"] and m["wa_id"]],
            "status": [s for s in status if s["wa_message_id"]]}


async def _post_graph(url: str, token: str, corpo: dict) -> dict:
    async with httpx.AsyncClient(timeout=10.0) as cliente:
        resposta = await cliente.post(url, json=corpo, headers={"Authorization": f"Bearer {token}"})
        resposta.raise_for_status()
        return resposta.json()


async def enviar_texto(wa_id: str, texto: str) -> dict:
    """Envia texto pela Cloud API. Devolve {status, wa_message_id}.

    status: "enviada", "falhou" ou "desligado" (WHATSAPP_BOT_ENABLED != true).
    """
    if not ligado():
        return {"status": "desligado", "wa_message_id": None}
    token, numero = _env("WHATSAPP_TOKEN"), _env("WHATSAPP_PHONE_NUMBER_ID")
    if not token or not numero:
        logger.warning("[WHATSAPP] envio sem WHATSAPP_TOKEN ou WHATSAPP_PHONE_NUMBER_ID")
        return {"status": "falhou", "wa_message_id": None}
    versao = _env("WHATSAPP_API_VERSION") or VERSAO_PADRAO
    corpo = {"messaging_product": "whatsapp", "to": wa_id, "type": "text",
             "text": {"preview_url": False, "body": texto[:4096]}}
    try:
        dados = await _post_graph(f"{GRAPH_URL}/{versao}/{numero}/messages", token, corpo)
    except httpx.HTTPStatusError as exc:
        logger.warning("[WHATSAPP] envio recusado pela Meta: HTTP %s", exc.response.status_code)
        return {"status": "falhou", "wa_message_id": None}
    except httpx.HTTPError as exc:
        logger.warning("[WHATSAPP] envio falhou (%s)", type(exc).__name__)
        return {"status": "falhou", "wa_message_id": None}
    ids = [m.get("id") for m in dados.get("messages") or [] if m.get("id")]
    return {"status": "enviada", "wa_message_id": ids[0] if ids else None}
