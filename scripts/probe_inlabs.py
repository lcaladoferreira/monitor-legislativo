#!/usr/bin/env python3
"""Verifica a via oficial INLabs sem gravar dados, cookies ou credenciais."""
import argparse
from collections import Counter
from datetime import date, datetime, timedelta
from http.cookiejar import CookieJar
from io import BytesIO
import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

HOST = "inlabs.in.gov.br"
BASE = f"https://{HOST}"
SECTIONS = ("DO1", "DO1E")
MAX_ZIP = 64 * 1024 * 1024
MAX_XML = 8 * 1024 * 1024
MAX_XML_TOTAL = 256 * 1024 * 1024
COOKIE = "inlabs_session_cookie"


class ProbeError(Exception):
    pass


def same_origin(url):
    parsed = urlsplit(url)
    return (parsed.scheme == "https" and parsed.netloc == HOST
            and not parsed.username and not parsed.password)


class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not same_origin(newurl):
            raise ProbeError("redirecionamento fora do portal oficial")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(session, stamp, section):
    query = urlencode({"p": stamp.isoformat(), "dl": f"{stamp}-{section}.zip"})
    with session.open(Request(f"{BASE}/index.php?{query}",
                              headers={"origem": "736372697074"}), timeout=30) as response:
        payload = response.read(MAX_ZIP + 1)
    if len(payload) > MAX_ZIP:
        raise ProbeError("arquivo maior que o limite da sonda")
    return payload


def count_xml_articles(payload, stamp, section):
    """Só conta matérias datadas e identificadas da seção solicitada."""
    seen = set()
    grouped = Counter()
    total = 0
    with ZipFile(BytesIO(payload)) as archive:
        for member in archive.infolist():
            if member.is_dir() or not member.filename.lower().endswith(".xml"):
                continue
            total += member.file_size
            if member.file_size > MAX_XML or total > MAX_XML_TOTAL:
                raise ProbeError("limite de leitura dos XMLs excedido")
            with archive.open(member) as f:
                raw = f.read(MAX_XML + 1)
            if len(raw) > MAX_XML or re.search(br"<!\s*(DOCTYPE|ENTITY)\b", raw, re.I):
                raise ProbeError("XML com tamanho ou declaração não suportada")
            root = ElementTree.fromstring(raw)
            for article in root.iter("article"):
                attrs = article.attrib
                ident = attrs.get("idMateria") or attrs.get("id")
                if (not ident or ident in seen
                        or attrs.get("pubDate") != stamp.strftime("%d/%m/%Y")
                        or attrs.get("pubName") != section):
                    continue
                seen.add(ident)
                hierarchy = (attrs.get("artCategory") or "").casefold()
                if "tribunal superior eleitoral" in hierarchy:
                    grouped["tse"] += 1
                if "ministério da ciência, tecnologia e inovação" in hierarchy:
                    grouped["mcti"] += 1
                if hierarchy.startswith(("presidência da república", "atos do poder executivo",
                                         "atos do poder legislativo")):
                    grouped["planalto_e_atos_dos_poderes"] += 1
    return {"materias": len(seen), **grouped}


def probe(stamp, email, password):
    if not email or not password:
        raise ProbeError("configure os dois segredos INLABS_EMAIL e INLABS_PASSWORD")
    jar = CookieJar()
    session = build_opener(OfficialRedirect(), HTTPCookieProcessor(jar))
    form = urlencode({"email": email, "password": password}).encode()
    try:
        with session.open(Request(f"{BASE}/logar.php", data=form,
                                  headers={"Content-Type": "application/x-www-form-urlencoded"}),
                          timeout=20):
            pass
    except (HTTPError, URLError, OSError):
        raise ProbeError("falha ao autenticar no portal oficial") from None
    if not any(c.name == COOKIE and c.value and c.domain.lstrip(".") == HOST for c in jar):
        raise ProbeError("o portal não retornou sessão válida")
    sections = {}
    for section in SECTIONS:
        try:
            payload = download(session, stamp, section)
            counts = count_xml_articles(payload, stamp, section)
            sections[section] = ({"estado": "verificada", **counts} if counts["materias"]
                                 else {"estado": "sem matérias reconhecidas"})
        except HTTPError as exc:
            sections[section] = {"estado": f"HTTP {exc.code}"}
        except (ProbeError, BadZipFile, ElementTree.ParseError, URLError, OSError):
            sections[section] = {"estado": "arquivo indisponível ou inválido"}
    return sections


def main():
    today = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=date.fromisoformat, default=today)
    args = parser.parse_args()
    if not today - timedelta(days=119) <= args.data <= today:
        parser.error("data fora dos últimos 120 dias")
    try:
        sections = probe(args.data, os.environ.get("INLABS_EMAIL"),
                         os.environ.get("INLABS_PASSWORD"))
    except ProbeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps({"data": args.data.isoformat(), "seções": sections}, ensure_ascii=False))
    return 0 if sections["DO1"]["estado"] == "verificada" else 1


if __name__ == "__main__":
    sys.exit(main())
