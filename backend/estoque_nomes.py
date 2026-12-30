"""Nomes do estoque: casar "Coca Cola Zero Lata 350ml" com "Coca-cola ZERO 350ml" e entender
uma lista de compra falada ("24 de guaraná antártica, 12 de monster mango loco e 30 coca lata zero").

Só regras, sem banco e sem IA. `casar` é rígido (usado na baixa automática: ou é o mesmo item, ou nada);
`parecido` é tolerante (usado na entrada, em que a pessoa confere antes de salvar).
"""
import re
import unicodedata
from difflib import SequenceMatcher

_VAZIAS = {"de", "do", "da", "dos", "das", "o", "a", "os", "as", "e", "em", "com", "c", "para", "por", "no", "na", "un",
           "unidade", "unidades", "refri", "refris", "refrigerante", "refrigerantes", "cola", "energetico",
           "crystal", "antartica", "citrus", "ultra", "garrafa", "garrafas", "pet"}
_IGUAIS = {"antarctica": "antartica", "schweppers": "schweppes", "schweps": "schweppes", "tradicional": "original",
           "white": "branco", "hamburguers": "hamburguer", "hamburgueres": "hamburguer", "humburguer": "hamburguer",
           "burger": "hamburguer", "burguer": "hamburguer", "hamburger": "hamburguer", "paes": "pao", "brioches": "brioche",
           "briochi": "brioche", "brioxe": "brioche", "cocas": "coca", "fantas": "fanta", "sprites": "sprite",
           "aguas": "agua", "agucar": "acucar", "latinha": "lata", "latinhas": "lata", "latas": "lata",
           "guaranas": "guarana", "monsters": "monster", "h20": "h2o"}
_TAMANHO = re.compile(r"\d+(?:\.\d+)?(?:ml|l|g|kg)$")


def sem_acento(texto) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "")).lower()
    return "".join(c for c in t if not unicodedata.combining(c))


def _juntar_medidas(t: str) -> str:
    t = re.sub(r"(\d)\s*[.,]\s*(\d)", r"\1.\2", t)
    t = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:litros?|lts?|l)\b", r"\1l", t)
    t = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:mililitros?|mls?|ml)\b", r"\1ml", t)
    t = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:gramas?|grs?|g)\b", r"\1g", t)
    return re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:quilos?|kilos?|kgs?|kg)\b", r"\1kg", t)


def palavras(nome) -> frozenset:
    """Palavras que identificam o item: sem acento, sem enfeite, com o tamanho padronizado."""
    t = sem_acento(nome)
    t = re.sub(r"sem\s+acucar", "zero", t)
    t = re.sub(r"mango\s*loco|mongo\s*loco|mongoloko|mangoloko|mangoloco|mongoloco", "mango loco", t)
    t = _juntar_medidas(re.sub(r"[^a-z0-9.,\s]", " ", t))
    out = {_IGUAIS.get(p, p) for p in re.findall(r"[a-z0-9.]+", t)}
    out = {p.strip(".") for p in out} - {""}
    if "lata" in out:  # lata de refrigerante é a de 350 ml
        out.discard("lata")
        if not any(_TAMANHO.match(p) for p in out):
            out = {p for p in out if p != "350"} | {"350ml"}
    out = {f"{p}ml" if p in ("350", "473", "500", "600") else p for p in out}
    if "tonica" in out:
        out -= {"agua", "antartica"}
    return frozenset(out - _VAZIAS)


def chave(nome) -> str:
    """Chave estável do nome vendido ("Salomão - O Principe" e "Salomao - O Principe" dão a mesma)."""
    return " ".join(sorted(palavras(nome)))


def _tamanhos(p) -> frozenset:
    return frozenset(x for x in p if _TAMANHO.match(x))


def casar(nome, itens: list, nome_de=lambda i: i.get("name")) -> dict | None:
    """O item com o MESMO nome. Tamanho pode faltar de um dos lados, se sobrar um item só."""
    alvo = palavras(nome)
    if not alvo - _tamanhos(alvo):
        return None
    pares = [(palavras(nome_de(i)), i) for i in itens]
    iguais = [i for p, i in pares if p == alvo]
    if iguais:
        return iguais[0] if len(iguais) == 1 else None
    base, tam = alvo - _tamanhos(alvo), _tamanhos(alvo)
    quase = [i for p, i in pares if p - _tamanhos(p) == base and (not tam or not _tamanhos(p))]
    return quase[0] if len(quase) == 1 else None


def casar_produto(nome, produtos: list) -> dict | None:
    """Produto do cardápio com o nome que veio do app: igual, ou só o nome próprio ("Gideão - Coragem...")."""
    alvo = palavras(nome)
    iguais = [p for p in produtos if palavras(p.get("name")) == alvo]
    if iguais:
        return iguais[0]  # nome repetido no cardápio: a baixa é por nome, tanto faz qual
    curto = []
    for p in produtos:
        q = palavras(p.get("name"))
        if (len(q) == 1 and q < alvo and sem_acento(nome).strip().startswith(next(iter(q)))) \
                or (len(alvo) == 1 and alvo < q and sem_acento(p.get("name")).strip().startswith(next(iter(alvo)))):
            curto.append(p)
    return curto[0] if len(curto) == 1 else None


def bebida_do_texto(texto, bebidas: list) -> dict | None:
    """Refri em lata citado na observação do combo ("pode ser coca zero?"). Dois citados: None."""
    t = palavras(texto)
    achadas = {}
    for b in bebidas:
        p = palavras(b.get("name"))
        if _tamanhos(p) == {"350ml"} and p - {"350ml"} and p - {"350ml"} <= t:
            achadas[b["id"]] = (p, b)
    # "coca zero" também contém "coca": fica só o nome mais completo.
    finais = [b for p, b in achadas.values() if not any(p < q for q, _ in achadas.values())]
    if len(finais) == 1:
        return finais[0]
    return None


def parecido(nome, itens: list) -> tuple[dict | None, bool]:
    """(melhor item ou None, certeza). Sem certeza, a tela pede para conferir."""
    certo = casar(nome, itens)
    if certo:
        return certo, True
    alvo = palavras(nome)
    if not alvo:
        return None, False
    notas = []
    for i in itens:
        p = palavras(i.get("name"))
        if not p:
            continue
        junto = SequenceMatcher(None, "".join(sorted(alvo)), "".join(sorted(p))).ratio()
        cada = [max(SequenceMatcher(None, a, b).ratio() for b in p) for a in alvo]
        volta = [max(SequenceMatcher(None, a, b).ratio() for b in alvo) for a in p]
        nota = max(junto, 0.65 * sum(cada) / len(cada) + 0.35 * sum(volta) / len(volta))
        ta, tb = _tamanhos(alvo), _tamanhos(p)
        if ta and tb and ta != tb:
            nota -= 0.3
        if ("zero" in alvo) != ("zero" in p):
            nota -= 0.15
        notas.append((nota, i))
    notas.sort(key=lambda x: -x[0])
    return (notas[0][1], False) if notas and notas[0][0] >= 0.7 else (None, False)


# ------------------------------------------------------------------ lista falada
_UNID = {"zero": None, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "meia": 6,
         "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12, "treze": 13, "quatorze": 14, "catorze": 14,
         "quinze": 15, "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19, "vinte": 20, "trinta": 30,
         "quarenta": 40, "cinquenta": 50, "sessenta": 60, "setenta": 70, "oitenta": 80, "noventa": 90, "cem": 100,
         "cento": 100, "duzentos": 200, "duzentas": 200, "trezentos": 300, "trezentas": 300, "quatrocentos": 400,
         "quinhentos": 500, "seiscentos": 600, "setecentos": 700, "oitocentos": 800, "novecentos": 900, "mil": 1000}
_FARDO = {"fardo", "fardos", "caixa", "caixas", "pacote", "pacotes", "engradado", "engradados", "bandeja", "bandejas"}
_MEDIDA = {"kg": "kg", "g": "g", "l": "L", "ml": "ml"}
_ENFEITE = {"comprei", "compramos", "chegou", "chegaram", "peguei", "pegamos", "mais", "tambem", "ai", "entao", "de", "e", "foi",
            "foram", "hoje", "gente", "a", "o", "os", "as"}


def _numeros(texto: str) -> list:
    """Palavras do texto, com os números por extenso virando float ("vinte e quatro" -> 24.0)."""
    t = _juntar_medidas(re.sub(r"[^a-z0-9.,\s]", " ", sem_acento(texto)))
    brutas = re.findall(r"\d+(?:\.\d+)?(?:ml|kg|l|g)?|[a-z][a-z0-9]*", t)
    out, i = [], 0
    while i < len(brutas):
        p = brutas[i]
        if p == "meia" and brutas[i + 1:i + 2] == ["duzia"]:
            out.append(6.0)
            i += 2
            continue
        if _UNID.get(p) and not (p == "meia"):
            total, ultimo = float(_UNID[p]), _UNID[p]
            i += 1
            while i < len(brutas):
                salto = 2 if brutas[i] == "e" and i + 1 < len(brutas) else 1
                prox = _UNID.get(brutas[i + salto - 1])
                if prox == 1000 and total < 1000:
                    total, ultimo = total * 1000, 1000
                elif prox and prox < ultimo and (salto == 2) and (ultimo >= 100 or (ultimo >= 20 and prox < 10)):
                    total, ultimo = total + prox, prox
                else:
                    break
                i += salto
            out.append(total)
            continue
        if p in ("duzia", "duzias"):
            if out and isinstance(out[-1], float):
                out[-1] *= 12
            else:
                out.append(12.0)
        elif re.fullmatch(r"\d+(?:\.\d+)?", p):
            out.append(float(p))
        else:
            out.append(p)
        i += 1
    # "2 litros" escrito por extenso: número seguido de medida.
    final = []
    for p in out:
        m = {"litro": "l", "litros": "l", "ml": "ml", "kg": "kg", "quilo": "kg", "quilos": "kg", "kilo": "kg", "kilos": "kg",
             "grama": "g", "gramas": "g", "mililitros": "ml"}.get(p) if isinstance(p, str) else None
        if m and final and isinstance(final[-1], float):
            final[-1] = f"{final[-1]:g}{m}"
        else:
            final.append(p)
    return final


def _linha(qtd, nome: list, medida, fardos) -> dict | None:
    while nome and nome[0] in _ENFEITE:
        nome = nome[1:]
    while nome and nome[-1] in ("e", "de", "mais", "a", "o"):
        nome = nome[:-1]
    if not nome:
        return None
    return {"nome": " ".join(f"{p:g}" if isinstance(p, float) else p for p in nome), "quantidade": qtd,
            "medida": medida, "fardo_sem_conta": bool(fardos)}


def lista_falada(texto: str) -> list:
    """[{nome, quantidade, medida, fardo_sem_conta}] na ordem em que foi falado."""
    linhas = []
    for pedaco in re.split(r"[\n;]|,(?!\d)|\.(?=\s|$)", str(texto or "")[:4000]):
        ps = _numeros(pedaco)
        while ps and ps[0] in _ENFEITE:
            ps = ps[1:]
        if not ps:
            continue
        numeros = [i for i, p in enumerate(ps) if isinstance(p, float)]
        if isinstance(ps[0], str) and not re.match(r"\d", ps[0]) and numeros == [len(ps) - 1]:
            linhas.append(_linha(ps[-1], ps[:-1], None, False))  # "pão brioche 200"
            continue
        qtd, nome, medida, fardos = None, [], None, False
        i = 0
        while i < len(ps):
            p = ps[i]
            tamanho = isinstance(p, str) and re.fullmatch(r"([\d.]+)(ml|kg|l|g)", p)
            # 350, 500, 600 depois do nome é o tamanho da bebida, e não outra compra.
            solto = isinstance(p, float) and nome and p in (350, 473, 500, 600) and ps[i + 1:i + 2] != ["de"]
            if (isinstance(p, float) and not solto) or (tamanho and not nome and qtd is None):
                if nome or qtd is not None:
                    linhas.append(_linha(qtd, nome, medida, fardos))
                    qtd, nome, medida, fardos = None, [], None, False
                if tamanho:
                    qtd, medida = float(tamanho[1]), _MEDIDA[tamanho[2]]
                else:
                    qtd = p
                    if ps[i + 1:i + 2] and ps[i + 1] in _FARDO:
                        i += 1
                        com = 2 if ps[i + 1:i + 2] in (["de"], ["com"]) else 1
                        if len(ps) > i + com and isinstance(ps[i + com], float):  # "2 fardos de 12"
                            qtd *= ps[i + com]
                            i += com
                        else:
                            fardos = True
            else:
                nome.append(f"{p:g}ml" if solto else p)
            i += 1
        if nome or qtd is not None:
            linhas.append(_linha(qtd, nome, medida, fardos))
    return [x for x in linhas if x][:100]
