"""Registro da memória do processo no log, a cada 10 min. O limite no Render é 512 MB.

Só biblioteca padrão. MEMORIA_DETALHADA=1 inclui as 10 linhas de código que mais guardam memória do
Python (tracemalloc). Fica desligado por padrão porque o próprio tracemalloc gasta memória. Ele não vê
o que as bibliotecas em C guardam (ex.: certificados TLS): compare sempre com o RSS.
"""
import asyncio
import os
import threading
import tracemalloc

INTERVALO_SEGUNDOS = 600


def rss_mb() -> float:
    """Memória do processo agora, em MB (Linux). -1 se o sistema não informar."""
    try:
        with open("/proc/self/status", encoding="ascii", errors="replace") as f:
            for linha in f:
                if linha.startswith("VmRSS:"):
                    return int(linha.split()[1]) / 1024
    except OSError:
        pass
    return -1.0


def sockets_conectados(sio) -> int:
    return sum(1 for _ in sio.manager.get_participants("/", None))


def linha(sio) -> str:
    """Chamar de dentro do loop: conta as tarefas do asyncio."""
    return (f"[MEMORIA] rss_mb={rss_mb():.1f} threads={threading.active_count()} cpus={os.cpu_count()} "
            f"tarefas={len(asyncio.all_tasks())} sockets={sockets_conectados(sio)}")


def detalhada() -> bool:
    return os.environ.get("MEMORIA_DETALHADA", "").strip() == "1"


def maiores() -> list:
    """Top 10 do tracemalloc: arquivo, linha e tamanho. Nenhum dado de cliente."""
    fotos = tracemalloc.take_snapshot().statistics("lineno")[:10]
    return [f"[MEMORIA] top {i}: {e.size / 1024:.0f} KB em {e.count} blocos, "
            f"{e.traceback[0].filename}:{e.traceback[0].lineno}" for i, e in enumerate(fotos, 1)]


async def registrar(sio, logger) -> None:
    """Uma passada. Uma falha só fica no log e nunca derruba a tarefa."""
    try:
        logger.info(linha(sio))
        if detalhada() and tracemalloc.is_tracing():
            for texto in await asyncio.to_thread(maiores):  # a foto demora: fora do loop
                logger.info(texto)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[MEMORIA] registro falhou (%s)", type(exc).__name__)


async def rodar_sempre(sio, logger) -> None:
    if detalhada() and not tracemalloc.is_tracing():
        tracemalloc.start()
    while True:
        await registrar(sio, logger)
        await asyncio.sleep(INTERVALO_SEGUNDOS)
