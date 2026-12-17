"""Publicações normativas recentes no Diário da Justiça Eletrônico do TSE."""
import html
import re
import subprocess
import urllib.parse
import urllib.request

from .base import FonteIndisponivel, data_iso, hash_texto, limpar_texto, normalizar

INDEX = "https://www.tse.jus.br/"
INDEX_PAGINA = "https://www.tse.jus.br/paginainicial"
HOST = "dje-rest.tse.jus.br"
PATH = "/dje/rest/downloadDiario"
MONTHS = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()
MAX_PDF = 30 * 1024 * 1024
ACT = re.compile(
    r"(?im)^\s*((?:RESOLU[ÇC][ÃA]O(?: CONJUNTA)?|PORTARIA(?: CONJUNTA)?|INSTRU[ÇC][ÃA]O NORMATIVA)"
    r"(?:\s+TSE)?\s+N[º°o.]?\s*[\d.]+\s*,?\s*DE\s+\d{1,2}\s+DE\s+[A-ZÇ]+\s+DE\s+\d{4}\.?)[ \t]*$"
)


def editions(markup):
    found = {}
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", markup, re.I | re.S):
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.I | re.S)
        if len(cells) != 3:
            continue
        link = re.search(r'href="([^"]+)"', cells[2], re.I)
        if not link:
            continue
        url = urllib.parse.urlsplit(html.unescape(link[1]))
        if (url.scheme, url.netloc, url.path) != ("https", HOST, PATH):
            continue
        q = urllib.parse.parse_qs(url.query)
        date = re.fullmatch(r"(\d{1,2}) de ([a-z]+) de (\d{4})",
                            normalizar(limpar_texto(cells[1], 80)))
        num = limpar_texto(cells[0], 12)
        if (not date or date[2] not in MONTHS or not re.fullmatch(r"\d{1,4}", num)
                or q != {"tribunal": ["TSE"], "numDiario": [num], "anoDiario": [date[3]]}):
            continue
        stamp = data_iso(f"{date[1]}/{MONTHS.index(date[2]) + 1:02}/{date[3]}")
        if stamp:
            found[(date[3], num)] = (url.geturl(), stamp)
    return list(found.values())[:3]


def coletar_indice(ctx, hoje):
    """Tenta os dois índices publicados pelo próprio TSE, sem relaxar a validação."""
    erros = []
    for url in (INDEX_PAGINA, INDEX):
        ctx.checar(5)
        resposta = ctx.cliente.get(url, timeout=8)
        if not resposta.ok:
            erros.append(resposta.erro or f"HTTP {resposta.status}")
            continue
        elegiveis = [(link, stamp) for link, stamp in editions(resposta.texto) if stamp <= hoje]
        if elegiveis:
            return elegiveis
        erros.append("sem edições publicadas para a data")
    raise FonteIndisponivel("índice do DJE indisponível: " + "; ".join(erros))


class _SamePublisher(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        p = urllib.parse.urlsplit(newurl)
        if p.scheme != "https" or p.netloc != HOST:
            raise FonteIndisponivel("redirecionamento inesperado do DJE")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url):
    req = urllib.request.Request(url, headers={"Accept": "application/pdf,application/octet-stream"})
    with urllib.request.build_opener(_SamePublisher()).open(req, timeout=14) as response:
        body = response.read(MAX_PDF + 1)
    if len(body) > MAX_PDF or not body.startswith(b"%PDF-"):
        raise FonteIndisponivel("edição do DJE inválida ou acima do limite")
    return subprocess.run(
        ["pdftotext", "-layout", "-", "-"], input=body, capture_output=True,
        timeout=12, check=True,
    ).stdout.decode("utf-8", "replace")


def acts(text, url, stamp):
    if "diario da justica eletronico" not in normalizar(text[:400]):
        raise FonteIndisponivel("PDF sem cabeçalho oficial do DJE")
    pages = text.split("\f")
    for index, page in enumerate(pages, 1):
        # O índice reproduz os títulos, mas não traz o corpo dos atos.
        if re.search(r"(?im)^\s*ÍNDICE DE DATAS DE PUBLICAÇÃO\s*$", page):
            break
        for match in ACT.finditer(page):
            titulo = limpar_texto(match[1], 230)
            resto = page[match.end():].strip()
            prox = ACT.search(resto)
            if prox:
                resto = resto[:prox.start()]
            descricao = limpar_texto(resto.split("Diário da Justiça Eletrônico do")[0], 650)
            if not descricao:
                continue
            chave = hash_texto(titulo).split(":")[1]
            tipo = "portaria" if normalizar(titulo).startswith("portaria") else (
                "resolucao" if normalizar(titulo).startswith("resolucao") else "instrucao_normativa")
            yield {"titulo": titulo, "link": f"{url}#page={index}", "data": stamp,
                   "descricao": descricao, "tipo": tipo, "tipo_ato": tipo,
                   "id_publicacao": chave}
