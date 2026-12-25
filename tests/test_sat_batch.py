"""SAT-SC batch, previous competência and local cache. Synthetic XML only."""
from datetime import date
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from batch import Cancelled, Control
from sat import period_ready_at, read_cache
from sat_batch import execute, period_key, previous_competence, registered_companies
from sat_storage import sat_database
import registry

A = '12345678000195'
B = '00000000001082'
C = '00000000001163'
PERIOD = '2026-11'


def nfe_xml(key, cnpj, *, cfop='5102', vprod='100.00', vdesc='10.00', fin='1', tp='1', prot='100', period=PERIOD):
    return f'''<nfeProc><NFe><infNFe Id="NFe{key}">
      <ide><finNFe>{fin}</finNFe><tpNF>{tp}</tpNF><nNF>1</nNF><dhEmi>{period}-10T10:00:00-03:00</dhEmi></ide>
      <emit><CNPJ>{cnpj}</CNPJ><xNome>Emitente ficticio</xNome></emit>
      <dest><CNPJ>{C}</CNPJ><xNome>Destino ficticio</xNome></dest>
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


class CompetenceTests(unittest.TestCase):
    def test_previous_month_and_january_rollover(self):
        self.assertEqual(previous_competence(date(2026, 12, 25)), (2026, 11))
        self.assertEqual(previous_competence(date(2026, 1, 1)), (2025, 12))
        self.assertEqual(previous_competence(date(2026, 3, 31)), (2026, 2))
        self.assertEqual(period_key(2025, 12), '2025-12')
        with self.assertRaises(ValueError):
            period_key(2026, 13)


class CacheTests(unittest.TestCase):
    def test_missing_cache_is_not_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            evidence = read_cache(tmp, A, PERIOD)
            self.assertTrue(evidence['missing'])
            self.assertFalse(evidence['complete'])
            self.assertIsNone(evidence['sales'])
            self.assertFalse((Path(tmp) / 'sat.sqlite').exists())

    def test_sales_discount_cfop_cancel_and_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            sale = '1' * 44
            cancelled = '2' * 44
            remessa = '3' * 44
            seed(tmp, A, [nfe_xml(sale, A),
                          nfe_xml(remessa, A, cfop='5915', vprod='80.00', vdesc='0.00')])
            first = read_cache(tmp, A, PERIOD)
            self.assertFalse(first['missing'])
            self.assertTrue(first['complete'])
            self.assertEqual(first['sales'], Decimal('90.00'))
            seed(tmp, A, [nfe_xml(sale, A),
                          nfe_xml(remessa, A, cfop='5915', vprod='80.00', vdesc='0.00'),
                          nfe_xml(cancelled, A, vprod='50.00', vdesc='0.00'),
                          event_xml(cancelled)])
            refreshed = read_cache(tmp, A, PERIOD)
            self.assertEqual(refreshed['sales'], Decimal('90.00'))
            self.assertEqual(refreshed['cancelled'], 1)
            other = read_cache(tmp, B, PERIOD)
            self.assertTrue(other['missing'])
            self.assertIsNone(other['sales'])

    def test_denied_invoice_blocks_complete_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, A, [nfe_xml('4' * 44, A, prot='302')])
            evidence = read_cache(tmp, A, PERIOD)
            self.assertFalse(evidence['complete'])
            self.assertEqual(evidence['review'], 1)
            self.assertEqual(evidence['sales'], Decimal(0))

    def test_confirmed_empty_period_is_zero_after_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, A, [])
            evidence = read_cache(tmp, A, PERIOD)
            self.assertFalse(evidence['missing'])
            self.assertTrue(evidence['complete'])
            self.assertEqual(evidence['sales'], Decimal(0))


class BatchTests(unittest.TestCase):
    def test_registered_companies_skip_blank_cnpj(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'empresas.json'
            registry.save(path, [dict(code='1', alias='Comercio', cnpj=A),
                                 dict(code='2', alias='SemCnpj', cnpj=''),
                                 dict(code='3', alias='Servico', cnpj=B)])
            self.assertEqual(registered_companies(path), [A, B])

    def test_multi_company_error_isolation_progress_and_cancel(self):
        events = []
        calls = []

        def query(base, cert, password, cnpj, period, online, control):
            calls.append(cnpj)
            control.checkpoint()
            if cnpj == B:
                raise RuntimeError('Certificado A1: senha incorreta')
            if cnpj == C:
                control.cancel()
                control.checkpoint()
            rows = [(('Saídas', '1' * 44, '1', '2026-11-10', 'Destino', '5102', Decimal('100'), b'<xml/>', Decimal('90')), 'Recebida')]
            return '118 — DF-e localizados', 0, rows

        control = Control()
        pending, results = execute('/tmp', 'cert', 'secret', [A, B, C], PERIOD, control, events.append, query=query)
        self.assertEqual(calls, [A, B, C])
        self.assertEqual(pending, [B, C])
        self.assertTrue(results[A]['complete'])
        self.assertEqual(results[A]['sales'], Decimal('90'))
        self.assertNotIn(B, results)
        self.assertTrue(any(item[0] == 'sat_batch' and item[1] == A and item[2] == 'Consultando' for item in events if isinstance(item, tuple)))
        self.assertTrue(any(isinstance(item, str) and 'lote SAT' in item and 'senha incorreta' in item for item in events))
        self.assertFalse(any('secret' in str(item) for item in events))

    def test_cancel_before_start_keeps_all_pending(self):
        control = Control()
        control.cancel()
        query = Mock()
        pending, results = execute('/tmp', '', '', [A, B], PERIOD, control, lambda *_: None, query=query)
        self.assertEqual(pending, [A, B])
        self.assertEqual(results, {})
        query.assert_not_called()

    def test_partial_cache_status_stays_pending(self):
        def query(*_args):
            rows = [(('Saídas', '1' * 44, '1', '2026-11-10', 'Destino', '5102', Decimal('100'), b'<xml/>', Decimal('90')), 'A CONFERIR')]
            return 'CACHE — 118 — DF-e localizados | Atualização não confirmada', 0, rows

        pending, results = execute('/tmp', '', '', [A], PERIOD, Control(), lambda *_: None, query=query)
        self.assertEqual(pending, [A])
        self.assertFalse(results[A]['complete'])
        self.assertEqual(results[A]['review'], 1)
