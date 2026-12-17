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
