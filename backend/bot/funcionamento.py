"""Horário da loja para o bot: aberto ou fechado AGORA, no relógio de São Paulo.

Fonte: o horário único da loja (store_hours.py: settings "store_hours" e, sem ele, o
das reservas). Se nenhum dia estiver configurado, vale o texto e o interruptor antigos
de settings "public_config" (`hours`, `open`).
"""
from datetime import datetime, timedelta
from typing import Optional

import reservations
import store_hours

DIAS_AVISO_FECHADO = 14


def semana_em_texto(horas: dict) -> str:
    """"segunda: fechado; terça a quinta: 18:00 às 23:30; ..." (dias seguidos iguais juntos)."""
    grupos = []
    for d in range(1, 8):
        dia = (horas.get("schedule") or {}).get(str(d))
        texto = f"{dia['open']} às {dia['close']}" if dia else "fechado"
        if dia and d in (horas.get("delivery_only_days") or []):
            texto = f"só delivery, {texto}"
        if grupos and grupos[-1][2] == texto:
            grupos[-1][1] = d
        else:
            grupos.append([d, d, texto])
    nomes = store_hours.DAY_NAMES
    partes = []
    for inicio, fim, texto in grupos:
        dias = nomes[inicio] if inicio == fim else f"{nomes[inicio]} {'e' if fim == inicio + 1 else 'a'} {nomes[fim]}"
        partes.append(f"{dias}: {texto}")
    return "; ".join(partes)


def _fechados_em_breve(horas: dict, agora: datetime) -> str:
    hoje = agora.date()
    limite = hoje + timedelta(days=DIAS_AVISO_FECHADO)
    datas = [d for d in horas.get("closed_dates") or [] if hoje.isoformat() <= d <= limite.isoformat()]
    return ", ".join(f"{d[8:10]}/{d[5:7]}" for d in datas)


async def situacao(db, agora: Optional[datetime] = None) -> dict:
    """{horario, aberto, quando}: texto da semana, aberto agora (ou None) e "fecha/abre ..."."""
    store_doc = await db.settings.find_one({"_id": "store_hours"}, {"_id": 0})
    reservas_doc = await db.settings.find_one({"_id": "reservations"}, {"_id": 0})
    horas = store_hours.from_docs(store_doc, reservas_doc)
    if not store_hours.is_configured(horas):
        publica = await db.settings.find_one({"_id": "public_config"}, {"_id": 0}) or {}
        return {"horario": publica.get("hours") or None, "aberto": publica.get("open"), "quando": None}
    agora = (agora or reservations.now_local()).astimezone(reservations.LOCAL_TZ)
    estado = store_hours.status(horas, agora)
    horario = semana_em_texto(horas)
    fechados = _fechados_em_breve(horas, agora)
    if fechados:
        horario += f". Não abrimos em: {fechados}"
    # label: "Aberto agora · fecha hoje às 23:30" -> "fecha hoje às 23:30"
    quando = estado["label"].partition(" · ")[2] or None
    return {"horario": horario, "aberto": estado["is_open"], "quando": quando}
