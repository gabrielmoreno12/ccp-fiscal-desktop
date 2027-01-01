import os
from contextlib import closing
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import fiscal_stats as stats
import bridge_monitor as journal

ID='00000000000011'
KEY=ID+'|11/2026'


class LocalStats(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        profile=patch.dict(os.environ,LOCALAPPDATA=tmp.name,QT_QPA_PLATFORM='offscreen')
        profile.start()
        self.addCleanup(profile.stop)
        self.registry=Path(tmp.name)/'empresas.json'

    def data(self):
        return stats.read_data(self.registry)

    def snapshot(self,**fields):
        doc=dict(cnpj=ID,month=11,year=2026,company='Pátio',env='Produção',complete=True,
                 rows=[dict(classification=k,iss_retention='SIM',taker='Pessoa teste')
                       for k in ('NORMAL','CANCELADA','ESTORNO')],
                 counts=dict(NORMAL=1,CANCELADA=1),totals=dict(NORMAL=Decimal('100.09')))
        stats.save_invoices(dict(doc,**fields))

    def test_partial_and_test_environment_never_replace_complete(self):
        self.snapshot()
        self.snapshot()
        self.snapshot(complete=False,totals=dict(NORMAL=0))
        self.snapshot(env='Homologação',totals=dict(NORMAL=1))
        row,=self.data()['11/2026']
        self.assertEqual((row['issued'],row['retained'],row['valid'],row['cancelled']),(3,1,1,1))
        self.assertEqual(row['normal'],Decimal('100.09'))
        self.assertNotIn('Pessoa teste',str(row))
        self.snapshot(rows=[],counts=dict(NORMAL=0,CANCELADA=0),totals=dict(NORMAL=0))
        self.assertEqual(self.data()['11/2026'][0]['normal'],0)

    def test_legacy_and_reimport(self):
        with closing(journal.connect()) as db,db:
            db.execute('INSERT INTO audit VALUES(?,?,?,?,?)',(KEY,'Um','0.00','Pendente',1))
        rows=self.data()['11/2026']
        self.assertIsNone(stats.total(rows,'sn'))
        self.assertEqual(stats.total(rows,'das'),0)
        journal.audit_row(KEY,'Um','42.00','Pendente',revenue='700.00',declared='42.00')
        journal.audit_row(KEY,'Um','41.99','Divergência',revenue='699.90',declared='42.00')
        self.snapshot()
        row,=self.data()['11/2026']
        self.assertEqual((row['sn'],row['diff'],row['gap']),(Decimal('699.90'),Decimal('-.01'),Decimal('.01')))
        journal.audit_row(KEY)
        row,=self.data()['11/2026']
        self.assertNotIn('sn',row)
        self.assertEqual(row['status'],'Sem conferência')

    def test_different_packages_never_form_a_pair(self):
        with closing(journal.connect()) as db,db:
            for j,k in enumerate(['receipt','guide']):
                db.execute('INSERT INTO documents VALUES(?,?,?,?,?,?,?,?)',
                           (str(j),k,ID,'11/2026','42.00','sample.pdf',j,'Um'))
        self.assertEqual(self.data()['11/2026'][0]['paths'],dict(guide='sample.pdf'))

    def test_month_query_matches_full_history(self):
        for month in (10, 11):
            self.snapshot(month=month)
            period = f'{month:02d}/2026'
            journal.audit_row(ID+'|'+period, 'Um', '42.00', 'Pendente',
                              revenue='700.00', declared='42.00')
            with closing(journal.connect()) as db, db:
                for stamp, kind in enumerate(('receipt', 'guide')):
                    job = f'{month}-{stamp}'
                    db.execute('INSERT INTO documents VALUES(?,?,?,?,?,?,?,?)',
                               (job, kind, ID, period, '42.00', job+'.pdf', stamp, 'Um'))
        history = self.data()
        for period, rows in history.items():
            self.assertEqual(stats.read_data(self.registry, period=period), {period: rows})
        self.assertEqual(stats.read_data(self.registry, period='12/2026'), {})

    def test_filters_months_and_top(self):
        self.snapshot()
        rows=self.data()['11/2026']
        self.assertEqual(stats.filtered(rows,'PATIO'),rows)
        self.assertEqual(stats.filtered(rows,'00.000.000/0000-11'),rows)
        self.assertFalse(stats.filtered(rows,'','Pendente'))
        self.assertEqual(stats.previous_six('02/2026')[0],'09/2025')
        self.assertEqual(stats.top(rows,'sn'),[])
        self.assertIsNone(stats.amount('NaN'))
        self.assertIsNone(stats.amount('0.0001'))

    def test_real_controls(self):
        from PySide6.QtWidgets import QApplication, QWidget, QComboBox, QSpinBox
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from stats_ui import Dashboard
        qt=QApplication.instance() or QApplication([])
        host=QWidget()
        host.das_month=QComboBox()
        host.das_month.addItem('11')
        host.das_year=QSpinBox()
        host.das_year.setMaximum(2030)
        host.das_year.setValue(2026)
        host.registry_path=self.registry
        panel=Dashboard(host)
        panel.resize(1130,900)
        panel.show()
        try:
            panel.set_data({})
            self.assertEqual(panel.table.rowCount(),0)
            self.snapshot()
            for m in ('10','11'):
                journal.audit_row(ID+'|'+m+'/2026','Pátio','12','Pendente',revenue='200',declared='12')
                journal.audit_row('00000000000022|'+m+'/2026','Lua','6',stats.AVAILABLE,revenue='100',declared='6')
            panel.refresh()
            for _ in range(100):
                QTest.qWait(25)
                if not panel.poll.isActive():
                    break
            self.assertEqual(panel.table.rowCount(),2)
            self.assertIn('0,0%',panel.change.text())
            panel.table.sortItems(4,Qt.SortOrder.DescendingOrder)
            self.assertEqual(panel.table.item(0,0).text(),'Pátio')
            for i in range(panel.indicator.count()):
                panel.indicator.setCurrentIndex(i)
                qt.processEvents()
                self.assertFalse(panel.grab().isNull())
            panel.indicator.setCurrentIndex(0)
            def pick(kind,index):
                chart=panel.plots[kind]
                chart.grab()
                rect=next(box for box,i in chart.targets if i==index)
                QTest.mouseClick(chart,Qt.MouseButton.LeftButton,pos=rect.center().toPoint())
                QTest.qWait(220)
            pick('donut',1)
            self.assertEqual(panel.table.rowCount(),1)
            pick('rank',0)
            self.assertEqual(panel.search.text(),ID)
            pick('trend',4)
            self.assertEqual(panel.month.currentData(),'10/2026')
            self.assertEqual(panel.plots['notes'].values,[])
            panel.reset()
            self.assertEqual(panel.table.rowCount(),2)
        finally:
            panel.close()
            panel.deleteLater()
            host.deleteLater()
            qt.processEvents()
