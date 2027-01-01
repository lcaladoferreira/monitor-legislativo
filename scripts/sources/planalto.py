#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sources/planalto.py — Coletor da Presidência da República (Planalto).

Atos presidenciais (leis sancionadas, decretos, medidas provisórias, vetos,
decreto legislativo) são publicados oficialmente no Diário Oficial da União.
Este coletor usa a **busca oficial do DOU** e restringe, item a item, aos atos
de competência presidencial:

  · "Atos do Poder Legislativo" (leis sancionadas, decretos legislativos, vetos)
  · "Presidência da República"  (decretos, medidas provisórias, mensagens)

A janela de busca é de 90 dias (atos presidenciais sobre os temas monitorados são
raros: em 30 dias a consulta "Presidência da República" volta vazia com
frequência; com 90 dias o mesmo canal encontra os atos do trimestre).

A coluna `hierarchyStr` devolvida pela própria Imprensa Nacional é usada como
filtro — não há heurística sobre texto livre nem criação de ato sem URL
oficial. Também é consultado o portal do Planalto (gov.br/planalto) quando
acessível; se o portal estiver indisponível para o robô, o canal é registrado
como falho e o painel mostra exatamente isso (nada é preenchido no lugar).

Canais:
  · atos do Poder Legislativo por tema (leis, decretos legislativos, vetos)
  · atos da Presidência por tema       (decretos, medidas provisórias)
"""
import re
import urllib.parse
from datetime import timedelta

from .base import (BRT, Canal, Fonte, FonteIndisponivel, TOPICOS_BUSCA,
                   classificar_relevancia, data_iso, datetime, normalizar, registrar)

BUSCA = "https://www.in.gov.br/consulta/-/buscar/dou"

# Órgãos principais do DOU que publicam atos da Presidência/Planalto.
ORGAO_LEGISLATIVO = "Atos do Poder Legislativo"
ORGAO_PRESIDENCIA = "Presidência da República"

# Tipos de ato presidencial monitorados (rótulos exatos do DOU).
TIPOS_ATO = ("Lei", "Lei Complementar", "Decreto", "Decreto-Lei",
             "Decreto Legislativo", "Medida Provisória", "Mensagem")

TIPOS_NORMALIZADOS = {normalizar(t) for t in TIPOS_ATO}


def _hierarquia_ok(item, prefixos):
    hier = normalizar(item.get("hierarquia") or "")
    return any(hier.startswith(normalizar(p)) for p in prefixos)


def _tipo_ok(item):
    tipo = normalizar(item.get("tipo_ato") or "")
    return any(tipo.startswith(t) for t in TIPOS_NORMALIZADOS)


def _filtro_presidencia_legislativo(item):
    """Atos do Poder Legislativo (sanção/veto de lei)."""
    return _hierarquia_ok(item, [ORGAO_LEGISLATIVO]) and _tipo_ok(item)


def _filtro_presidencia_direta(item):
    """Atos da Presidência da República (decreto, medida provisória, mensagem)."""
    return _hierarquia_ok(item, [ORGAO_PRESIDENCIA]) and _tipo_ok(item)


NOTICIAS = "https://www.gov.br/planalto/pt-br/acompanhe-o-planalto/noticias"


def _canal(rotulo, org_prin, filtro, topicos, tipo_padrao):
    # Os rótulos do DOU têm acento e espaço: vão percent-encoded (a URL precisa
    # ser ASCII — sem isso o cliente HTTP recusa a requisição).
    org = urllib.parse.quote(org_prin, safe="")
    return Canal(
        rotulo, BUSCA, formato="html", parser="dou_embutido", tipo_padrao=tipo_padrao,
        topicos=topicos, dias=90, filtro_tema=filtro, padrao_href=r"/web/dou/-/",
        url_template=(BUSCA + "?q=%22{topico}%22&s=todos&exactDate=personalizado"
                              "&sortType=0&delta=50&currentPage=1"
                              "&publishFrom={from}&publishTo={to}&orgPrin=" + org),
    )


_SENADO = "https://legis.senado.leg.br/dadosabertos/legislacao"
_TIPOS_SENADO = {"DEC-n": "Decreto", "LEI-n": "Lei", "LCP": "Lei Complementar",
                 "MPV-ss": "Medida Provisória", "DLG": "Decreto Legislativo",
                 "MSVP": "Mensagem", "MSVT": "Mensagem"}


def _senado_documentos(resp, raiz):
    if not resp.ok:
        raise FonteIndisponivel(f"Legislação Federal do Senado: {resp.erro or resp.status}")
    dados = resp.json()
    try:
        envelope = dados[raiz]
        bloco = envelope["documentos"]
        # A API oficial retorna documentos="" para a listagem de um ano
        # ainda sem normas (observado em 01/01/2027, HTTP 200, versão 3).
        # Não confundir com detalhe ausente nem com envelope inválido.
        if (raiz == "ListaDocumento" and bloco == ""
                and envelope.get("Metadados", {}).get("VersaoServico") == "3"):
            return []
        documentos = bloco["documento"]
    except (KeyError, TypeError, AttributeError) as exc:
        raise FonteIndisponivel("formato inesperado da Legislação Federal") from exc
    if not isinstance(documentos, list):
        raise FonteIndisponivel("lista de atos não reconhecida")
    return documentos


def _candidato_norma(doc, desde):
    return (doc.get("tipo") in _TIPOS_SENADO
            and isinstance(doc.get("id"), str) and re.fullmatch(r"\d+", doc["id"])
            and (data_iso(doc.get("dataassinatura")) or "") >= desde
            and classificar_relevancia(doc.get("normaNome"), doc.get("ementa")))


def _norma_publicada(doc, desde, ate):
    identificacao = doc.get("identificacao") or {}
    tipo = _TIPOS_SENADO.get(identificacao.get("tipo"))
    codigo = doc.get("id") or ""
    if not tipo or not re.fullmatch(r"\d+", codigo):
        return None
    for pub in (doc.get("publicacoes") or {}).get("publicacao", []):
        data = data_iso(pub.get("data")) or ""
        pub_id = pub.get("id") or ""
        if (pub.get("tipo") == "PUB" and (pub.get("siglaFonte") or "").startswith("DOU-")
                and desde <= data <= ate and re.fullmatch(r"\d+", pub_id)):
            return {"titulo": identificacao.get("normaNome"),
                    "descricao": doc.get("ementa") or "", "data": data,
                    "tipo": normalizar(tipo).replace(" ", "_"), "tipo_ato": tipo,
                    "link": f"https://legis.senado.leg.br/norma/{codigo}/publicacao/{pub_id}"}
    return None


@registrar
class Planalto(Fonte):
    orgao = "planalto"
    nome = "Planalto — Presidência da República"
    obrigatoria = True
    canais = [
        Canal("atos publicados no DOU (acervo oficial do Senado)",
              _SENADO + "/lista.json", formato="json",
              parser="senado_legislacao_publicada", tipo_padrao="ato_normativo",
              obrigatorio=False, opcoes={"coleta_complementar": True}),
        _canal("atos do Poder Legislativo (leis, vetos)", ORGAO_LEGISLATIVO,
               _filtro_presidencia_legislativo, TOPICOS_BUSCA, "lei"),
        _canal("atos da Presidência (decretos, MPs)", ORGAO_PRESIDENCIA,
               _filtro_presidencia_direta, TOPICOS_BUSCA, "decreto"),
        # Portal do Planalto: pode estar protegido por WAF para robôs; se estiver,
        # o canal entra como falho (transparência), sem substituir a fonte oficial.
        # O feed RSS oficial dá o mesmo conteúdo em formato estruturado.
        Canal(
            "notícias do Planalto (RSS oficial)", NOTICIAS + "/RSS",
            formato="rss", parser="rss", obrigatorio=False, tipo_padrao="noticia",
        ),
        Canal(
            "notícias do Planalto (página oficial)", NOTICIAS,
            formato="html", parser="plone_html", obrigatorio=False,
            tipo_padrao="noticia",
            padrao_href=(r"^(?:https://www\.gov\.br)?/planalto/pt-br/acompanhe-o-planalto/noticias/"
                         r"(?:\d{4}/(?:0[1-9]|1[0-2])/)?[a-z0-9-]{8,}/?$"),
        ),
    ]

    def _coletar_json(self, ctx, canal):
        if canal.parser != "senado_legislacao_publicada":
            return super()._coletar_json(ctx, canal)
        hoje = datetime.now(BRT).date()
        desde = (hoje - timedelta(days=30)).isoformat()
        achados = []
        for ano in sorted({hoje.year, int(desde[:4])}, reverse=True):
            ctx.checar(5)
            url = canal.url + "?" + urllib.parse.urlencode({"ano": ano, "v": 3})
            lista = _senado_documentos(ctx.cliente.get(url, accept="application/json"),
                                       "ListaDocumento")
            achados.extend(x for x in lista if _candidato_norma(x, desde))
        itens = []
        for norma in achados:
            ctx.checar(5)
            codigo = norma["id"]
            detalhe = _senado_documentos(ctx.cliente.get(
                f"{_SENADO}/{codigo}.json?v=3", accept="application/json"), "DetalheDocumento")
            for doc in detalhe:
                if doc.get("id") == codigo:
                    item = _norma_publicada(doc, desde, hoje.isoformat())
                    if item:
                        itens.append(item)
        return self._pos_processar(itens, canal)
