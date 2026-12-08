from datetime import date
from io import BytesIO
import unittest
from zipfile import ZipFile

from scripts import probe_inlabs as probe


class INLabsProbeTests(unittest.TestCase):
    def arquivo(self, *xmls):
        stream = BytesIO()
        with ZipFile(stream, "w") as z:
            for ix, xml in enumerate(xmls):
                z.writestr(f"mat-{ix}.xml", xml)
        return stream.getvalue()

    def test_only_verified_date_section_and_distinct_articles(self):
        expected = ('<xml><article pubDate="08/12/2026" pubName="DO1" idMateria="123" '
                    'artCategory="Poder Judiciário/Tribunal Superior Eleitoral"/></xml>')
        wrong_section = expected.replace('DO1', 'DO3').replace('123', '789')
        wrong_date = expected.replace('08/12/2026', '07/12/2026').replace('123', '900')
        data = self.arquivo(expected, expected, wrong_section, wrong_date)
        self.assertEqual(probe.count_xml_articles(data, date(2026, 12, 8), "DO1"),
                         {"materias": 1, "tse": 1})

    def test_rejects_document_with_entities(self):
        data = self.arquivo('<!DOCTYPE xml [<!ENTITY custom "conteúdo">]><xml>&custom;</xml>')
        with self.assertRaises(probe.ProbeError):
            probe.count_xml_articles(data, date(2026, 12, 8), "DO1")

    def test_credentials_not_echoed_or_sent_without_both_values(self):
        with self.assertRaisesRegex(probe.ProbeError, "configure"):
            probe.probe(date(2026, 12, 8), None, "nao-imprimir")

    def test_only_official_https_origin(self):
        self.assertTrue(probe.same_origin("https://inlabs.in.gov.br/index.php"))
        self.assertFalse(probe.same_origin("http://inlabs.in.gov.br/index.php"))
        self.assertFalse(probe.same_origin("https://inlabs.in.gov.br.example.org/index.php"))
        self.assertFalse(probe.same_origin("https://example.org@inlabs.in.gov.br/index.php"))
