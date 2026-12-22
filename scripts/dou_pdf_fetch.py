#!/usr/bin/env python3
"""Fetch one regular DOU issue for offline review. No production writes."""
import argparse
from datetime import date
from hashlib import file_digest, sha256
import html
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import subprocess

from dou_pdf_review import LIMIT, VIEW, review

ROOT = "https://pesquisa.in.gov.br/imprensa/core/"
HOSTS = {"pesquisa.in.gov.br", "download.in.gov.br"}
MAX_HTML = 1024 * 1024
# O inventário só lê metadados; não herda o teto de download de PDFs.
MAX_LISTED_PAGES = 9999


class EditionError(ValueError):
    """Safe message: only fixed reasons, never a response body or URL."""


class SameOfficialOrigin(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urlsplit(req.full_url), urlsplit(newurl)
        if (new.scheme != "https" or new.netloc != old.netloc or new.netloc not in HOSTS):
            raise EditionError("redirecionamento fora da origem esperada")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def issue(index, day):
    stamp = day.strftime("%d/%m/%Y")
    datestr = day.strftime("%Y_%m_%d")
    path = f"/sgpub/do/secao1/{day.year}/{datestr}/{datestr}_ASSINADO_do1.pdf"
    found = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", index, flags=re.S | re.I):
        actions = [html.unescape(href) for href in re.findall(r"redirecionaSelect\('([^']+)'\)", row)]
        views = [parse_qs(urlsplit(link).query) for link in actions
                 if urlsplit(link).path == "../jsp/visualiza/index.jsp"]
        if not any(v.get("jornal") == ["515"] and v.get("data") == [stamp] for v in views):
            continue
        pdfs = [link for link in actions if urlsplit(link).scheme == "https"
                and urlsplit(link).netloc == "download.in.gov.br" and urlsplit(link).path == path]
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)
        values = [html.unescape(re.sub(r"<[^>]+>", "", cell)).strip() for cell in cells]
        if (len(pdfs) != 1 or len(values) != 5 or values[2] != stamp
                or not values[1].isdigit() or not values[3].isdigit()
                or not any(v.get("totalArquivos") == [values[3]] for v in views
                           if v.get("jornal") == ["515"] and v.get("data") == [stamp])):
            raise EditionError("metadados conflitantes no índice oficial")
        edition, pages = int(values[1]), int(values[3])
        if not 1 <= edition <= 366 or not 1 <= pages <= 600:
            raise EditionError("metadados fora dos limites")
        found.append((edition, pages, pdfs[0]))
    if len(found) != 1:
        raise EditionError("edição regular da data não identificada de forma única")
    return found[0]


def read_html(opener, request):
    with opener.open(request, timeout=12) as f:
        payload = f.read(MAX_HTML + 1)
    if len(payload) > MAX_HTML:
        raise EditionError("página excedeu limite de tamanho")
    return payload.decode("utf-8", errors="replace")


def get_listing(opener, day, all_sections=False):
    form = read_html(opener, ROOT + "start.action")
    choices = re.findall(r'name="edicao\.jornal" value="([\d,]+)" id="chk_relacao_([134])"', form)
    requested = {"1", "3", "4"} if all_sections else {"1"}
    selected = [(value, slot) for value, slot in choices if slot in requested]
    if sorted(slot for _, slot in selected) != sorted(requested):
        raise EditionError("formulário oficial não reconhecido")
    ddmm = day.strftime("%d/%m")
    payload = urlencode([("edicao.jornal", value) for value, _ in selected] +
                        [("edicao.jornal_hidden", ""), ("edicao.dtInicio", ddmm),
                         ("edicao.dtFim", ddmm), ("edicao.ano", day.year)]).encode()
    return read_html(opener, Request(ROOT + "jornalList.action", data=payload))


def coverage_manifest(index, day):
    """Inventory, never a declaration of downloaded or processed coverage."""
    stamp = day.strftime("%d/%m/%Y")
    result = {}
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", index, flags=re.S | re.I):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.S | re.I)
        values = [html.unescape(re.sub(r"<[^>]+>", "", cell)).strip() for cell in cells]
        if not values or not re.match(r"^(?:DOU|Diário Oficial da União) - Seção ", values[0]):
            continue
        if len(values) != 5 or values[2] != stamp or not values[1].isdigit() or not values[3].isdigit():
            raise EditionError("edição do DOU com data ou metadados inválidos")
        label = re.fullmatch(r"(?:DOU|Diário Oficial da União) - Seção ([123])(?: - Edição Extra ([A-Z]))?", values[0])
        if not label or not 1 <= int(values[1]) <= 366 or not 1 <= int(values[3]) <= MAX_LISTED_PAGES:
            raise EditionError("edição do DOU não reconhecida no índice")
        actions = [html.unescape(x) for x in re.findall(r"redirecionaSelect\('([^']+)'\)", row)]
        views = [parse_qs(urlsplit(x).query) for x in actions
                 if urlsplit(x).path == "../jsp/visualiza/index.jsp" and not urlsplit(x).netloc]
        codes = {v.get("jornal", [""])[0] for v in views if v.get("data") == [stamp]
                 and v.get("totalArquivos") == [values[3]] and v.get("pagina") == ["1"]}
        if len(codes) != 1:
            raise EditionError("links oficiais inconsistentes no índice")
        code = codes.pop()
        if not re.fullmatch(r"\d{1,4}", code) or code in result:
            raise EditionError("código de edição inválido ou duplicado")
        query = urlencode({"jornal": code, "data": stamp, "pagina": 1})
        result[code] = {"secao": int(label[1]), "extra": label[2], "numero": int(values[1]),
                        "paginas_anunciadas": int(values[3]), "url_oficial": f"{VIEW}?{query}",
                        "estado": "listada; não coletada"}
    if not result:
        raise EditionError("nenhuma edição com metadados verificáveis; não presumir cobertura")
    return {"data": day.isoformat(), "edicoes": list(result.values())}


def fetch(day):
    opener = build_opener(SameOfficialOrigin())
    number, pages, pdf_url = issue(get_listing(opener, day), day)
    with TemporaryDirectory(prefix="dou-pdf-") as folder:
        path = Path(folder) / "edicao.pdf"
        import time
        until = time.monotonic() + 55
        with opener.open(pdf_url, timeout=12) as remote, path.open("wb") as out:
            total = 0
            while chunk := remote.read(1024 * 1024):
                if total == 0 and not chunk.startswith(b"%PDF-"):
                    raise EditionError("arquivo oficial não é PDF")
                total += len(chunk)
                if total > LIMIT or time.monotonic() > until:
                    raise EditionError("download excedeu o orçamento de tamanho ou tempo")
                out.write(chunk)
        converted = subprocess.run(["pdftotext", "-raw", str(path), "-"], check=True,
                                   capture_output=True, timeout=30)
        result = review(converted.stdout.decode("utf-8"), day, number, pages)
        with path.open("rb") as f:
            result["sha256_pdf"] = file_digest(f, "sha256").hexdigest()
        version = subprocess.run(["pdftotext", "-v"], check=True, capture_output=True, timeout=5)
        result["extrator"] = version.stderr.decode("utf-8", errors="replace").splitlines()[0]
        result["sha256_texto"] = sha256(converted.stdout).hexdigest()
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=date.fromisoformat, required=True)
    parser.add_argument("--listar", action="store_true", help="somente inventário, sem baixar PDFs")
    args = parser.parse_args()
    try:
        if args.listar:
            opener = build_opener(SameOfficialOrigin())
            result = coverage_manifest(get_listing(opener, args.data, all_sections=True), args.data)
        else:
            result = fetch(args.data)
    except EditionError as error:
        raise SystemExit(f"Coleta de PDF não verificada: {error}") from None
    except (OSError, URLError, ValueError, subprocess.SubprocessError) as error:
        # Não vazar a URL temporária que a Imprensa Nacional emite para o download.
        raise SystemExit(f"Coleta de PDF não verificada ({type(error).__name__})") from None
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
