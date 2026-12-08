#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sources/tse.py — Coletor do TSE (Tribunal Superior Eleitoral).

Fontes oficiais (as duas provadas em execução real na CI):

1. API de conteúdo do próprio portal do TSE (plone.restapi) — a mesma API que o
   site usa para renderizar as páginas. Devolve itens estruturados (`@id` = URL
   oficial, `title`, `description`, `effective`):
     · notícias  — portal_type=Noticia  (18.650 itens no acervo)
     · atos      — path=/legislacao     (21.226 atos, type_title "Ato":
       resoluções, portarias, instruções publicadas pelo Tribunal)

2. Busca oficial do Diário Oficial da União (Imprensa Nacional) — resoluções e
   atos do TSE também são publicados na Seção 1 sob "Poder Judiciário/Tribunal
   Superior Eleitoral"; a hierarquia devolvida pelo próprio DOU é conferida item
   a item antes de entrar no dataset.

Evidência da sonda (CI, 17/09/2026):
  · `++api++/@search` responde 200 JSON com os cabeçalhos do coletor quando é a
    primeira consulta daquele IP no período; depois do uso seguido (as sondas
    fazem ~9 chamadas antes do ensaio) o WAF do portal passa a devolver 403 —
    o coletor registra 403 como falha. O RSS e a compilação publicados pelo
    TSE são canais complementares, sem substituir a cobertura do DOU.
  · a busca do DOU com `s=titulo` devolveu zero para `orgPrin=Poder Judiciário`;
    com `s=todos` + `orgSub=Tribunal Superior Eleitoral` devolve os atos do TSE.

Nada é inventado: canal que não responde entra como falho no painel; item sem
sinal temático claro é descartado e item duvidoso entra marcado como "revisar".
"""
import re
from datetime import timedelta
from urllib.parse import urljoin

from . import tse_dje
from .base import (
    BRT, Canal, Fonte, FonteIndisponivel, TOPICOS_BUSCA, data_iso, datetime, limpar_texto,
    normalizar, registrar,
)

API = "https://www.tse.jus.br/++api++/@search"
BUSCA = "https://www.in.gov.br/consulta/-/buscar/dou"
RSS_OFICIAL = "https://www.tse.jus.br/rss"
COMPILADA = "https://www.tse.jus.br/legislacao/compilada/res/"
_URL_RESOLUCAO = re.compile(
    r"(?:https://www\.tse\.jus\.br)?/legislacao/compilada/res/\d{4}/"
    r"resolucao-[a-z0-9-]+/?", re.I,
)


_MESES = dict(zip(
    "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split(),
    range(1, 13),
))


def parse_resolucoes_compiladas(html):
    """Lê a ementa e a data expressa no título da mesma linha oficial."""
    itens = []
    for linha in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.I | re.S):
        cols = re.findall(r"<td\b[^>]*>(.*?)</td>", linha, re.I | re.S)
        if len(cols) < 2:
            continue
        a = re.search(r'<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>', cols[0], re.I | re.S)
        if not a or not _URL_RESOLUCAO.fullmatch(a[1]):
            continue
        titulo = limpar_texto(a[2], 300)
        if not titulo or not normalizar(titulo).startswith("resolucao"):
            continue
        link = urljoin(COMPILADA, a[1])
        data = re.search(r"de (\d{1,2}) de ([a-z]+) de (\d{4})$", normalizar(titulo))
        mes = _MESES.get(data[2]) if data else None
        data_ato = data_iso(f"{int(data[1]):02d}/{mes:02d}/{data[3]}") if mes else None
        itens.append({"titulo": titulo, "link": link,
                      "descricao": limpar_texto(cols[1], 600), "data": data_ato,
                      "tipo_ato": "Resolução"})
    return itens


ORGAO_JUDICIARIO = "Poder Judiciário"
TSE_CHAVES = ("tribunal superior eleitoral", "justica eleitoral")

# Listagem ordenada por data (mais recentes primeiro), como o coletor da ANPD.
ATOS_NO_PORTAL = {
    "b_size": 50, "sort_on": "effective", "sort_order": "descending",
    "path": "/legislacao",
}
NOTICIAS_NO_PORTAL = {
    "b_size": 50, "sort_on": "effective", "sort_order": "descending",
    "portal_type": "Noticia",
}


def _filtro_tse(item):
    """Mantém apenas atos cuja hierarquia do DOU é do TSE/Justiça Eleitoral."""
    hier = normalizar(item.get("hierarquia") or "")
    return any(c in hier for c in TSE_CHAVES)


def _filtro_resolucao_tse(item):
    """Atos do TSE que são resolução (norma que o monitoramento persegue).

    É `startswith` porque o DOU rotula ora "Resolução", ora "Resolução
    Conjunta"/"Resolução Administrativa" — todos são atos normativos do TSE.
    """
    return _filtro_tse(item) and normalizar(item.get("tipo_ato") or "").startswith(
        normalizar("Resolução"))


@registrar
class TSE(Fonte):
    orgao = "tse"
    nome = "TSE — Tribunal Superior Eleitoral"
    obrigatoria = True
    canais = [
        Canal("atos recentes no Diário da Justiça Eletrônico do TSE",
              tse_dje.INDEX, formato="html", parser="tse_dje", tipo_padrao="ato_normativo",
              obrigatorio=False, opcoes={"coleta_complementar": True}),
        # ------------------------------------------------- API do portal (JSON)
        Canal(
            "atos normativos (portal oficial)", API, formato="json",
            parser="plone_search", tipo_padrao="ato_normativo", obrigatorio=False,
            opcoes={"params": dict(ATOS_NO_PORTAL)},
        ),
        Canal(
            "notícias oficiais (portal oficial)", API, formato="json",
            parser="plone_search", tipo_padrao="noticia", obrigatorio=False,
            opcoes={"params": dict(NOTICIAS_NO_PORTAL)},
        ),
        # Superfícies oficiais complementares. O sucesso delas não substitui
        # consultas que falharam ao acervo, especialmente as do DOU.
        Canal("notícias oficiais (RSS do TSE)", RSS_OFICIAL,
              formato="rss", parser="rss", tipo_padrao="noticia", obrigatorio=False,
              opcoes={"coleta_complementar": True}),
        Canal("resoluções compiladas (portal oficial)", COMPILADA,
              formato="html", parser="tse_compilada", tipo_padrao="resolucao",
              url_template=COMPILADA + "{ano}", obrigatorio=False,
              opcoes={"coleta_complementar": True}),
        # ----------------------------------------------------------- DOU (HTML)
        Canal(
            "resoluções do TSE (DOU, órgão/subórgão)", BUSCA, formato="html",
            parser="dou_embutido", tipo_padrao="resolucao", dias=90,
            filtro_tema=_filtro_resolucao_tse, padrao_href=r"/web/dou/-/",
            url_template=(BUSCA + "?q=RESOLU%C3%87%C3%83O&s=todos"
                                  "&exactDate=personalizado&sortType=0&delta=50"
                                  "&currentPage=1&publishFrom={from}&publishTo={to}"
                                  "&orgPrin=Poder%20Judici%C3%A1rio"
                                  "&orgSub=Tribunal%20Superior%20Eleitoral"),
        ),
        # Consultas em lote por tema ficam por último: cada termo adiciona
        # uma requisição. Assim um tema lento não impede RSS, compilação ou
        # a consulta direta de resoluções no DOU.
        Canal(
            "atos do TSE por tema (DOU)", BUSCA, formato="html", parser="dou_embutido",
            tipo_padrao="ato_normativo", topicos=TOPICOS_BUSCA, dias=90,
            filtro_tema=_filtro_tse, padrao_href=r"/web/dou/-/",
            url_template=(BUSCA + "?q=%22{topico}%22&s=todos&exactDate=personalizado"
                                  "&sortType=0&delta=50&currentPage=1"
                                  "&publishFrom={from}&publishTo={to}&orgPrin="
                                  "Poder%20Judici%C3%A1rio"),
        ),
        Canal(
            "atos e notícias por tema (portal oficial)", API, formato="json",
            parser="plone_search", tipo_padrao="ato_normativo",
            obrigatorio=False, topicos=TOPICOS_BUSCA,
            url_template=(API + "?SearchableText={topico}&b_size=20"
                                "&sort_on=effective&sort_order=descending"),
        ),
    ]

    def id_item(self, item):
        if item.get("id_publicacao"):
            return "tse_dje_" + item["id_publicacao"]
        return super().id_item(item)

    def _coletar_html(self, ctx, canal):
        if canal.parser == "tse_dje":
            ctx.checar(5)
            index = ctx.cliente.get(canal.url, timeout=12)
            hoje = datetime.now(BRT).date().isoformat()
            edicoes = [(url, stamp) for url, stamp in tse_dje.editions(index.texto)
                       if stamp <= hoje] if index.ok else []
            if not edicoes:
                raise FonteIndisponivel(f"índice do DJE indisponível: {index.erro or 'sem edições'}")
            itens = []
            for url, stamp in edicoes:
                ctx.checar(28)
                itens.extend(tse_dje.acts(tse_dje.download(url), url, stamp))
            return self._pos_processar(itens, canal)
        if canal.parser != "tse_compilada":
            return super()._coletar_html(ctx, canal)
        itens = []
        for _, url in canal.urls():
            ctx.checar(5)
            resp = ctx.cliente.get(url)
            if not resp.ok:
                raise FonteIndisponivel(f"compilação indisponível: {url} ({resp.erro or resp.status})")
            extraidos = parse_resolucoes_compiladas(resp.texto)
            if not extraidos:
                raise FonteIndisponivel(f"compilação sem resoluções reconhecíveis: {url}")
            itens.extend(extraidos)
        anterior = (datetime.now(BRT).date() - timedelta(days=90)).isoformat()
        return self._pos_processar(
            [item for item in itens if item["data"] and item["data"] >= anterior], canal,
        )
