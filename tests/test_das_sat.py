"""DAS conference cross-check with SAT-SC cache. Synthetic data only."""
from decimal import Decimal
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

from das_sat import INCOMPLETE, MISSING, ORIGIN, cross_check
from das_tax import calculate_commerce
from sat import period_ready_at
from sat_storage import sat_database

CNPJ = '12345678000195'
OTHER = '00000000001082'
DEST = '00000000001163'
PERIOD = '2026-11'
DATA = dict(cnpj=CNPJ, year=2026, month=11, revenue=Decimal('90.00'),
            rbt12=Decimal('100000.00'), due=Decimal('3.60'))


def nfe_xml(key, cnpj, *, cfop='5102', vprod='100.00', vdesc='10.00', fin='1', tp='1', prot='100', period=PERIOD):
    return f'''<nfeProc><NFe><infNFe Id="NFe{key}">
      <ide><finNFe>{fin}</finNFe><tpNF>{tp}</tpNF><nNF>1</nNF><dhEmi>{period}-10T10:00:00-03:00</dhEmi></ide>
      <emit><CNPJ>{cnpj}</CNPJ><xNome>Emitente ficticio</xNome></emit>
      <dest><CNPJ>{DEST}</CNPJ><xNome>Destino ficticio</xNome></dest>
      <det><prod><CFOP>{cfop}</CFOP><vProd>{vprod}</vProd><vDesc>{vdesc}</vDesc><indTot>1</indTot></prod></det>
      <total><ICMSTot><vNF>{vprod}</vNF></ICMSTot></total>
    </infNFe></NFe>
    <protNFe><infProt><cStat>{prot}</cStat><chNFe>{key}</chNFe></infProt></protNFe></nfeProc>'''.encode()


def event_xml(key):
    return f'''<procEventoNFe><retEvento><infEvento>
      <tpEvento>110111</tpEvento><cStat>135</cStat><chNFe>{key}</chNFe>
    </infEvento></retEvento></procEventoNFe>'''.encode()


def seed(base, cnpj, docs, status='118 — DF-e localizados', synced_at=None):
    Path(base).mkdir(parents=True, exist_ok=True)
    if synced_at is None:
        synced_at = period_ready_at(PERIOD) + 3600
    with sat_database(base) as db:
        db.execute('INSERT OR REPLACE INTO state (cnpj, nsu, until, status, synced_at) VALUES (?,?,?,?,?)',
                   (cnpj, len(docs), 0, status, synced_at))
        for nsu, xml in enumerate(docs, 1):
            db.execute('INSERT OR REPLACE INTO docs VALUES (?,?,?)', (cnpj, nsu, xml))
        db.commit()
CALC = dict(annex='I', band=1, effective=Decimal('0.04'), total=Decimal('3.60'),
            amounts={}, reported={}, differences={}, retained_revenue=Decimal('0.00'))
LINES = ['CNPJ: ' + CNPJ, 'Competência: 11/2026', 'Receita Domínio: 90.00',
         'RBT12: 100000.00', 'DAS Domínio: 3.60', 'DAS calculado: 3.60',
         'Diferença DAS: 0.00', 'Anexo: I']


class DasSatTests(unittest.TestCase):
    def test_missing_cache_is_not_exact_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = '\n'.join(cross_check(tmp, DATA, CALC, LINES))
            self.assertIn(ORIGIN, report)
            self.assertIn(MISSING, report)
            self.assertNotIn('Receita SAT-SC: 0', report)
            self.assertNotIn('Diferença receita: 0', report)
            self.assertIn('REVISÃO MANUAL OBRIGATÓRIA', report)

    def test_exact_match_uses_sat_sales_after_discount(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, CNPJ, [nfe_xml('1' * 44, CNPJ, vprod='100.00', vdesc='10.00')])
            report = '\n'.join(cross_check(tmp, DATA, CALC, LINES))
            self.assertIn('Receita SAT-SC: 90.00', report)
            self.assertIn('Diferença receita: 0.00', report)
            expected = calculate_commerce(Decimal('90.00'), DATA['rbt12'], 2026)
            self.assertIn('DAS calculado: ' + str(expected['total']), report)
            self.assertIn('Base do DAS Proposto: receita SAT-SC', report)
            self.assertNotIn(MISSING, report)

    def test_divergence_against_receita_sn(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, CNPJ, [nfe_xml('1' * 44, CNPJ, vprod='100.00', vdesc='10.00')])
            data = dict(DATA, revenue=Decimal('80.00'))
            report = '\n'.join(cross_check(tmp, data, CALC, LINES))
            self.assertIn('Receita SAT-SC: 90.00', report)
            self.assertIn('Diferença receita: 10.00', report)

    def test_cancelled_non_taxable_return_and_denied(self):
        with tempfile.TemporaryDirectory() as tmp:
            docs = [
                nfe_xml('1' * 44, CNPJ, vprod='100.00', vdesc='10.00'),
                nfe_xml('2' * 44, CNPJ, vprod='40.00', vdesc='0.00'),
                nfe_xml('3' * 44, CNPJ, cfop='5915', vprod='70.00', vdesc='0.00'),
                nfe_xml('4' * 44, CNPJ, fin='4', vprod='15.00', vdesc='0.00'),
            ]
            seed(tmp, CNPJ, docs)
            seed(tmp, CNPJ, docs + [event_xml('2' * 44)])
            report = '\n'.join(cross_check(tmp, DATA, CALC, LINES))
            self.assertIn('Receita SAT-SC: 90.00', report)
            self.assertIn('Notas canceladas SAT-SC: 1', report)
            self.assertIn('Diferença receita: 0.00', report)
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, CNPJ, [nfe_xml('5' * 44, CNPJ, prot='110')])
            report = '\n'.join(cross_check(tmp, DATA, CALC, LINES))
            self.assertIn(INCOMPLETE, report)
            self.assertNotIn('Receita SAT-SC: 0.00', report)
            self.assertNotIn('Diferença receita:', report)

    def test_incomplete_sync_is_not_confirmed(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, CNPJ, [nfe_xml('1' * 44, CNPJ)], status='9999 — Falha SEF/SC; cache possivelmente incompleto')
            report = '\n'.join(cross_check(tmp, DATA, CALC, LINES))
            self.assertIn(INCOMPLETE, report)
            self.assertIn('Receita SAT-SC parcial: 90.00', report)
            self.assertNotIn('Diferença receita: 0.00', report)

    def test_other_company_cache_does_not_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, OTHER, [nfe_xml('1' * 44, OTHER)])
            report = '\n'.join(cross_check(tmp, DATA, CALC, LINES))
            self.assertIn(MISSING, report)

    def test_service_conference_path_is_unchanged(self):
        from app import Window
        from PySide6.QtWidgets import QApplication
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp, QT_QPA_PLATFORM='offscreen'), patch.object(Window, 'check_updates'):
            qt = QApplication.instance() or QApplication([])
            window = Window()
            try:
                result = dict(env='Produção', complete=True, cnpj=CNPJ, month=11, year=2026,
                              counts={'A CONFERIR': 0, 'NORMAL': 1},
                              rows=[dict(classification='NORMAL', amount=Decimal('100.00'),
                                         iss_retention='NAO', competence='2026-11')],
                              totals={'NORMAL': Decimal('100.00')})
                parsed = dict(cnpj=CNPJ, month=11, year=2026, revenue=Decimal('100.00'),
                              rbt12=Decimal('100000.00'), due=Decimal('6.00'),
                              calculation=dict(annex='III', band=1, effective=Decimal('0.06'),
                                               total=Decimal('6.00'), amounts={'IRPJ': Decimal('1'), 'CSLL': Decimal('1'),
                                               'COFINS': Decimal('1'), 'PIS': Decimal('1'), 'CPP': Decimal('1'), 'ISS': Decimal('1')},
                                               reported={'IRPJ': Decimal('1'), 'CSLL': Decimal('1'), 'COFINS': Decimal('1'),
                                                         'PIS': Decimal('1'), 'CPP': Decimal('1'), 'ISS': Decimal('1')},
                                               differences={'IRPJ': Decimal('0'), 'CSLL': Decimal('0'), 'COFINS': Decimal('0'),
                                                            'PIS': Decimal('0'), 'CPP': Decimal('0'), 'ISS': Decimal('0')},
                                               retained_revenue=Decimal('0.00'), mixed=False, factor_r=False))
                with patch('das_report.read_pdf', return_value=parsed):
                    report = window.audit_das_file('servico.pdf', None, [result], set(), (2026, 11), None)
                self.assertIn('Receita NFS-e: 100.00', report)
                self.assertIn('Diferença receita: 0.00', report)
                self.assertNotIn('Receita SAT-SC:', report)
                self.assertNotIn(ORIGIN, report)
            finally:
                window.close()
                window.deleteLater()
                from PySide6.QtCore import QEvent
                qt.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                qt.processEvents()

    def test_commerce_audit_reads_local_cache(self):
        from app import Window
        from PySide6.QtWidgets import QApplication
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp, QT_QPA_PLATFORM='offscreen'), patch.object(Window, 'check_updates'):
            qt = QApplication.instance() or QApplication([])
            base = Path(tmp) / 'CCP-NFSe'
            base.mkdir()
            seed(base, CNPJ, [nfe_xml('1' * 44, CNPJ)])
            window = Window()
            try:
                parsed = dict(DATA, calculation=dict(CALC, amounts={k: Decimal('0.60') for k in ('IRPJ', 'CSLL', 'COFINS', 'PIS', 'CPP', 'ICMS')},
                                                     reported={k: Decimal('0.60') for k in ('IRPJ', 'CSLL', 'COFINS', 'PIS', 'CPP', 'ICMS')},
                                                     differences={k: Decimal('0.00') for k in ('IRPJ', 'CSLL', 'COFINS', 'PIS', 'CPP', 'ICMS')}))
                with patch('das_report.read_pdf', return_value=parsed):
                    report = window.audit_das_file('comercio.pdf', None, [], set(), (2026, 11), None)
                self.assertIn('Receita SAT-SC: 90.00', report)
                self.assertIn(ORIGIN, report)
                window.add_das_row(report, 'Comercio ficticio')
                self.assertEqual(window.das_table.item(0, 2).text(), '90,00')
                self.assertEqual(window.das_rows[0][1], 'Pendente')
            finally:
                window.close()
                window.deleteLater()
                from PySide6.QtCore import QEvent
                qt.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                qt.processEvents()

    def test_mixed_annex_stays_out_of_scope(self):
        from das_report import parse
        text = '''Período: 11/2026
CNPJ: 12.345.678/0001-95
Início das atividades: 01/01/2020
Regime de Competência 100,00 0,00 100,00
ao período de apuração (RBT12) 100.000,00 0,00 100.000,00
Outros Acréscimos: 0,00
Outras Deduções: 0,00
Valor Diferido: 0,00
Valor Fixo ICMS: 0,00
Valor Fixo ISS: 0,00
Simples Nacional a recolher: 6,00
Anexo: Anexo I - Comércio
Anexo: Anexo III - Serviços'''
        with self.assertRaises(ValueError):
            parse(text)

    def test_sat_default_competence_is_previous_month(self):
        from app import Window
        from PySide6.QtWidgets import QApplication
        from sat_batch import previous_competence
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp, QT_QPA_PLATFORM='offscreen'), patch.object(Window, 'check_updates'):
            qt = QApplication.instance() or QApplication([])
            window = Window()
            try:
                year, month = previous_competence()
                self.assertEqual(window.sat_month.value(), month)
                self.assertEqual(window.sat_year.value(), year)
            finally:
                window.close()
                window.deleteLater()
                from PySide6.QtCore import QEvent
                qt.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                qt.processEvents()
