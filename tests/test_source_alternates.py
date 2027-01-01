import pathlib
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
from sources import mcti, planalto, tse_dje

class AlternateSourceTest(unittest.TestCase):
    def test_ementario(self):
        page = """<table summary="Ementario"><tbody><tr>
        <td>06/11/2026, Seção I</td><td><a href="https://sophiaweb.mctic.gov.br/index.php?codigo_sophia=10">Portaria MCTI n. 10</a> - Programa de semicondutores</td>
        </tr><tr><td>06/11/2026</td><td><a href="https://example.com/portaria">Portaria falsa</a></td></tr></tbody></table>"""
        item, = mcti.parse_ementario(page)
        self.assertEqual(item["data"], "2026-11-06")
        self.assertEqual(item["descricao"], "Programa de semicondutores")
        self.assertTrue(item["id_publicacao"])
        with self.assertRaises(mcti.FonteIndisponivel):
            mcti.parse_ementario("<html>Erro</html>")

    def test_diario(self):
        url = "https://dje-rest.tse.jus.br/dje/rest/downloadDiario?tribunal=TSE&numDiario=222&anoDiario=2026"
        row = f'<tr><td>222</td><td>4 de Dezembro de 2026</td><td><a href="{url.replace("&", "&amp;")}">DJE</a></td></tr>'
        link, date = tse_dje.editions(row)[0]
        contents = "DIÁRIO DA JUSTIÇA ELETRÔNICO\fPORTARIA TSE Nº 785 DE 30 DE NOVEMBRO DE 2026.\nInstitui grupo de inteligência artificial."
        item, = tse_dje.acts(contents, link, date)
        self.assertEqual(item["link"], url + "#page=2")
        self.assertEqual(item["data"], "2026-12-04")
        self.assertFalse(tse_dje.editions(row.replace("dje-rest.tse.jus.br", "example.com")))

    def test_indice_dje_tenta_segunda_pagina_oficial_e_exclui_edicao_futura(self):
        base = "https://dje-rest.tse.jus.br/dje/rest/downloadDiario?tribunal=TSE"
        def row(num, day):
            return (f'<tr><td>{num}</td><td>{day} de Dezembro de 2026</td>'
                    f'<td><a href="{base}&amp;numDiario={num}&amp;anoDiario=2026">DJE</a></td></tr>')
        resposta_sem_edicoes = SimpleNamespace(ok=True, texto=row(229, 17))
        resposta_alternativa = SimpleNamespace(ok=True, texto=row(229, 17) + row(228, 16))
        get = Mock(side_effect=[resposta_sem_edicoes, resposta_alternativa])
        ctx = SimpleNamespace(cliente=SimpleNamespace(get=get), checar=Mock())
        self.assertEqual(tse_dje.coletar_indice(ctx, "2026-12-16"),
                         [(f"{base}&numDiario=228&anoDiario=2026", "2026-12-16")])
        self.assertEqual([call.args[0] for call in get.call_args_list],
                         [tse_dje.INDEX_PAGINA, tse_dje.INDEX])

    def test_acervo_senado_ano_sem_documentos(self):
        resposta = SimpleNamespace(ok=True, json=lambda: {
            "ListaDocumento": {
                "Metadados": {"VersaoServico": "3"},
                "documentos": "",
            }
        })
        self.assertEqual(planalto._senado_documentos(resposta, "ListaDocumento"), [])
        for dados, raiz in [
            ({"ListaDocumento": {"documentos": ""}}, "ListaDocumento"),
            ({"ListaDocumento": {"Metadados": {"VersaoServico": "3"}}}, "ListaDocumento"),
            ({"DetalheDocumento": {"Metadados": {"VersaoServico": "3"},
                                   "documentos": ""}}, "DetalheDocumento"),
        ]:
            with self.subTest(dados=dados, raiz=raiz):
                with self.assertRaises(planalto.FonteIndisponivel):
                    planalto._senado_documentos(
                        SimpleNamespace(ok=True, json=lambda: dados), raiz)

    def test_acervo_senado_exige_publicacao_original_no_dou(self):
        registro = {"id": "12", "identificacao": {"tipo": "LEI-n", "normaNome": "Lei de IA"},
                    "publicacoes": {"publicacao": [
                        {"id": "20", "tipo": "PUB", "siglaFonte": "DSF", "data": "07/12/2026"},
                        {"id": "21", "tipo": "PUB", "siglaFonte": "DOU-2026-12-07", "data": "07/12/2026"},
                    ]}}
        item = planalto._norma_publicada(registro, "2026-11-08", "2026-12-08")
        self.assertEqual(item["link"], "https://legis.senado.leg.br/norma/12/publicacao/21")
        self.assertEqual(item["data"], "2026-12-07")
        registro["publicacoes"]["publicacao"].pop()
        self.assertIsNone(planalto._norma_publicada(registro, "2026-11-08", "2026-12-08"))

if __name__ == "__main__":
    unittest.main()
