"""LOTE-01 — regressão do lote NFS-e por empresa.

Revisão de referência: develop/bridge-estabilidade-012 @ b382007bac064928ea11f38b70c6e71a2afc4171

Critério de aceite (registrado antes de qualquer alteração de produção):
1. Empresa A, consulta sem notas: exatamente uma linha visível com situação
   'Sem notas', quantidade 0 e valor 0.
2. Empresa B, duas notas de R$ 40,00 e R$ 60,00: uma linha, total do lote R$ 100,00.
3. Empresa C, tempo esgotado (timeout): linha de ERRO, nunca 'Sem notas'.
4. Reabrir o lote e repetir o evento de conclusão: continuam 3 empresas, sem
   duplicar linhas nem total.

Comando repetível:
    python3 -m pytest tests/test_lote01.py -v

Consulta real, portal e rede ficam substituídos por stubs. Dados sintéticos.
A grade visível é lida de QTableWidget com QT_QPA_PLATFORM=offscreen.
O registro persistido cobre fila-nfse.json e stats_nfse em monitor.sqlite3.
"""
from contextlib import closing
from decimal import Decimal
from pathlib import Path
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization.pkcs12 import serialize_key_and_certificates
from cryptography.x509.oid import NameOID
import requests

import invoice_queue as invoices


A = '12345678000195'
B = '00000000001082'
C = '00000000001163'
MONTH = 11
YEAR = 2026
PERIOD = f'{MONTH:02d}/{YEAR}'
PASSWORD = 'lote01-sintetico'
NAMES = {A: 'Empresa A Sintetica', B: 'Empresa B Sintetica', C: 'Empresa C Sintetica'}


def _synthetic_pfx(path, password):
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'LOTE-01 synthetic')])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=40))
        .sign(key, hashes.SHA256())
    )
    data = serialize_key_and_certificates(
        b'lote01', key, cert, None, serialization.BestAvailableEncryption(password.encode('utf-8')))
    Path(path).write_bytes(data)
    return data


def _nfse_xml(cnpj, number, amount, key):
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<NFSe>
  <infNFSe Id="NFS{key}">
    <nNFSe>{number}</nNFSe>
    <cStat>100</cStat>
    <emit><CNPJ>{cnpj}</CNPJ><xNome>{NAMES[cnpj]}</xNome></emit>
    <valores><vTotalRet>0.00</vTotalRet></valores>
    <DPS>
      <infDPS>
        <dhEmi>{YEAR}-{MONTH:02d}-10T10:00:00-03:00</dhEmi>
        <dCompet>{YEAR}-{MONTH:02d}-01</dCompet>
        <prest><CNPJ>{cnpj}</CNPJ><xNome>{NAMES[cnpj]}</xNome></prest>
        <toma><CNPJ>{A}</CNPJ><xNome>Tomador Sintetico</xNome></toma>
        <serv><cServ><xDescServ>Servico sintetico lote</xDescServ></cServ></serv>
        <valores>
          <vServPrest><vServ>{amount}</vServ></vServPrest>
          <trib><tribMun><tpRetISSQN>1</tpRetISSQN></tribMun></trib>
        </valores>
      </infDPS>
    </DPS>
  </infNFSe>
</NFSe>'''


class _Resp:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload
        self.headers = {}

    def json(self):
        return self._payload


def _end():
    return _Resp(404, {'Erros': [{'Codigo': 'E2220', 'Descricao': 'Fim sintetico da distribuicao'}],
                       'Alertas': [], 'LoteDFe': []})


def _docs(docs):
    return _Resp(200, {'Erros': [], 'Alertas': [], 'LoteDFe': docs})


class Lote01Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ['QT_QPA_PLATFORM'] = 'offscreen'
        from PySide6.QtWidgets import QApplication
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        env = patch.dict(os.environ, LOCALAPPDATA=str(self.tmp), QT_QPA_PLATFORM='offscreen')
        env.start()
        self.addCleanup(env.stop)
        self.base = self.tmp / 'CCP-NFSe'
        self.base.mkdir(parents=True, exist_ok=True)
        self.cert = self.base / 'sintetico.pfx'
        _synthetic_pfx(self.cert, PASSWORD)
        self.http_calls = []
        self.windows = []

    def tearDown(self):
        from PySide6.QtCore import QEvent
        for window in self.windows:
            window.close()
            window.deleteLater()
        self.qt.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.qt.processEvents()

    def _open(self):
        from app import Window
        with patch.object(Window, 'check_updates'):
            window = Window()
        window.show()
        window.navigate(3)
        window.fields['cert'].setText(str(self.cert))
        window.fields['password'].setText(PASSWORD)
        window.env.setCurrentText('Produção')
        window.batch_month.setCurrentText(f'{MONTH:02d}')
        window.batch_year.setValue(YEAR)
        window.batch_operation.setCurrentIndex(0)
        window.batch_input.setPlainText('\n'.join((A, B, C)))
        self.qt.processEvents()
        self.windows.append(window)
        return window

    def _session_get(self, url, params=None, timeout=None, allow_redirects=False):
        cnpj = (params or {}).get('cnpjConsulta')
        nsu = int(str(url).rstrip('/').rsplit('/', 1)[-1])
        self.http_calls.append((cnpj, nsu, url))
        if cnpj == C:
            raise requests.exceptions.Timeout('tempo esgotado sintetico')
        if cnpj == A:
            return _end()
        if cnpj == B:
            if nsu == 0:
                docs = [
                    {'NSU': '1', 'ChaveAcesso': '1' * 50,
                     'ArquivoXml': _nfse_xml(B, '1', '40.00', '1' * 50)},
                    {'NSU': '2', 'ChaveAcesso': '2' * 50,
                     'ArquivoXml': _nfse_xml(B, '2', '60.00', '2' * 50)},
                ]
                return _docs(docs)
            return _end()
        raise AssertionError(f'CNPJ inesperado no stub: {cnpj}')

    def _wait_idle(self, window, ticks=400):
        from PySide6.QtTest import QTest
        for _ in range(ticks):
            QTest.qWait(25)
            if not window.busy:
                window.poll()
                self.qt.processEvents()
                return
        window.poll()
        self.fail('lote não encerrou a tempo')

    def _run_lote(self, window):
        from batch import Control
        with patch('requests.Session.get', side_effect=self._session_get), \
             patch('company.resolve', side_effect=lambda cnpj, env, historical, log, checkpoint=lambda: None: NAMES.get(cnpj, historical or '')), \
             patch.object(Control, 'wait', lambda self, seconds: self.checkpoint()), \
             patch('PySide6.QtWidgets.QMessageBox.warning') as warning, \
             patch('PySide6.QtWidgets.QMessageBox.question', return_value=1):
            window.start_batch(False)
            self._wait_idle(window)
            if warning.called:
                self.fail('lote recusado: ' + str(warning.call_args))
        return window

    def _visible_rows(self, window):
        table = window.batch_table
        rows = []
        for row in range(table.rowCount()):
            if table.isRowHidden(row):
                continue
            values = []
            for col in range(table.columnCount()):
                item = table.item(row, col)
                values.append('' if item is None else item.text())
            rows.append(values)
        return rows

    def _rows_by_cnpj(self, window):
        grouped = {}
        for values in self._visible_rows(window):
            grouped.setdefault(values[0], []).append(values)
        return grouped

    def _parse_money(self, text):
        raw = (text or '').replace('R$', '').strip()
        if raw in ('', '—', '-'):
            return None
        return Decimal(raw.replace('.', '').replace(',', '.'))

    def _lote_total(self, window):
        total = Decimal('0')
        for values in self._visible_rows(window):
            amount = self._parse_money(values[5] if len(values) > 5 else '')
            if amount is not None:
                total += amount
        status = window.batch_status.text()
        return total, status

    def _queue(self):
        path = self.base / invoices.FILE
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding='utf-8'))

    def _stats(self):
        db_path = self.base / 'bridge-control' / 'monitor.sqlite3'
        if not db_path.exists():
            return {}
        with closing(sqlite3.connect(db_path)) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'stats_nfse' not in tables:
                return {}
            rows = db.execute('SELECT key,name,normal,issued FROM stats_nfse').fetchall()
        out = {}
        for key, name, normal, issued in rows:
            out[key] = dict(name=name, normal=Decimal(str(normal)), issued=issued)
        return out

    def test_lote01_four_cases(self):
        window = self._open()
        self._run_lote(window)
        grouped = self._rows_by_cnpj(window)
        visible = self._visible_rows(window)
        queue = self._queue()
        stats = self._stats()
        total, status_text = self._lote_total(window)

        # Caso 1 — Empresa A sem notas
        self.assertEqual(len(grouped.get(A, [])), 1, f'A deveria ter 1 linha visível, grade={visible}')
        row_a = grouped[A][0]
        self.assertIn('Sem notas', row_a[2], f'situação A={row_a[2]!r}')
        self.assertEqual(row_a[3], '0', f'quantidade A={row_a[3]!r}')
        self.assertEqual(self._parse_money(row_a[5]), Decimal('0'), f'valor A={row_a[5]!r}')
        self.assertIsNotNone(queue)
        self.assertIn(A, queue['done'])
        self.assertIn('Sem notas', queue.get('results',{}).get(A,{}).get('status',''))
        self.assertTrue(queue['results'][A].get('synced_at'))
        key_a = f'{A}|{PERIOD}'
        self.assertIn(key_a, stats, f'stats persistidos={stats}')
        self.assertEqual(stats[key_a]['issued'], 0)
        self.assertEqual(stats[key_a]['normal'], Decimal('0'))

        # Caso 2 — Empresa B duas notas, total do lote R$ 100,00
        self.assertEqual(len(grouped.get(B, [])), 1, f'B deveria ter 1 linha visível, grade={visible}')
        row_b = grouped[B][0]
        self.assertEqual(row_b[3], '2', f'quantidade B={row_b[3]!r}')
        self.assertEqual(self._parse_money(row_b[5]), Decimal('100.00'), f'valor B={row_b[5]!r}')
        self.assertEqual(total, Decimal('100.00'), f'total do lote={total} status={status_text!r}')
        self.assertIn(B, queue['done'])
        key_b = f'{B}|{PERIOD}'
        self.assertIn(key_b, stats)
        self.assertEqual(stats[key_b]['issued'], 2)
        self.assertEqual(stats[key_b]['normal'], Decimal('100'))

        # Caso 3 — Empresa C timeout: ERRO, nunca Sem notas
        self.assertEqual(len(grouped.get(C, [])), 1, f'C deveria ter 1 linha visível, grade={visible}')
        row_c = grouped[C][0]
        self.assertNotIn('Sem notas', row_c[2], f'timeout classificado como ausência de notas: {row_c[2]!r}')
        self.assertTrue(
            row_c[2].startswith(('Falha', 'Erro', 'ERRO')) or 'ERRO' in row_c[2].upper() or 'Falha' in row_c[2],
            f'linha C deveria ser ERRO, situação={row_c[2]!r}')
        self.assertNotEqual(row_c[3], '0', 'timeout não pode parecer quantidade zero confirmada')
        self.assertNotIn(C, queue['done'])
        self.assertIn(C, invoices.pending(queue))
        self.assertNotIn('Sem notas', queue.get('results',{}).get(C,{}).get('status',''))
        self.assertTrue(str(queue['results'][C].get('status','')).startswith(('Falha','Erro')))
        self.assertNotIn(f'{C}|{PERIOD}', stats, 'timeout não pode persistir snapshot completo de Sem notas')

        self.assertEqual(len(visible), 3, f'lote inicial deveria ter 3 linhas, grade={visible}')
        self.assertEqual({row[0] for row in visible}, {A, B, C})

        # Caso 4 — reabrir o lote e repetir o evento de conclusão
        pending = list(window.failed)
        window.close()
        self.qt.processEvents()
        reopened = self._open()
        reopened.navigate(3)
        self.qt.processEvents()
        # Restaura a visão do lote a partir do estado persistido, se a UI o fizer ao abrir.
        if hasattr(reopened, 'refresh_queries'):
            reopened.refresh_queries()
        reopened.poll()
        self.qt.processEvents()
        before_replay = self._visible_rows(reopened)
        reopened.batch_done(pending)
        reopened.batch_done(pending)
        self.qt.processEvents()
        after = self._visible_rows(reopened)
        after_grouped = self._rows_by_cnpj(reopened)
        after_total, after_status = self._lote_total(reopened)
        after_queue = self._queue()
        after_stats = self._stats()

        self.assertEqual(len(after), 3, f'reabrir/repetir conclusão deveria manter 3 linhas, antes={before_replay} depois={after}')
        self.assertEqual({row[0] for row in after}, {A, B, C})
        self.assertEqual(len(after_grouped.get(A, [])), 1)
        self.assertEqual(len(after_grouped.get(B, [])), 1)
        self.assertEqual(len(after_grouped.get(C, [])), 1)
        self.assertIn('Sem notas', after_grouped[A][0][2])
        self.assertNotIn('Sem notas', after_grouped[C][0][2])
        self.assertEqual(after_total, Decimal('100.00'), f'total duplicado ou perdido: {after_total} status={after_status!r}')
        self.assertEqual(after_queue['companies'], [A, B, C])
        self.assertEqual(after_queue['done'], [A, B])
        self.assertEqual(after_stats[key_a]['issued'], 0)
        self.assertEqual(after_stats[key_b]['normal'], Decimal('100'))
        self.assertEqual(len(after_stats), 2, f'stats duplicados ou incompletos: {after_stats}')

    def test_old_queue_http_500_shows_dash_not_zero(self):
        """Fila antiga sem results: HTTP 500 não pode parecer Sem notas com 0 / R$ 0,00."""
        plan = invoices.plan(
            dict(month=f'{MONTH:02d}', year=str(YEAR), env='Produção', format='CONSULTA', out='', folders={}),
            [A, B, C], 'CCP')
        invoices.save(self.base, plan)
        self.assertNotIn('results', invoices.read(self.base))

        window = self._open()
        self.assertEqual(window.batch_table.rowCount(), 3)

        def http_500(url, params=None, timeout=None, allow_redirects=False):
            cnpj = (params or {}).get('cnpjConsulta')
            if cnpj == C:
                return _Resp(500, {'Erros': [{'Codigo': 'E9999', 'Descricao': 'falha sintetica'}],
                                   'Alertas': [], 'LoteDFe': []})
            return self._session_get(url, params, timeout, allow_redirects)

        from batch import Control
        from PySide6.QtWidgets import QMessageBox
        with patch('requests.Session.get', side_effect=http_500), \
             patch('company.resolve', side_effect=lambda cnpj, env, historical, log, checkpoint=lambda: None: NAMES.get(cnpj, historical or '')), \
             patch.object(Control, 'wait', lambda self, seconds: self.checkpoint()), \
             patch('PySide6.QtWidgets.QMessageBox.warning') as warning, \
             patch('PySide6.QtWidgets.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
            window.start_batch(True)
            self._wait_idle(window)
            if warning.called:
                self.fail('lote recusado: ' + str(warning.call_args))

        visible = self._visible_rows(window)
        grouped = self._rows_by_cnpj(window)
        self.assertEqual(len(grouped.get(C, [])), 1, f'C deveria ter 1 linha visível, grade={visible}')
        row_c = grouped[C][0]
        self.assertIn('Parcial', row_c[2], f'situação C={row_c[2]!r}')
        self.assertNotIn('Sem notas', row_c[2])
        self.assertEqual(row_c[3], '—', f'HTTP 500 não pode mostrar quantidade zero: {row_c!r}')
        self.assertEqual(row_c[5], '—', f'HTTP 500 não pode mostrar valor zero: {row_c!r}')
        self.assertEqual(grouped[A][0][3], '0')
        self.assertEqual(self._parse_money(grouped[A][0][5]), Decimal('0'))
        total, status_text = self._lote_total(window)
        self.assertEqual(total, Decimal('100.00'), f'total conclusivo={total} status={status_text!r}')
        visible_total = getattr(window, 'batch_total', None)
        self.assertIsNotNone(visible_total, 'total visível do lote ausente')
        self.assertIn('100,00', visible_total.text())
        self.assertIn('conclusivo', visible_total.text().casefold())
        queue = self._queue()
        self.assertEqual(queue['results'][C]['complete'], False)
        self.assertEqual(queue['results'][C]['notes'], 0)


if __name__ == '__main__':
    unittest.main()
