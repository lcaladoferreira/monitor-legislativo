import pathlib
import sys
import unittest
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
