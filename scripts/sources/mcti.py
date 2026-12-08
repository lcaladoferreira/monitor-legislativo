#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sources/mcti.py — Coletor do MCTI (Ministério da Ciência, Tecnologia e Inovação).

Fontes oficiais:
  · Publicação oficial dos atos do MCTI: Diário Oficial da União (Imprensa
    Nacional) — portarias, resoluções, instruções normativas e atos do
    Ministério aparecem na Seção 1/2 sob "Ministério da Ciência, Tecnologia e
    Inovação". A busca oficial do DOU é usada com filtro de órgão e conferência
    da hierarquia item a item (é a via que funciona de forma estável para
    robôs, sem desafio anti-bot).
  · Portal do MCTI (https://www.gov.br/mcti) — notícias institucionais,
    portarias publicadas e os programas/planos (página "Assuntos", que reúne o
    PBIA — Plano Brasileiro de Inteligência Artificial —, Semicondutores,
    Tecnologias Habilitadoras, Lei de TICs e demais políticas). O portal do
    gov.br aplica desafio anti-bot (F5) para clientes que não executam
    JavaScript; quando isso ocorre o canal entra como falho no painel, sem
    inventar conteúdo.

Canais:
  · atos do MCTI por tema (DOU)          · notícias institucionais (portal)
  · portarias publicadas (portal)        · planos, programas e políticas

Evidência das sondas (CI, 17/09/2026): o RSS do portal do MCTI não existe
(`/noticias/RSS` e `/noticias/rss.xml` respondem 404) e a API `++api++` do
gov.br responde 404 neste portal — por isso o MCTI não tem canal RSS e usa o
DOU (fonte primária dos atos) + as páginas oficiais do portal.
"""
import re
from hashlib import sha256
from datetime import timedelta
from urllib.parse import urlsplit

from .base import (BRT, Canal, Fonte, FonteIndisponivel, TOPICOS_BUSCA, data_iso,
                   datetime, limpar_texto, normalizar, registrar)

BUSCA = "https://www.in.gov.br/consulta/-/buscar/dou"
ORGAO_MCTI = "Ministério da Ciência, Tecnologia e Inovação"
PORTAL = "https://www.gov.br/mcti/pt-br"
EMENTARIO = PORTAL + "/acesso-a-informacao/legislacao/Ementario/"
_MESES = "Jan Fev Mar Abr Maio Jun Jul Ago Set Out Nov Dez".split()
_EMENTARIO_HOSTS = {"sophiaweb.mctic.gov.br", "sophiaweb.mcti.gov.br",
                   "pesquisa.in.gov.br", "www.in.gov.br", "www.gov.br"}


def parse_ementario(html):
    """Lê a data de publicação e a ementa da tabela oficial de atos."""
    tabelas = re.findall(r'<table\b[^>]*summary="Ementario"[^>]*>(.*?)</table>',
                         html, re.I | re.S)
    if not tabelas:
        raise FonteIndisponivel("ementário sem tabela oficial de atos")
    itens = []
    for tabela in tabelas:
        for linha in re.findall(r"<tr\b[^>]*>(.*?)</tr>", tabela, re.I | re.S):
            cols = re.findall(r"<td\b[^>]*>(.*?)</td>", linha, re.I | re.S)
            if len(cols) != 2:
                continue
            data = data_iso(limpar_texto(cols[0], 150))
            a = re.search(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', cols[1], re.I | re.S)
            if not a or not data:
                continue
            url = limpar_texto(a[1], 1000)
            destino = urlsplit(url)
            if destino.scheme != "https" or destino.hostname not in _EMENTARIO_HOSTS:
                continue
            titulo = limpar_texto(a[2], 300)
            if not titulo:
                continue
            tipo = titulo.split()[0]
            descricao = limpar_texto(cols[1][a.end():], 1000).lstrip("-–— ")
            # Certos destinos são identificados pela query (Sophia, edição/página do DOU).
            chave = sha256((url + "|" + normalizar(titulo)).encode()).hexdigest()[:24]
            itens.append({"titulo": titulo, "descricao": descricao, "data": data,
                          "link": url, "tipo": normalizar(tipo), "tipo_ato": tipo, "id_publicacao": chave})
    return itens


def _filtro_mcti(item):
    """Mantém apenas atos cuja hierarquia do DOU é do MCTI (ou de suas unidades)."""
    hier = normalizar(item.get("hierarquia") or "")
    return hier.startswith(normalizar(ORGAO_MCTI))


@registrar
class MCTI(Fonte):
    orgao = "mcti"
    nome = "MCTI — Ministério da Ciência, Tecnologia e Inovação"
    obrigatoria = True
    canais = [
        Canal(
            "atos do MCTI por tema (DOU)", BUSCA, formato="html", parser="dou_embutido",
            tipo_padrao="portaria", topicos=TOPICOS_BUSCA, dias=30,
            filtro_tema=_filtro_mcti, padrao_href=r"/web/dou/-/",
            url_template=(BUSCA + "?q=%22{topico}%22&s=todos&exactDate=personalizado"
                                  "&sortType=0&delta=50&currentPage=1"
                                  "&publishFrom={from}&publishTo={to}&orgPrin="
                                  "Minist%C3%A9rio%20da%20Ci%C3%AAncia%2C%20Tecnologia"
                                  "%20e%20Inova%C3%A7%C3%A3o"),
        ),
        Canal(
            "notícias institucionais", PORTAL + "/acompanhe-o-mcti/noticias",
            formato="html", parser="plone_html", obrigatorio=False,
            tipo_padrao="noticia", paginas=2, passo=20,
            padrao_href=(r"^(?:https://www\.gov\.br)?/mcti/pt-br/acompanhe-o-mcti/noticias/"
                         r"(?:\d{4}/(?:0[1-9]|1[0-2])/)?[a-z0-9-]{8,}/?$"),
        ),
        Canal(
            "portarias e atos publicados (Ementário oficial)", EMENTARIO,
            formato="html", parser="mcti_ementario", obrigatorio=False,
            tipo_padrao="portaria", opcoes={"coleta_complementar": True},
        ),
        Canal(
            # Página "Assuntos" do MCTI: PBIA (Plano Brasileiro de IA),
            # Semicondutores, Tecnologias Habilitadoras, Lei de TICs etc.
            "planos, programas e políticas",
            PORTAL + "/acompanhe-o-mcti",
            formato="html", parser="plone_html", obrigatorio=False,
            tipo_padrao="programa",
            padrao_href=(r"gov\.br/mcti/pt-br/acompanhe-o-mcti/"
                         r"(transformacaodigital|semicondutores|tecnologias-convergentes"
                         r"|grandes-programas|lei-de-tics|lei-do-bem|padis|indicadores)"),
        ),
    ]


    def _coletar_html(self, ctx, canal):
        if canal.parser != "mcti_ementario":
            return super()._coletar_html(ctx, canal)
        hoje = datetime.now(BRT).date()
        anterior = (hoje.replace(day=1) - timedelta(days=1))
        paginas = {}
        itens = []
        for data in (hoje, anterior):
            ano = EMENTARIO + str(data.year)
            if ano not in paginas:
                ctx.checar(5)
                resp = ctx.cliente.get(ano)
                if not resp.ok:
                    raise FonteIndisponivel(f"índice do Ementário indisponível: {resp.erro}")
                paginas[ano] = dict(re.findall(
                    r'data-id="([^"]+)"\s+data-url="([^"]+)"', resp.texto))
            url = paginas[ano].get(_MESES[data.month - 1], "")
            if not re.fullmatch(re.escape(ano) + r"/[a-z_0-9-]+/?", url):
                raise FonteIndisponivel(f"aba mensal oficial ausente no Ementário: {data:%Y-%m}")
            ctx.checar(5)
            resp = ctx.cliente.get(url)
            if not resp.ok:
                raise FonteIndisponivel(f"aba mensal indisponível: {resp.erro}")
            itens.extend(parse_ementario(resp.texto))
        return self._pos_processar(itens, canal)

    def id_item(self, item):
        if item.get("id_publicacao"):
            return "mcti_ementario_" + item["id_publicacao"]
        return super().id_item(item)
