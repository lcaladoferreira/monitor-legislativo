#!/usr/bin/env python3
"""Verify a manually identified act against its official PDF, without
matching free-text pages to acts or reporting source coverage.
"""
import argparse
import json
from pathlib import Path
import subprocess
from datetime import date
from hashlib import sha256
import re
from urllib.parse import urlencode

from dou_pdf_review import LIMIT, VIEW, review
from sources.base import normalizar


def verify_act(text, day, edition, pages, *, start, end, organ, title, excerpt):
    review(text, day, edition, pages)
    if not 1 <= start <= end <= pages or end - start > 4:
        raise ValueError("intervalo inválido")
    if min(len(normalizar(organ)), len(normalizar(title))) < 12 or len(normalizar(excerpt)) < 35:
        raise ValueError("evidência insuficiente")
    source = text.split("\f")
    anchor = [normalizar(line) for line in source[start - 1].splitlines() if line.strip()]
    indexes = [idx for idx, line in enumerate(anchor) if line == normalizar(title)]
    if len(indexes) != 1 or normalizar(organ) not in anchor[max(0, indexes[0]-4):indexes[0]]:
        raise ValueError("título e órgão não aparecem juntos na página inicial")
    raw_lines = [line for line in source[start - 1].splitlines() if line.strip()]
    selected_pages = ["\n".join(raw_lines[indexes[0]+1:])] + source[start:end]
    # Uma continuidade ambígua não vira ato. Marcadores de outros atos
    # numerados ou retificações anteriores ao trecho encerram a verificação.
    boundary = re.compile(
        r"^(?:(?:RESOLU[ÇC][AÃ]O|PORTARIA|INSTRU[ÇC][AÃ]O NORMATIVA|LEI|DECRETO|"
        r"MEDIDA PROVIS[ÓO]RIA|ATO|EDITAL|DESPACHO)[^a-z\n]{0,120}(?:N[º°o.]|DE [0-9])"
        r"[^a-z\n]*|RETIFICA[ÇC][AÃ]O|REPUBLICA[ÇC][AÃ]O)$", re.M)
    before = []
    for n, raw in enumerate(selected_pages, start=start):
        for m in boundary.finditer(raw):
            before.append((n, len(normalizar(raw[:m.start()]))))
    evidence = normalizar(selected_pages[-1])
    pos = evidence.find(normalizar(excerpt))
    if pos < 0 or evidence.count(normalizar(excerpt)) != 1:
        raise ValueError("trecho não identificado unicamente na página informada")
    if any(n < end or offset <= pos for n, offset in before):
        raise ValueError("outro ato entre o título e o trecho")
    def link(n):
        return VIEW + "?" + urlencode({"jornal": 515, "data": day.strftime("%d/%m/%Y"), "pagina": n})
    identity = "|".join((day.isoformat(), str(edition), normalizar(organ), normalizar(title)))
    return {"id_evidencia": sha256(identity.encode()).hexdigest(), "data_publicacao": day.isoformat(),
            "edicao": edition, "secao": "1 regular", "orgao": organ, "titulo": title,
            "pagina_inicio": start, "pagina_trecho": end, "url_oficial": link(start),
            "url_trecho": link(end), "estado": "ato individual verificado; cobertura parcial"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("evidencia", type=Path, help="JSON de curadoria humana")
    args = parser.parse_args()
    if not 1 <= args.pdf.stat().st_size <= LIMIT or args.evidencia.stat().st_size > 16_384:
        parser.error("entrada excedeu o limite")
    spec = json.loads(args.evidencia.read_text(encoding="utf-8"))
    day = date.fromisoformat(spec.pop("day"))
    text = subprocess.run(["pdftotext", "-raw", str(args.pdf.resolve()), "-"], check=True,
                          capture_output=True, timeout=30).stdout.decode("utf-8")
    print(json.dumps(verify_act(text, day, **spec), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
