#!/usr/bin/env python3
"""Fetch one regular DOU issue for offline review. No production writes."""
import argparse
from datetime import date
import html
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import subprocess

from dou_pdf_review import LIMIT, review

ROOT = "https://pesquisa.in.gov.br/imprensa/core/"
HOSTS = {"pesquisa.in.gov.br", "download.in.gov.br"}
MAX_HTML = 1024 * 1024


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


def fetch(day):
    opener = build_opener(SameOfficialOrigin())
    form = read_html(opener, ROOT + "start.action")
    choices = re.findall(r'name="edicao\.jornal" value="([\d,]+)" id="chk_relacao_1"', form)
    if len(choices) != 1 or "515" not in choices[0].split(","):
        raise EditionError("formulário oficial não reconhecido")
    ddmm = day.strftime("%d/%m")
    payload = urlencode({"edicao.jornal": choices[0], "edicao.jornal_hidden": "",
                         "edicao.dtInicio": ddmm, "edicao.dtFim": ddmm,
                         "edicao.ano": day.year}).encode()
    listing = read_html(opener, Request(ROOT + "jornalList.action", data=payload))
    number, pages, pdf_url = issue(listing, day)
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
        return review(converted.stdout.decode("utf-8"), day, number, pages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    try:
        result = fetch(args.data)
    except EditionError as error:
        raise SystemExit(f"Coleta de PDF não verificada: {error}") from None
    except (OSError, URLError, ValueError, subprocess.SubprocessError) as error:
        # Não vazar a URL temporária que a Imprensa Nacional emite para o download.
        raise SystemExit(f"Coleta de PDF não verificada ({type(error).__name__})") from None
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
