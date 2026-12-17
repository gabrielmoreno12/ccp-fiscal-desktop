import unittest
from das_report import main_report_pages

class ReportPages(unittest.TestCase):
    def test_supplementary_pages(self):
        main="SIMPLES NACIONAL\nAnexo: Anexo III\nTabela: Tabela 2"
        continuation="Valor: 1,00"
        pages=[main,"MEMÓRIA DE CÁLCULO SIMPLES NACIONAL\nAnexo: Anexo III",continuation,"SIMPLES NACIONAL - ANEXO\nHistórico","SIMPLES NACIONAL - ALÍQUOTA EFETIVA DO PERÍODO SEGUINTE\nAnexo: Anexo III"]
        self.assertEqual(main_report_pages(pages),main+"\n"+continuation)
    def test_real_multiple_sections_preserved(self):
        pages=["SIMPLES NACIONAL\nAnexo: III","Anexo: V"]
        self.assertEqual(main_report_pages(pages),"\n".join(pages))
