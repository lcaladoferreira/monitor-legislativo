"""Regressões documentadas pela auditoria QA de setembro de 2026.

Checa existência e rastreabilidade no dataset real, sem copiar estados
legislativos históricos da planilha nem fingir que links provam SLA.
"""
import json
import unittest
import sys
from unittest.mock import patch
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1] / "data" / "legislation"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import update_legislation as ul


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


class AuditWatchlistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.props = read("propositions.json")["proposicoes"]
        cls.laws = read("laws.json")["normas"]

    def test_pl_5691_preservado_com_fonte_primaria(self):
        items = [p for p in self.props if p.get("numero") == 5691 and p.get("ano") == 2019]
        self.assertEqual(len(items), 1)
        self.assertEqual(urlparse(items[0]["url_oficial"]).hostname, "www25.senado.leg.br")

    def test_pl_5691_ligado_ao_marco_como_historico(self):
        p = next(p for p in self.props if p.get("numero") == 5691 and p.get("ano") == 2019)
        self.assertIn("camara_pl_2338_2023", p.get("relacionamentos", []))

    def test_cnj_615_preservada_e_documentada(self):
        x = [n for n in self.laws if n.get("id") == "resolucao_cnj_615_2025"]
        self.assertEqual(len(x), 1)
        self.assertEqual(urlparse(x[0]["url"]).hostname, "atos.cnj.jus.br")

    def test_lei_15123_fonte_primaria(self):
        x = [n for n in self.laws if n.get("id") == "lei_15123_2025"]
        self.assertEqual(len(x), 1)
        self.assertEqual(urlparse(x[0]["url"]).hostname, "www.planalto.gov.br")

    def test_tse_23755_sem_confundir_com_23748(self):
        x = [n for n in self.laws if n.get("id") == "resolucao_tse_23755_2026"]
        self.assertEqual(len(x), 1)
        self.assertEqual(urlparse(x[0]["url"]).hostname, "www.tse.jus.br")
        self.assertFalse(any(n.get("id") == "resolucao_tse_23748_2026" for n in self.laws))

class SenadoDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.known = {("senado", "PL", 3592, 2023), ("senado", "PL", 3, 2026)}
        self.collector = ul.Collector()
        self.collector.today = "2026-12-28"

    def test_listagem_anual_filtro_local_e_dedupe(self):
        def item(code, ident, ementa):
            return {"codigoMateria": code, "identificacao": ident,
                    "ementa": ementa, "autoria": "Senador Teste"}
        data = [
            item(1, "REQ 7/2026 - CCT", "Audiência sobre inteligência artificial"),
            item(2, "PL 3/2026", "Regula inteligência artificial"),
            item(3, "PL 8/2026", "Dispõe sobre dia nacional do café"),
        ]
        with patch.object(ul, "http_get_json", return_value=data) as get, patch.object(ul, "polite_pause"):
            found = self.collector.discover_senado(self.known)
        self.assertEqual([x["Codigo"] for x in found], ["1"])
        self.assertEqual(found[0]["Numero"], "7")
        self.assertEqual(found[0]["_fonte_descoberta"], ul.SENADO + "/processo?ano=2026")
        get.assert_called_once_with(ul.SENADO + "/processo?ano=2026", timeout=25, retries=2)

    def test_falha_nao_parece_lista_sem_novidades(self):
        for response in (None, {}, [], [{"identificacao": "PL 9/2026"}]):
            with self.subTest(response=response):
                self.collector.errors.clear()
                with patch.object(ul, "http_get_json", return_value=response), patch.object(ul, "polite_pause"):
                    self.assertEqual(self.collector.discover_senado(self.known), [])
                self.assertTrue(any(x.startswith("senado_descoberta:") for x in self.collector.errors))


if __name__ == "__main__":
    unittest.main()
