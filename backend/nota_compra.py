"""Nota de compra lida pela câmera: QR da NFC-e, cupom SAT ou chave da NF-e.

`ler_codigo` é puro: tira a chave de acesso e o que mais o QR trouxer. O QR da
NFC-e normal só traz a chave, sem o valor. Por isso `consultar_sefaz` abre a página
pública da nota (a mesma que o celular abre) e lê valor, loja, data e itens.

Segurança: o endereço consultado é sempre montado aqui, nunca o que veio do QR, e
os redirecionamentos só são seguidos dentro de fazenda.sp.gov.br.
Se a SEFAZ não responder ou a página mudar, o resultado é None e a pessoa digita o valor.
"""
import logging
import re
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote, urljoin, urlsplit

logger = logging.getLogger(__name__)

# Categoria simples da tela -> (rótulo, categoria do Financeiro).
# "insumos" são as compras comparadas com o CMV; o resto entra como despesa comum.
TIPOS = {
    "carne": ("Carne", "insumos"),
    "pao": ("Pão", "insumos"),
    "mercado": ("Mercado", "insumos"),
    "hortifruti": ("Hortifruti", "insumos"),
    "frios": ("Frios e laticínios", "insumos"),
    "bebidas": ("Bebidas", "insumos"),
    "embalagens": ("Embalagens", "insumos"),
    "limpeza": ("Limpeza", "outros"),
    "gas": ("Gás", "gas"),
    "combustivel": ("Combustível", "outros"),
    "manutencao": ("Manutenção", "manutencao"),
    "outros": ("Outros", "outros"),
}

# UF, ano/mês, CNPJ (pode ter letras), modelo, série, número, emissão, código e dígito.
_CHAVE = r"\d{6}[0-9A-Z]{12}\d{26}"
_CHAVE_RE = re.compile(_CHAVE)
MODELOS = {"55": "NF-e", "65": "NFC-e", "59": "SAT"}
SEFAZ_SP = "https://www.nfce.fazenda.sp.gov.br/qrcode?p="
TIMEOUT_S = 8
MAX_BYTES = 1_500_000
MAX_ITENS = 300


def digito_ok(chave: str) -> bool:
    soma = sum((ord(c) - 48) * (2 + i % 8) for i, c in enumerate(reversed(chave[:43])))
    resto = soma % 11
    return int(chave[43]) == (0 if resto < 2 else 11 - resto)


def _valor(texto) -> float | None:
    """'1.234,56' ou '1234.56' -> 1234.56. None quando não é valor positivo."""
    t = str(texto or "").strip()
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        v = round(float(t), 2)
    except ValueError:
        return None
    return v if 0 < v <= 1_000_000 else None


def ler_codigo(texto: str) -> dict:
    """Dados do QR ou da chave digitada. ValueError com a mensagem para a tela."""
    bruto = str(texto or "").strip()
    param, valor, dia = None, None, None
    if re.match(r"https?://", bruto, re.I):
        partes = urlsplit(bruto)
        consulta = parse_qs(partes.query)
        param = (consulta.get("p") or [None])[0]
        alvo = param or (consulta.get("chNFe") or [""])[0]
        valor = _valor((consulta.get("vNF") or [None])[0])
    else:
        alvo = bruto
    campos = [c.strip() for c in alvo.split("|")]
    chave = re.sub(r"[\s.\-/]", "", campos[0]).upper()
    if chave.startswith("CFE"):
        chave = chave[3:]
    if not _CHAVE_RE.fullmatch(chave):
        raise ValueError("Esse código não é de uma nota. Aponte para o QR da nota ou digite os 44 números da chave")
    if not digito_ok(chave):
        raise ValueError("A chave da nota não confere. Leia de novo ou confira os números")
    modelo = chave[20:22]
    if modelo not in MODELOS:
        raise ValueError("Esse tipo de nota não é aceito aqui")
    if param and len(campos) >= 3 and campos[2] == "2":
        raise ValueError("Essa nota é de teste (homologação) e não vale como compra")
    if param and len(campos) >= 7:  # emitida sem internet: o QR traz o dia e o valor
        dia = campos[3] if re.fullmatch(r"\d{1,2}", campos[3]) else None
        valor = _valor(campos[4])
    data = None
    if modelo == "59" and len(campos) >= 3:  # SAT: chave|AAAAMMDDHHMMSS|valor|...
        valor = _valor(campos[2])
        try:
            data = datetime.strptime(campos[1][:8], "%Y%m%d").date().isoformat()
        except ValueError:
            pass
    elif dia:
        try:
            data = date(2000 + int(chave[2:4]), int(chave[4:6]), int(dia)).isoformat()
        except ValueError:
            pass
    return {"chave": chave, "modelo": MODELOS[modelo], "cnpj": chave[6:20],
            "numero_nota": str(int(chave[25:34])) if modelo != "59" else str(int(chave[31:37])),
            "valor": valor, "data": data, "param": param}


def endereco_consulta(lido: dict) -> str | None:
    """Só NFC-e de São Paulo tem consulta pública sem captcha pelo QR."""
    if lido["modelo"] != "NFC-e" or not lido["chave"].startswith("35"):
        return None
    param = lido.get("param")
    if not param or len(param) > 1500:
        param = f"{lido['chave']}|3|1"
    return SEFAZ_SP + quote(param, safe="")


class _Texto(HTMLParser):
    """Texto da página, um pedaço por linha, e o nome da loja (class txtTopo)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.linhas, self.loja = [], None
        self._pular, self._topo = 0, False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._pular += 1
        classes = (dict(attrs).get("class") or "").split()
        self._topo = "txtTopo" in classes and self.loja is None

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._pular:
            self._pular -= 1
        self._topo = False

    def handle_data(self, data):
        t = re.sub(r"\s+", " ", data).strip()
        if not t or self._pular:
            return
        if self._topo:
            self.loja, self._topo = t[:120], False
        self.linhas.append(t)


_NUM = r"([\d.]*\d(?:,\d+)?)"
_ITEM = re.compile(
    r"Qtde\.?\s*:\s*" + _NUM + r"\s*UN\s*:\s*(\S{1,10})\s*Vl\.?\s*Unit\.?\s*:\s*" + _NUM
    + r"\s*Vl\.?\s*Total\s*" + _NUM, re.I)


def ler_pagina(html: str, chave: str) -> dict | None:
    """Valor, loja, data e itens da página da NFC-e. None quando não achou o total."""
    p = _Texto()
    p.feed(html)
    texto = "\n".join(p.linhas)
    compacto = re.sub(r"[\s.\-/]", "", texto).upper()
    achadas = set(re.findall(r"(?=(" + _CHAVE + r"))", compacto))
    if achadas and chave not in achadas:
        return None  # página de outra nota
    total = (re.search(r"Valor\s+a\s+pagar\s*R\$\s*:?\s*" + _NUM, texto, re.I)
             or re.search(r"Valor\s+total\s*R\$\s*:?\s*" + _NUM, texto, re.I))
    valor = _valor(total.group(1)) if total else None
    if valor is None:
        return None
    loja = p.loja
    if not loja:
        i = next((i for i, t in enumerate(p.linhas) if t.upper().startswith("CNPJ")), 0)
        loja = p.linhas[i - 1][:120] if i else None
    data = None
    m = re.search(r"Emiss[ãa]o\s*:?\s*(\d{2})/(\d{2})/(\d{4})", texto, re.I)
    if m:
        try:
            data = date(int(m[3]), int(m[2]), int(m[1])).isoformat()
        except ValueError:
            pass
    itens, fim = [], 0
    for m in _ITEM.finditer(texto):
        antes = [t for t in texto[fim:m.start()].split("\n")
                 if t.strip() and not re.match(r"\(?\s*C[óo]digo|^[\d\s()]+$", t, re.I)]
        fim = m.end()
        if antes:
            itens.append({"nome": antes[-1][:120], "quantidade": _decimal(m[1]), "unidade": m[2][:10],
                          "valor_unitario": _decimal(m[3]), "valor_total": _decimal(m[4])})
    return {"valor": valor, "fornecedor": loja, "data": data, "itens": itens[:MAX_ITENS]}


def _decimal(t: str) -> float:
    return float(t.replace(".", "").replace(",", "."))


def _host_ok(url: str) -> bool:
    u = urlsplit(url)
    host = (u.hostname or "").lower()
    return u.scheme == "https" and u.port in (None, 443) and host.endswith(".fazenda.sp.gov.br")


async def _baixar(url: str) -> str | None:
    import httpx
    async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False,
                                 headers={"User-Agent": "GestorResto/1.0", "Accept": "text/html"}) as cliente:
        for _ in range(5):
            if not _host_ok(url):
                return None
            async with cliente.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers.get("location", ""))
                    continue
                if r.status_code != 200:
                    return None
                corpo = b""
                async for pedaco in r.aiter_bytes():
                    corpo += pedaco
                    if len(corpo) > MAX_BYTES:
                        return None
                return corpo.decode(r.encoding or "utf-8", errors="replace")
    return None


async def consultar_sefaz(lido: dict) -> dict | None:
    """Dados da página pública da nota. Nunca levanta erro: sem resposta, None."""
    import asyncio
    url = endereco_consulta(lido)
    if not url:
        return None
    try:
        html = await asyncio.wait_for(_baixar(url), TIMEOUT_S + 4)
        dados = ler_pagina(html, lido["chave"]) if html else None
    except Exception as e:  # rede, TLS, página quebrada: a tela segue com o valor digitado
        logger.warning(f"Consulta da NFC-e falhou ({type(e).__name__})")
        return None
    if dados is None:
        logger.warning("Consulta da NFC-e sem o valor da nota")
    return dados
