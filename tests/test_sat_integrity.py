"""SAT-SC cache freshness, page-limit persistence and DAS/SAT concurrency."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch
import os
import sqlite3
import tempfile
import time
import unittest

from das_sat import INCOMPLETE, cross_check
from sat import (
    PAGE_LIMIT_STATUS,
    PREDATES_CLOSE,
    cache_covers_period,
    period_ready_at,
    read_cache,
    sao_paulo_tz,
    sync,
)
from sat_storage import sat_database

CNPJ = '12345678000195'
DEST = '00000000001163'
PERIOD = '2026-11'
DATA = dict(cnpj=CNPJ, year=2026, month=11, revenue=Decimal('90.00'),
            rbt12=Decimal('100000.00'), due=Decimal('3.60'))
CALC = dict(annex='I', band=1, effective=Decimal('0.04'), total=Decimal('3.60'),
            amounts={}, reported={}, differences={}, retained_revenue=Decimal('0.00'))
LINES = ['CNPJ: ' + CNPJ, 'Competência: 11/2026', 'Receita Domínio: 90.00',
         'RBT12: 100000.00', 'DAS Domínio: 3.60', 'DAS calculado: 3.60',
         'Diferença DAS: 0.00', 'Anexo: I']


def nfe_xml(key, cnpj, *, vprod='100.00', vdesc='10.00', period=PERIOD):
    return f'''<nfeProc><NFe><infNFe Id="NFe{key}">
      <ide><finNFe>1</finNFe><tpNF>1</tpNF><nNF>1</nNF><dhEmi>{period}-10T10:00:00-03:00</dhEmi></ide>
      <emit><CNPJ>{cnpj}</CNPJ><xNome>Emitente ficticio</xNome></emit>
      <dest><CNPJ>{DEST}</CNPJ><xNome>Destino ficticio</xNome></dest>
      <det><prod><CFOP>5102</CFOP><vProd>{vprod}</vProd><vDesc>{vdesc}</vDesc><indTot>1</indTot></prod></det>
      <total><ICMSTot><vNF>{vprod}</vNF></ICMSTot></total>
    </infNFe></NFe>
    <protNFe><infProt><cStat>100</cStat><chNFe>{key}</chNFe></infProt></protNFe></nfeProc>'''.encode()


def seed(base, cnpj, docs, status='118 — DF-e localizados', synced_at=None):
    Path(base).mkdir(parents=True, exist_ok=True)
    with sat_database(base) as db:
        db.execute('INSERT OR REPLACE INTO state (cnpj, nsu, until, status, synced_at) VALUES (?,?,?,?,?)',
                   (cnpj, len(docs), 0, status, synced_at))
        for nsu, xml in enumerate(docs, 1):
            db.execute('INSERT OR REPLACE INTO docs VALUES (?,?,?)', (cnpj, nsu, xml))
        db.commit()


def fake_client(pages):
    from zeep import xsd

    class FakeClient:
        def __init__(self, *args, **kwargs):
            element = MagicMock()
            element.type = xsd.String()
            operation = MagicMock()
            operation.input.body.type.elements = [('parameters', element)]
            operation.input.signature.return_value = 'parameters: string'
            service = MagicMock()
            service._binding_options = {
                'address': 'https://satnfe.sef.sc.gov.br/ws/distribuicao/nfedownloadv2.asmx'
            }
            service._binding._operations = {'NfeDownloadContab': operation}
            response = MagicMock()
            response.content = b'<retDistNFeSC/>'
            response.raise_for_status = lambda: None
            service.NfeDownloadContab.return_value = response
            self.service = service

        def settings(self, **kwargs):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    replies = iter(pages)

    def parse_reply(_raw):
        return next(replies)

    return FakeClient, parse_reply


class SchemaMigrationTests(unittest.TestCase):
    def test_existing_state_table_gains_synced_at(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sat.sqlite'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE state (cnpj TEXT PRIMARY KEY, nsu INTEGER, until REAL, status TEXT)')
                db.execute("INSERT INTO state VALUES ('12345678000195',42,123,'118 — DF-e localizados')")
                db.execute('PRAGMA user_version=2')
            db.close()
            with sat_database(tmp) as db:
                columns = [row[1] for row in db.execute('PRAGMA table_info(state)')]
                self.assertIn('synced_at', columns)
                row = db.execute('SELECT nsu, until, status, synced_at FROM state WHERE cnpj=?', (CNPJ,)).fetchone()
                self.assertEqual(row[:3], (42, 123, '118 — DF-e localizados'))
                self.assertIsNone(row[3])
                self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 3)
            with sat_database(tmp) as db:
                self.assertIn('synced_at', [row[1] for row in db.execute('PRAGMA table_info(state)')])
                self.assertEqual(db.execute('SELECT nsu FROM state').fetchone()[0], 42)

    def test_new_database_creates_synced_at(self):
        with tempfile.TemporaryDirectory() as tmp:
            with sat_database(tmp) as db:
                columns = [row[1] for row in db.execute('PRAGMA table_info(state)')]
                self.assertEqual(columns, ['cnpj', 'nsu', 'until', 'status', 'synced_at'])
                self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 3)


class CacheFreshnessTests(unittest.TestCase):
    def test_period_ready_at_is_next_month_start_plus_24h(self):
        ready = period_ready_at(PERIOD)
        expected = datetime(2026, 12, 2, tzinfo=sao_paulo_tz()).timestamp()
        self.assertEqual(ready, expected)
        december = period_ready_at('2026-12')
        self.assertEqual(december, datetime(2027, 1, 2, tzinfo=sao_paulo_tz()).timestamp())

    def test_utc_minus_three_fallback_when_zoneinfo_missing(self):
        from zoneinfo import ZoneInfoNotFoundError
        with patch('zoneinfo.ZoneInfo', side_effect=ZoneInfoNotFoundError('America/Sao_Paulo')):
            tz = sao_paulo_tz()
        self.assertEqual(tz, timezone(timedelta(hours=-3)))
        with patch('sat.sao_paulo_tz', return_value=timezone(timedelta(hours=-3))):
            self.assertEqual(period_ready_at(PERIOD), datetime(2026, 12, 2, tzinfo=timezone(timedelta(hours=-3))).timestamp())

    def test_read_cache_before_close_plus_24h_is_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            stale = period_ready_at(PERIOD) - 1
            seed(tmp, CNPJ, [nfe_xml('1' * 44, CNPJ)], synced_at=stale)
            evidence = read_cache(tmp, CNPJ, PERIOD)
            self.assertFalse(evidence['complete'])
            self.assertEqual(evidence['sales'], Decimal('90.00'))
            self.assertIn(PREDATES_CLOSE, evidence['status'])
            self.assertFalse(cache_covers_period(stale, PERIOD))
            self.assertFalse(cache_covers_period(period_ready_at(PERIOD), PERIOD))
            report = '\n'.join(cross_check(tmp, DATA, CALC, LINES))
            self.assertIn(INCOMPLETE, report)
            self.assertIn('Receita SAT-SC parcial: 90.00', report)
            self.assertIn('Sincronize o SAT-SC novamente após o fechamento da competência', report)
            self.assertIn('REVISÃO MANUAL OBRIGATÓRIA', report)
            self.assertNotIn('Diferença receita:', report)
            self.assertNotIn('Base do DAS Proposto: receita SAT-SC', report)

    def test_legacy_118_without_synced_at_is_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, CNPJ, [nfe_xml('1' * 44, CNPJ)], synced_at=None)
            evidence = read_cache(tmp, CNPJ, PERIOD)
            self.assertFalse(evidence['complete'])
            self.assertIn(PREDATES_CLOSE, evidence['status'])

    def test_read_cache_after_close_plus_24h_is_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            fresh = period_ready_at(PERIOD) + 1
            seed(tmp, CNPJ, [nfe_xml('1' * 44, CNPJ)], synced_at=fresh)
            evidence = read_cache(tmp, CNPJ, PERIOD)
            self.assertTrue(evidence['complete'])
            self.assertEqual(evidence['sales'], Decimal('90.00'))
            self.assertNotIn(PREDATES_CLOSE, evidence['status'])
            self.assertTrue(cache_covers_period(fresh, PERIOD))
            report = '\n'.join(cross_check(tmp, DATA, CALC, LINES))
            self.assertIn('Receita SAT-SC: 90.00', report)
            self.assertIn('Diferença receita: 0.00', report)
            self.assertNotIn(INCOMPLETE, report)


class SyncPersistenceTests(unittest.TestCase):
    def test_complete_118_persists_synced_at(self):
        xml = nfe_xml('1' * 44, CNPJ)
        pages = [(118, 'ok', 1, [(1, xml)])]
        client, parse_reply = fake_client(pages)
        with tempfile.TemporaryDirectory() as tmp, \
             patch('sat._pkcs12_session_data', return_value=b'pfx'), \
             patch('sat.Pkcs12Adapter'), \
             patch('sat.requests.Session'), \
             patch('sat.Client', client), \
             patch('sat.parse_reply', side_effect=parse_reply):
            before = time.time()
            status, _, _ = sync(tmp, 'cert', 'secret', CNPJ, PERIOD)
            after = time.time()
            self.assertTrue(status.startswith('118'))
            with sat_database(tmp) as db:
                row = db.execute('SELECT status, synced_at FROM state WHERE cnpj=?', (CNPJ,)).fetchone()
            self.assertEqual(row[0], '118 — DF-e localizados')
            self.assertIsNotNone(row[1])
            self.assertGreaterEqual(row[1], before)
            self.assertLessEqual(row[1], after)

    def test_error_status_does_not_mark_synced_at(self):
        pages = [(9999, 'falha', 0, [])]
        client, parse_reply = fake_client(pages)
        with tempfile.TemporaryDirectory() as tmp, \
             patch('sat._pkcs12_session_data', return_value=b'pfx'), \
             patch('sat.Pkcs12Adapter'), \
             patch('sat.requests.Session'), \
             patch('sat.Client', client), \
             patch('sat.parse_reply', side_effect=parse_reply):
            seed(tmp, CNPJ, [], synced_at=period_ready_at(PERIOD) + 10)
            with sat_database(tmp) as db:
                db.execute('UPDATE state SET until=0 WHERE cnpj=?', (CNPJ,))
                db.commit()
            sync(tmp, 'cert', 'secret', CNPJ, PERIOD)
            with sat_database(tmp) as db:
                row = db.execute('SELECT status, synced_at FROM state WHERE cnpj=?', (CNPJ,)).fetchone()
            self.assertTrue(row[0].startswith('9999'))
            self.assertIsNone(row[1])
            evidence = read_cache(tmp, CNPJ, PERIOD)
            self.assertFalse(evidence['complete'])

    def test_page_limit_persists_incomplete_status(self):
        pages = []
        for page in range(200):
            start = page * 50 + 1
            docs = [(start + offset, b'<nfeProc/>') for offset in range(50)]
            pages.append((118, 'ok', start + 49, docs))
        client, parse_reply = fake_client(pages)
        with tempfile.TemporaryDirectory() as tmp, \
             patch('sat._pkcs12_session_data', return_value=b'pfx'), \
             patch('sat.Pkcs12Adapter'), \
             patch('sat.requests.Session'), \
             patch('sat.Client', client), \
             patch('sat.parse_reply', side_effect=parse_reply):
            status, until, _ = sync(tmp, 'cert', 'secret', CNPJ, PERIOD)
            self.assertIn(PAGE_LIMIT_STATUS, status)
            self.assertTrue(status.startswith('CACHE'))
            with sat_database(tmp) as db:
                row = db.execute('SELECT nsu, until, status, synced_at FROM state WHERE cnpj=?', (CNPJ,)).fetchone()
            self.assertEqual(row[0], 10000)
            self.assertEqual(row[2], PAGE_LIMIT_STATUS)
            self.assertIsNone(row[3])
            evidence = read_cache(tmp, CNPJ, PERIOD)
            self.assertFalse(evidence['complete'])
            self.assertEqual(evidence['status'], PAGE_LIMIT_STATUS)
            self.assertEqual(until, 0)


class DasSatConcurrencyTests(unittest.TestCase):
    def test_sat_starts_are_blocked_while_das_audit_runs(self):
        from app import Window
        from PySide6.QtWidgets import QApplication
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp, QT_QPA_PLATFORM='offscreen'), patch.object(Window, 'check_updates'):
            qt = QApplication.instance() or QApplication([])
            window = Window()
            try:
                window.das_button.setEnabled(False)
                window.busy = False
                with patch('app.sync') as sat_sync, patch('threading.Thread') as thread:
                    window.start_sat(False)
                    window.start_sat(True)
                    sat_sync.assert_not_called()
                    thread.assert_not_called()
                self.assertFalse(window.busy)
                with patch('sat_batch.registered_companies') as companies, \
                     patch('PySide6.QtWidgets.QMessageBox.question') as question, \
                     patch('threading.Thread') as thread:
                    window.start_sat_batch()
                    companies.assert_not_called()
                    question.assert_not_called()
                    thread.assert_not_called()
                self.assertFalse(window.busy)
                window.das_button.setEnabled(True)
                window.sat_cnpj.setText('')
                with patch('PySide6.QtWidgets.QMessageBox.warning') as warning:
                    window.start_sat(False)
                    warning.assert_called()
            finally:
                from PySide6.QtCore import QEvent
                window.das_button.setEnabled(True)
                window.close()
                window.deleteLater()
                qt.sendPostedEvents(window, QEvent.Type.DeferredDelete)
                qt.processEvents()
