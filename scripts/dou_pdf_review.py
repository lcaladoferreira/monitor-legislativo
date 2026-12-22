#!/usr/bin/env python3
"""Index verified PDF pages for DOU curation, without changing source health.

Input: a regular Seção 1 edition obtained from the official DOU edition list.
This is a review queue, not an act parser: words on the same page may belong
to different acts, and regular Section 1 does not cover extras or Sections 2/3.
"""
import argparse
from datetime import date
from hashlib import file_digest
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode

from sources.base import TOPICOS_BUSCA, normalizar

MONTHS = ("janeiro fevereiro março abril maio junho julho agosto setembro outubro "
          "novembro dezembro").split()
VIEW = "https://pesquisa.in.gov.br/imprensa/jsp/visualiza/index.jsp"
LIMIT = 100 * 1024 * 1024


def review(text, day, edition, pages):
    if not 1 <= pages <= 600 or not 1 <= edition <= 366:
        raise ValueError("limite de páginas ou número de edição inválido")
    raw_pages = text.split("\f")
    if raw_pages[-1].strip() == "":
        raw_pages.pop()
    if len(raw_pages) != pages:
        raise ValueError("número de páginas difere do índice oficial")
    date_label = normalizar(f"{day.day} de {MONTHS[day.month-1]} de {day.year}")
    edition_pattern = re.compile(rf"\bn\s*[oº]?\.?\s*{edition}\b")
    selected = []
    for n, page in enumerate(raw_pages, start=1):
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        header = normalizar(" ".join(lines[:15]))
        page_code = f"0515{day:%Y%m%d}{n:05d}"
        if not (date_label in header and edition_pattern.search(header)
                and "issn 1677-7042" in header and page_code in header):
            raise ValueError(f"cabeçalho da edição não confirmado na página {n}")
        txt = normalizar(" ".join(lines))
        hits = [term for term in TOPICOS_BUSCA
                if re.search(r"\b" + re.escape(normalizar(term)) + r"s?\b", txt)]
        if hits:
            params = urlencode({"jornal": 515, "pagina": n, "data": day.strftime("%d/%m/%Y")})
            selected.append({"pagina": n, "termos": hits, "url_oficial": f"{VIEW}?{params}"})
    return {"edicao": edition, "data": day.isoformat(), "secao": "1 regular",
            "paginas_verificadas": pages, "candidatas_a_revisao": selected,
            "cobertura": "Somente esta edição; não verifica atos, extras ou outras seções."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pdf", type=Path)
    p.add_argument("--data", required=True, type=date.fromisoformat)
    p.add_argument("--edicao", required=True, type=int)
    p.add_argument("--paginas", required=True, type=int)
    a = p.parse_args()
    if not 1 <= a.pdf.stat().st_size <= LIMIT:
        p.error("PDF acima do limite")
    raw = subprocess.run(["pdftotext", "-raw", str(a.pdf.resolve()), "-"], check=True,
                         capture_output=True, timeout=30).stdout.decode("utf-8")
    out = review(raw, a.data, a.edicao, a.paginas)
    with a.pdf.open("rb") as f:
        out["sha256_pdf"] = file_digest(f, "sha256").hexdigest()
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
