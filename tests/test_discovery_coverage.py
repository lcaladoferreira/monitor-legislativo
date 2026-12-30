"""Novas fichas consultadas contam na cobertura; pesquisa isolada não conta."""
import unittest
from unittest.mock import patch
from scripts import update_legislation as m

class DiscoveryCoverageTests(unittest.TestCase):
    c = dict(id=1234, siglaTipo="PL", numero=5, ano=2026,
             ementa="Uso de inteligência artificial", dataApresentacao="2026-12-30")
    s = dict(Codigo="1234", Sigla="PL", Numero="5", Ano="2026",
             Ementa="Uso de inteligência artificial")

    def test_camara_detalhada_conta(self):
        col=m.Collector()
        with patch.object(m,"camara_detail",return_value={"id":1234,"ementa":self.c["ementa"]}),patch.object(m,"camara_tramitacoes",return_value=[]),patch.object(m,"camara_autores",return_value=[]):
            rec=col.build_new_camara_record(self.c,"forte","busca")
        self.assertEqual(col.verificadas_ids,{rec["id"]})
        self.assertEqual(col.verified,1)
        self.assertEqual(col.verificadas_casa["camara"],1)
        self.assertEqual(rec["api_camara"]["verificado_em"],col.run_iso)

    def test_camara_so_busca_nao_conta(self):
        col=m.Collector()
        with patch.object(m,"camara_detail",return_value=None),patch.object(m,"camara_tramitacoes",return_value=[]),patch.object(m,"camara_autores",return_value=[]):
            rec=col.build_new_camara_record(self.c,"forte","busca")
        self.assertEqual(col.verificadas_ids,set())
        self.assertIsNone(rec["api_camara"]["verificado_em"])
        self.assertTrue(col.errors[0].startswith("camara_"))

    def test_senado_detalhe_ou_mov_conta(self):
        for detail,mov in [({"IdentificacaoMateria":{"IndicadorTramitando":"Sim"}},None),(None,{"Autuacoes":{"Autuacao":[]}})]:
            col=m.Collector()
            with patch.object(m,"senado_detail",return_value=detail),patch.object(m,"senado_movimentacoes",return_value=mov):
                rec=col.build_new_senado_record(self.s)
            self.assertEqual(col.verificadas_ids,{rec["id"]})
            self.assertEqual(col.verificadas_casa["senado"],1)
            self.assertEqual(rec["api_senado"]["verificado_em"],col.run_iso)

    def test_senado_so_busca_nao_conta(self):
        col=m.Collector()
        with patch.object(m,"senado_detail",return_value=None),patch.object(m,"senado_movimentacoes",return_value=None):
            rec=col.build_new_senado_record(self.s)
        self.assertEqual(col.verificadas_ids,set())
        self.assertIsNone(rec["api_senado"]["verificado_em"])
        self.assertTrue(col.errors[0].startswith("senado_"))

if __name__ == "__main__":
    unittest.main()
