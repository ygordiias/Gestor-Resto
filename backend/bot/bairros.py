"""Acha na frase do cliente o bairro de entrega: "entregam no jd paulista?" -> Jardim Paulista.

Mesmas regras do site (frontend/src/cliente/bairros.js): sem acento, sem maiúscula, abreviações
abertas (Jd., Vl., Pq.) e "II" = "2". "Jardim Paulista" nunca vira "Vila Paulista". Só com o nome
("no paulista"), o bairro vale se vier depois de "no", "na", "em", "bairro"...
"""
import re
from typing import List, Optional, Tuple

from .nomes import normalizar

ABREVIADO = {
    "jd": "jardim", "jrd": "jardim", "jard": "jardim", "vl": "vila", "pq": "parque", "pque": "parque", "parq": "parque",
    "res": "residencial", "resid": "residencial", "cj": "conjunto", "conj": "conjunto", "hab": "habitacional",
    "cond": "condominio", "lot": "loteamento", "nuc": "nucleo", "ch": "chacara", "chac": "chacara", "cid": "cidade",
    "sta": "santa", "sto": "santo", "s": "sao", "sra": "senhora", "dep": "deputado", "mons": "monsenhor",
    "dr": "doutor", "prof": "professor", "i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5",
}
TIPOS = {"jardim", "vila", "parque", "residencial", "conjunto", "habitacional", "condominio", "loteamento",
         "nucleo", "chacara", "recreio", "portal", "social", "municipal"}
_LIGACAO = {"de", "da", "do", "das", "dos"}
_ANTES = {"no", "na", "nos", "nas", "em", "ao", "pro", "pra", "para", "pelo", "pela", "ate", "bairro", "o", "a"}

_ENTREGA = r"\b(entreg\w*|delivery|taxas?|fretes?|atend\w+|lev(a|am)|cheg(a|am))\b"
# Onde o cliente está: o que vem depois da última destas palavras.
_LUGAR = re.compile(_ENTREGA + r".*?\b(?:no|na|nos|nas|em|ao|pro|pra|para|ate|bairro)\s+(?:o |a )?(?:bairro )?(?P<lugar>.+)$")
# Começos que não são bairro: "em quanto tempo", "na minha casa", "no domingo".
_NAO_E_LUGAR = set("""quanto quantos quantas qual quais que casa minha meu mim hoje amanha agora ontem domingo segunda terca
    quarta quinta sexta sabado feriado feriados natal ano semana fim final hora horas noite tarde manha pedido pedidos pedir
    todo toda todos todas qualquer regiao cartao dinheiro pix comer buscar retirar retirada viagem mesa loja balcao
    mesmo dia um uma dois duas tres site whatsapp ca aqui la gente nos eu voces vcs ai entrega entregar mais menos menor
    maior domicilio residencia carro moto motoboy ifood trabalho servico hotel faculdade escola""".split())
_SOBRA = re.compile(r"\s+(em quanto|demora\w*|hoje|agora|amanha|por favor|pf|pfv|tambem|tbm|quanto|qual|e quanto|a noite|de noite|ai|ne|voces|vcs"
                    r"|entreg\w+|fica|custa|obrigad\w)\b.*$")


def _palavras(texto: str) -> List[str]:
    """Palavras normalizadas, abertas e sem "de/da/do"; "y" = "i", "th" = "t" (Aracy, Bethânia)."""
    return [ABREVIADO.get(p, p).replace("y", "i").replace("th", "t")
            for p in normalizar(texto).split() if p not in _LIGACAO]


def _sem_tipo(palavras: List[str]) -> List[str]:
    p = list(palavras)
    while len(p) > 1 and p[0] in TIPOS:
        p.pop(0)
    return p


def _chaves(nome: str) -> List[Tuple[List[str], bool]]:
    """[(palavras, nome completo?)]: inteiro, fora e dentro dos parênteses, e sem o tipo."""
    variantes = [re.sub(r"\([^)]*\)", " ", nome), nome] + re.findall(r"\(([^)]*)\)", nome)
    chaves = []
    for palavras in filter(None, map(_palavras, variantes)):
        curta = _sem_tipo(palavras)
        # Nome de uma palavra só ("Centro") também precisa do "no": não é nome de pessoa.
        chaves.append((palavras, len(palavras) > 1))
        if curta != palavras:
            chaves.append((curta, False))
    return chaves


def _tamanho_na_frase(chave: List[str], completo: bool, frase: List[str]) -> int:
    n = len(chave)
    if not completo and chave == ["sao", "carlos"]:  # é a cidade, não o Jardim São Carlos
        return 0
    for i in range(len(frase) - n + 1):
        if frase[i:i + n] != chave:
            continue
        # "Cidade Aracy 2" não é "Cidade Aracy".
        depois = frase[i + n:]
        if depois and re.fullmatch(r"\d", depois[0]) and (len(depois) == 1 or depois[1] in ("em", "hoje", "quanto", "qual", "demora", "e")):
            continue
        if completo or n == len(frase) or (i and frase[i - 1] in _ANTES):
            return n
    return 0


def achar(mensagem: str, zonas: List[dict]) -> List[dict]:
    """Bairros de entrega citados na frase. Mais de um = nome que serve para vários ("paraíso")."""
    frase = _palavras(mensagem)
    tamanhos = [(max((_tamanho_na_frase(c, completo, frase) for c, completo in _chaves(z.get("name") or "")), default=0), z)
                for z in zonas]
    maior = max((t for t, _ in tamanhos), default=0)
    return [z for t, z in tamanhos if t == maior] if maior else []


def parecidos(lugar: str, zonas: List[dict]) -> List[dict]:
    """Bairros que têm todas as palavras do lugar: "santa felícia" -> "Parque Santa Felícia Jardim"."""
    procurado = set(_sem_tipo(_palavras(lugar)))
    if not procurado or all(len(p) < 4 for p in procurado):
        return []
    achados = [z for z in zonas if procurado <= set(_palavras(z.get("name") or ""))]
    # "Cidade Aracy 2" fora da lista: pergunta se é a Cidade Aracy.
    sem_numero = {p for p in procurado if not p.isdigit()}
    return achados or (parecidos(" ".join(sem_numero), zonas) if sem_numero != procurado else [])


def lugar_citado(texto_normalizado: str) -> Optional[str]:
    """O lugar da pergunta de entrega, ou None: "entregam no jardim xis hoje" -> "jardim xis"."""
    achado = _LUGAR.search(texto_normalizado)
    if not achado:
        return None
    lugar = _SOBRA.sub("", " " + achado.group("lugar")).strip()
    primeira = lugar.split(" ")[0]
    if lugar in ("cidade", "sao carlos") or lugar.startswith(("cidade toda", "cidade inteira")):
        return None
    if not lugar or primeira in _NAO_E_LUGAR or primeira.isdigit() or len(lugar) < 3 or len(lugar.split()) > 6:
        return None
    return lugar


def fala_de_entrega(texto_normalizado: str) -> bool:
    return bool(re.search(_ENTREGA, texto_normalizado))
