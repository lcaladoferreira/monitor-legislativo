import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from dou_pdf_review import review

DAY = date(2026, 12, 17)
PAGE = ("Diário Oficial da União\nISSN 1677-7042\n"
        "Nº 237, quinta-feira, 17 de dezembro de 2026\n"
        "pelo código 05152026121700001\n"
        "Texto com inteligência artificial e biometria.\f")


class PDFReviewTest(unittest.TestCase):
    def test_review_batches_candidates_not_acts(self):
        result = review(PAGE, DAY, 237, 1)
        self.assertEqual(result["paginas_verificadas"], 1)
        self.assertEqual(result["candidatas_a_revisao"][0]["pagina"], 1)
        self.assertEqual(result["candidatas_a_revisao"][0]["termos"],
                         ["inteligência artificial", "biometria"])
        self.assertIn("pagina=1", result["candidatas_a_revisao"][0]["url_oficial"])

    def test_wrong_metadata_fails_closed(self):
        for text, number, pages in [(PAGE, 238, 1), (PAGE, 237, 2),
                                    (PAGE.replace("00001", "00002"), 237, 1),
                                    (PAGE.replace("17 de dezembro", "16 de dezembro"), 237, 1)]:
            with self.subTest(number=number, pages=pages), self.assertRaises(ValueError):
                review(text, DAY, number, pages)

    def test_no_matches_does_not_claim_full_coverage(self):
        result = review(PAGE.replace("inteligência artificial e biometria", "outro assunto"),
                        DAY, 237, 1)
        self.assertEqual(result["candidatas_a_revisao"], [])
        self.assertIn("Somente esta edição", result["cobertura"])


class PDFOfficialIndexTest(unittest.TestCase):
    def setUp(self):
        self.html = """
        <tr><td><a onclick="redirecionaSelect('../jsp/visualiza/index.jsp?jornal=515&amp;pagina=1&amp;data=17/12/2026&amp;totalArquivos=209');">DOU</a></td>
        <td>237</td><td>17/12/2026</td><td>209</td>
        <td><a onclick="redirecionaSelect('https://download.in.gov.br/sgpub/do/secao1/2026/2026_12_17/2026_12_17_ASSINADO_do1.pdf?arg1=temporario');">PDF</a></td></tr>
        """

    def test_exact_official_issue(self):
        from dou_pdf_fetch import issue
        num, pages, link = issue(self.html, DAY)
        self.assertEqual((num, pages), (237, 209))
        self.assertTrue(link.startswith("https://download.in.gov.br/"))

    def test_rejects_wrong_host_and_multiple_issues(self):
        from dou_pdf_fetch import issue
        for html in [self.html.replace("download.in.gov.br", "example.com"),
                     self.html.replace("totalArquivos=209", "totalArquivos=210"),
                     self.html * 2]:
            with self.assertRaises(ValueError):
                issue(html, DAY)
