import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from dou_pdf_evidence import verify_act

DAY = date(2026, 12, 17)
ORGAN = "Conselho Federal de Teste"
TITLE = "RESOLUÇÃO Nº 555, DE 17 DE DEZEMBRO DE 2026"
EXCERPT = "Esta frase serve unicamente para provar a associação do conteúdo com a publicação."
HEADER = "ISSN 1677-7042\nNº 237, quinta-feira, 17 de dezembro de 2026\n"
PAGE1 = HEADER + "05152026121700001\n" + ORGAN + "\n" + TITLE + "\nTexto.\f"
PAGE2 = HEADER + "05152026121700002\n" + EXCERPT + "\f"


class EvidenceTest(unittest.TestCase):
    def check(self, contents, organ=ORGAN):
        return verify_act(contents, DAY, 237, 2, start=1, end=2, organ=organ,
                          title=TITLE, excerpt=EXCERPT)

    def test_never_reports_full_coverage(self):
        evidence = self.check(PAGE1 + PAGE2)
        self.assertEqual(evidence["pagina_trecho"], 2)
        self.assertIn("parcial", evidence["estado"])
        self.assertEqual(evidence["id_evidencia"], self.check(PAGE1 + PAGE2)["id_evidencia"])

    def test_rejects_mismatch_and_other_act(self):
        for contents, organ in [(PAGE1 + PAGE2, "Órgão diferente em outra página"),
                                (PAGE1 + PAGE2.replace(EXCERPT, "Outro conteúdo"), ORGAN),
                                (PAGE1 + PAGE2.replace(EXCERPT, "PORTARIA Nº 123, DE 16 DE DEZEMBRO DE 2026\n" + EXCERPT), ORGAN),
                                (PAGE1 + PAGE2.replace(EXCERPT, "APÊNDICE\nRETIFICAÇÃO\n" + EXCERPT), ORGAN)]:
            with self.assertRaises(ValueError):
                self.check(contents, organ)
