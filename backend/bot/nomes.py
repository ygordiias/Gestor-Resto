"""Nomes dos lanches: normalização, lista fixa e busca na mensagem do cliente.

Regras (definidas pelo dono em 08/12/2026):
- Compara sem acento, sem maiúsculas e ignorando o que vier entre parênteses
  ("Noé (vegano)" = "Noé").
- Vale o nome principal, antes de " - " ou ":": "Josue - O Conquistador Corajoso" = "Josué".
  Nome da lista com duas palavras olha também o subtítulo: "Salomao - O Rei do Sabor" = "Salomão Rei".
- Nome do cardápio escrito de outro jeito ("O Rei Davi") fica em `outros_nomes` no JSON.
- Erro leve de digitação só vale para nomes com 6 letras ou mais (sansao,
  gideao, moises, abraao, salomao, mateus). Nomes curtos (Noé, Davi, Maná, Joel,
  Amós, Ester, Keto, Elias, Pedro, Jonas) precisam bater exatos depois de tirar o
  acento: assim "estar" não vira Ester e "amanhã" não vira Maná.
"""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

PASTA = Path(__file__).resolve().parent

# Lista fixa dos lanches com nome bíblico (ou especial, como o Keto). O teste
# tests/test_bot.py falha se faltar entrada no referencias_cardapio.json.
LANCHES = [
    "Sansão", "Salomão Rei", "Salomão Príncipe", "Elias", "Davi", "Maná", "Abraão",
    "Pedro", "Ester", "Keto", "Moisés", "Amós", "Jonas", "Joel", "Gideão", "Noé", "Mateus",
    "Josué", "Daniel",
]

MIN_LETRAS_ERRO_LEVE = 6


def normalizar(texto: Optional[str]) -> str:
    """minúsculas, sem acento, só letras/números separados por um espaço."""
    sem_acento = unicodedata.normalize("NFKD", texto or "")
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem_acento.lower()).split())


# Traço colado nas duas letras faz parte do nome ("São-Carlense"); com espaço de um lado, separa.
_SEPARADOR = re.compile(r"\s+[-–—]\s*|[-–—]\s+|:")


@lru_cache(maxsize=2048)
def nome_base(nome: Optional[str]) -> str:
    """Nome principal normalizado: "Noé (vegano)" -> "noe"; "Josue - O Conquistador" -> "josue"."""
    limpo = re.sub(r"\([^)]*\)", " ", nome or "").strip()
    principal, *resto = _SEPARADOR.split(limpo, maxsplit=1)
    base = normalizar(principal)
    if not base:
        return normalizar(limpo)
    subtitulo = normalizar(" ".join(resto)).split()
    for fixo in map(normalizar, LANCHES):
        primeira, *outras = fixo.split()
        if outras and base == primeira and all(p in subtitulo for p in outras):
            return fixo
    return _outros_nomes().get(base, base)


def _distancia(a: str, b: str) -> int:
    """Levenshtein simples (palavras curtas)."""
    anterior = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        atual = [i]
        for j, cb in enumerate(b, 1):
            atual.append(min(anterior[j] + 1, atual[j - 1] + 1, anterior[j - 1] + (ca != cb)))
        anterior = atual
    return anterior[-1]


def palavra_bate(palavra: str, alvo: str) -> bool:
    if palavra == alvo:
        return True
    return len(alvo) >= MIN_LETRAS_ERRO_LEVE and abs(len(palavra) - len(alvo)) <= 1 \
        and _distancia(palavra, alvo) <= 1


def nomes_iguais(a: str, b: str) -> bool:
    """Dois nomes de lanche são o mesmo? (cadastro do Gestor x lista do bot)."""
    pa, pb = nome_base(a).split(), nome_base(b).split()
    return bool(pa) and len(pa) == len(pb) and all(palavra_bate(x, y) for x, y in zip(pa, pb))


@lru_cache(maxsize=1)
def _arquivo() -> dict:
    return json.loads((PASTA / "referencias_cardapio.json").read_text(encoding="utf-8"))


def _arquivo_referencias() -> tuple:
    return tuple(_arquivo()["lanches"])


@lru_cache(maxsize=1)
def _outros_nomes() -> dict:
    return {normalizar(outro): normalizar(r["nome"]) for r in _arquivo_referencias() for outro in r.get("outros_nomes", [])}


def referencias() -> List[dict]:
    return [dict(r) for r in _arquivo_referencias()]


def referencia_de(nome: str) -> Optional[dict]:
    return next((r for r in referencias()
                 if any(nomes_iguais(n, nome) for n in [r["nome"], *r.get("tambem_para", [])])), None)


def sem_referencia_esperada(nome: Optional[str]) -> bool:
    """Item cujo nome não vem da Bíblia (Bauru, Piscina de cheddar): não é pendência."""
    return any(nomes_iguais(n, nome) for n in _arquivo()["sem_referencia_esperada"])


def achar_na_frase(texto_normalizado: str, nomes: List[str]) -> List[str]:
    """Nomes (da lista dada) citados na frase já normalizada.

    Nome de várias palavras precisa de todas ("salomao rei"). Se a frase cita só
    "salomao", voltam as duas versões (Rei e Príncipe) para o bot explicar ambas.
    """
    palavras = texto_normalizado.split()

    def tem(alvo: str) -> bool:
        return any(palavra_bate(p, alvo) for p in palavras)

    achados = [n for n in nomes if nome_base(n).split() and all(tem(p) for p in nome_base(n).split())]
    # Só "salomao", sem "rei" nem "principe": as duas versões que existirem.
    if not achados and tem("salomao"):
        achados = [n for n in nomes if nome_base(n).split()[0] == "salomao"]
    return achados
