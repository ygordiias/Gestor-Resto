"""Apaga dados pessoais vencidos: 90 dias, como promete a página /privacidade.

- Pedido online (do site e das plataformas): telefone e endereço, 90 dias depois do pedido. Nome,
  itens, valores, pagamento e bairro ficam: caixa e relatórios não mudam.
- Reserva: nome, telefone e textos livres, 90 dias depois da data da reserva, inclusive as cópias
  que a edição guarda no histórico. Data, hora, pessoas, ambiente, mesa e status ficam.

Roda sozinha no servidor (logo depois de subir e a cada 6 horas). Não tem volta. Rodar de novo
não muda o que já foi limpo. O log tem só a contagem, nunca o dado.
"""
import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional

from promotions import LOCAL_TZ

DIAS = 90
INTERVALO_SEGUNDOS = 6 * 3600
ESPERA_INICIAL_SEGUNDOS = 60
MARCA = "personal_data_removed_at"
ANONIMO = "Anonimizado"

# customer_address, latitude e longitude vêm dos pedidos de plataforma.
CAMPOS_PEDIDO = ("customer_phone", "address", "customer_address", "latitude", "longitude")
TEXTOS_HISTORICO = ("reason", "note")


def _historico_limpo(history) -> list:
    limpo = []
    for evento in history or []:
        evento = {k: v for k, v in evento.items() if k not in TEXTOS_HISTORICO}
        if isinstance(evento.get("before"), dict):  # valores anteriores de uma edição
            evento["before"] = {k: v for k, v in evento["before"].items()
                                if k not in ("customer_name", "customer_phone", "note")}
        limpo.append(evento)
    return limpo


async def limpar(db, agora: Optional[datetime] = None) -> dict:
    """Uma passada. Devolve {"pedidos": n, "reservas": n}."""
    agora = agora or datetime.now(timezone.utc)
    marca = agora.astimezone(timezone.utc).isoformat()
    limite = (agora.astimezone(timezone.utc) - timedelta(days=DIAS)).isoformat()
    pedidos = await db.orders.update_many(
        {"source": "online", "created_at": {"$lte": limite},
         "$or": [{campo: {"$exists": True}} for campo in CAMPOS_PEDIDO]},
        {"$unset": {campo: "" for campo in CAMPOS_PEDIDO}, "$set": {MARCA: marca}})

    # A data da reserva é a do restaurante (São Paulo).
    dia_limite = (agora.astimezone(LOCAL_TZ).date() - timedelta(days=DIAS)).isoformat()
    vencidas = {"date": {"$lte": dia_limite}, "customer_name": {"$ne": ANONIMO}}
    reservas = 0
    async for reserva in db.reservations.find(vencidas, {"_id": 0, "id": 1, "history": 1}):
        resultado = await db.reservations.update_one(
            {"id": reserva["id"], **vencidas},
            {"$set": {"customer_name": ANONIMO, "customer_phone": "", "note": "",
                      "history": _historico_limpo(reserva.get("history")), MARCA: marca}})
        reservas += resultado.modified_count
    return {"pedidos": pedidos.modified_count, "reservas": reservas}


async def passada(db, logger) -> None:
    """Uma passada que nunca derruba o servidor."""
    try:
        total = await limpar(db)
        logger.info("[RETENCAO] dados pessoais com mais de %s dias apagados: %s pedido(s), %s reserva(s)",
                    DIAS, total["pedidos"], total["reservas"])
    except Exception as exc:  # noqa: BLE001
        # Só o tipo do erro: a mensagem do driver pode conter dados do banco.
        logger.error("[RETENCAO] falhou (%s); tenta de novo em %s h", type(exc).__name__, INTERVALO_SEGUNDOS // 3600)


async def rodar_sempre(obter_db, logger) -> None:
    await asyncio.sleep(ESPERA_INICIAL_SEGUNDOS)
    while True:
        await passada(obter_db(), logger)
        await asyncio.sleep(INTERVALO_SEGUNDOS)
