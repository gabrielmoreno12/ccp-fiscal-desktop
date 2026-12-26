"""Isolated closing tests. No live browser, certificates or network."""
from decimal import Decimal
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

import bridge_job as jobs
import bridge_monitor as journal
import closing_month
import das_report
import fiscal_stats
import lot_store
from exercises import approved_period

PERIOD='11/2026'
ID='00000000000021'
OTHER='00000000000022'
SN="""Período: 11/2027
CNPJ: 00.000.000/0000-21
Início das atividades: 01/01/2020
Regime de Competência 1.000,00 0,00 1.000,00
ao período de apuração (RBT12) 100.000,00 0,00 100.000,00
Outros Acréscimos: 0,00
Outras Deduções: 0,00
Valor Diferido: 0,00
Valor Fixo ICMS: 0,00
Valor Fixo ISS: 0,00
Simples Nacional a recolher: 60,00"""


class ClosingTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        profile=patch.dict(os.environ, LOCALAPPDATA=temp.name, QT_QPA_PLATFORM='offscreen')
        profile.start()
        self.addCleanup(profile.stop)
        self.keys=[((ID,PERIOD),'a'*64),((OTHER,PERIOD),'b'*64)]
        self.candidates=[dict(cnpj=c,period=p,fingerprint=f) for (c,p),f in self.keys]
        self.job=dict(self.candidates[0],id='1'*32,das='60.00')
        self.second=dict(self.candidates[1],id='2'*32,das='64.00')

    def docs(self,job):
        paths={}
        for kind in ('receipt','guide'):
            f=self.root/(kind+job['id']+'.pdf')
            f.write_bytes(b'%PDF-1.4 sample')
            paths[kind]=f
        journal.record_documents(job,paths)
        return paths

    def test_preview_never_approves(self):
        with self.assertRaises(ValueError):das_report.parse(SN)
        data=das_report.parse(SN,preview=True)
        self.assertIsNone(data['calculation'])
        self.assertEqual(data['due'],Decimal('60'))
        self.assertTrue(approved_period(PERIOD))
        for month in ('11/2027','11/2025','13/2026','00/2026','2026-02'):
            self.assertFalse(approved_period(month))
        with self.assertRaises(ValueError):das_report.parse(SN.replace('2027','2028'),preview=True)
        zero=SN.replace('1.000,00','0,00').replace('60,00','0,00')
        with self.assertRaises(ValueError):das_report.parse(zero)
        self.assertIsNone(das_report.parse(zero,preview=True)['calculation'])
        self.assertEqual(das_report.parse(zero.replace('2027','2026'))['calculation']['total'],0)
        with self.assertRaises(ValueError):jobs.dispatch('CNPJ: '+ID+'\nCompetência: 11/2027',test_mode=True,confirm_repeat=True)
        self.assertIsNone(jobs.active())

    def test_crash_and_resume(self):
        lot_store.create(self.keys,self.root)
        lot_store.claim(self.job)
        # No package or status received before the simulated crash.
        saved=lot_store.reconcile()
        self.assertEqual(lot_store.remaining(saved,self.candidates,self.root),self.keys[1:])
        self.assertEqual(saved[0]['phase'],'review')
        with self.assertRaises(ValueError):lot_store.claim(self.job)
        with self.assertRaises(ValueError):lot_store.create(self.keys,self.root)
        with self.assertRaises(ValueError):lot_store.finish(self.job)
        with self.assertRaises(ValueError):lot_store.remaining(saved,self.candidates,self.root/'other')
        with self.assertRaises(ValueError):lot_store.remaining(saved,[dict(self.second,fingerprint='f'*64)],self.root)
        lot_store.claim(self.second)
        self.docs(self.second)
        lot_store.finish(self.second)
        self.assertEqual([r['phase'] for r in lot_store.reconcile()],['review','done'])
        jobs.lock_path(self.job).write_text('{}')
        lot_store.discard()
        self.assertTrue(jobs.lock_path(self.job).exists())
        self.assertFalse(lot_store.snapshot())
        self.assertEqual(journal.archived_kinds(self.second),{'receipt','guide'})

    def test_empty_or_same_file_never_completes(self):
        lot_store.create(self.keys,self.root)
        lot_store.claim(self.job)
        paths=self.docs(self.job)
        paths['receipt'].write_bytes(b'')
        self.assertFalse(lot_store.has_pair(self.job))
        journal.record_documents(self.job,{'receipt':paths['guide']})
        self.assertFalse(lot_store.has_pair(self.job))
        self.assertEqual(lot_store.reconcile()[0]['phase'],'review')

    def test_pair_and_reconciliation(self):
        lot_store.create(self.keys,self.root)
        with self.assertRaises(ValueError):lot_store.claim(self.second)
        lot_store.claim(self.job)
        self.docs(self.job)
        self.assertEqual(lot_store.reconcile()[0]['phase'],'done')
        lot_store.claim(self.second)
        self.docs(self.second)
        self.assertFalse(lot_store.reconcile())

    def test_failed_claim_blocks_real_package(self):
        from test_bridge_job import JobTests
        report=JobTests().report()
        with self.assertRaises(ValueError):
            jobs.dispatch(report,before_publish=lot_store.claim)
        self.assertIsNone(jobs.active())

    def test_no_pair_across_jobs_or_mismatched_values(self):
        journal.audit_row(ID+'|'+PERIOD,'Demo','61','Pendente',revenue='1000',declared='61')
        paths=self.docs(self.job)
        def action():
            return closing_month.load_month(self.root/'companies.json',PERIOD)[0][-1]
        self.assertEqual(action(),'Conferir valor do pacote')
        journal.audit_row(ID+'|'+PERIOD,'Demo','60','Pendente',revenue='1000',declared='60')
        self.assertEqual(action(),'PDFs localizados')
        paths['receipt'].unlink()
        self.assertEqual(action(),'Conferir PDFs')
        paths['receipt'].write_bytes(b'%PDF')
        journal.record_documents(dict(self.job,id='3'*32),{'receipt':paths['receipt']})
        self.assertEqual(action(),'Conferir PDFs')

    def test_xml_record_survives_query_and_csv(self):
        result=dict(cnpj=ID,month=11,year=2026,company='=EXEMPLO',env='Produção',complete=True,
                    rows=[],counts=dict(NORMAL=0,CANCELADA=0),totals=dict(NORMAL=0))
        fiscal_stats.save_invoices(dict(result,download=True,imported=0))
        fiscal_stats.save_invoices(result)
        row,=closing_month.load_month(self.root/'companies.json',PERIOD)
        self.assertEqual(row[2:4],('0','0'))
        out=self.root/'list.csv'
        closing_month.export(out,PERIOD,[row])
        self.assertIn("'=EXEMPLO",out.read_text(encoding='utf-8-sig'))

    def test_window_switch_and_prepare(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QEventLoop,QTimer
        from app import Window
        qt=QApplication.instance() or QApplication([])
        with patch.object(Window,'check_updates'),patch('bridge_job.dispatch') as dispatch:
            w=Window()
            try:
                w.show()
                w.das_month.setCurrentText('11')
                w.das_year.setValue(2026)
                w.add_das_row('CNPJ: '+ID+'\nCompetência: '+PERIOD+'\nReceita Domínio: 1\nDAS Domínio: 2\nDiferença DAS: -1\nDAS calculado: 1','Exemplo')
                w.das_year.setValue(2027)
                self.assertFalse(w.das_rows)
                result=dict(env='Produção',complete=True,cnpj=ID,month=11,year=2027,
                            counts={'A CONFERIR':0},rows=[],totals={'NORMAL':0})
                with patch('das_report.read_pdf',return_value=das_report.parse(SN,preview=True)):
                    report=w.audit_das_file('test.pdf',None,[result],set(),(2027,11),None)
                self.assertIn('Diferença receita: -1000',report)
                self.assertNotIn('DAS calculado:',report)
                w.add_das_row(report,'Exemplo')
                self.assertEqual(w.das_rows[0][1],'Bloqueado')
                w.das_year.setValue(2026)
                self.assertEqual(w.das_rows[0][1],'Divergência')
                panel=w.monthly
                panel.month.setCurrentText('11')
                panel.year.setValue(2026)
                w.navigate(13)
                loop=QEventLoop()
                panel.timer.timeout.connect(lambda:loop.quit() if not panel.timer.isActive() else None)
                QTimer.singleShot(5000,loop.quit)
                loop.exec()
                self.assertEqual(panel.table.rowCount(),1)
                panel.choice.setCurrentIndex(panel.choice.findData('docs'))
                self.assertEqual(panel.visible(),[])
                panel.choice.setCurrentIndex(0)
                panel.table.selectRow(0)
                panel.prepare()
                self.assertEqual(w.batch_input.toPlainText(),ID)
                self.assertEqual(w.stack.currentIndex(),3)
                self.assertFalse(w.busy)
                w.issues.month.setCurrentText("11")
                w.issues.year.setValue(2026)
                w.issues.show_registry()
                loop2=QEventLoop()
                w.issues.timer.timeout.connect(lambda:loop2.quit() if not w.issues.timer.isActive() else None)
                QTimer.singleShot(5000,loop2.quit)
                loop2.exec()
                self.assertEqual(w.issues.loaded,PERIOD)
                self.assertTrue(any(f.cnpj==ID for f in w.issues.rows))
                dispatch.assert_not_called()
            finally:
                w.close()
                w.deleteLater()
                qt.processEvents()

    def test_simulator_has_no_dispatch(self):
        from PySide6.QtWidgets import QApplication
        from practice import Practice
        qt=QApplication.instance() or QApplication([])
        with patch('bridge_job.dispatch') as dispatch,patch('bridge_control.request') as request:
            panel=Practice(None)
            path=Path(panel.tmp.name)
            panel.step()
            self.assertEqual(len(list(path.glob('*.pdf'))),1)
            self.assertIn('Recibo',next(path.glob('*.pdf')).name)
            for _ in range(4):panel.step()
            self.assertEqual(len(list(path.glob('*.pdf'))),4)
            self.assertEqual(panel.table.item(1,4).text(),'Bloqueada')
            dispatch.assert_not_called()
            request.assert_not_called()
            panel.reject()
            self.assertFalse(path.exists())
            panel.deleteLater()
            qt.processEvents()

    def test_close_cancels_startup_update(self):
        from PySide6.QtWidgets import QApplication
        from app import Window
        qt=QApplication.instance() or QApplication([])
        with patch.object(Window,'check_updates') as check:
            w=Window()
            timer=w.startup_update_timer
            self.assertIs(timer.parent(),w)
            self.assertTrue(timer.isActive() and timer.isSingleShot())
            self.assertTrue(w.close())
            self.assertFalse(timer.isActive())
            w.deleteLater()
            qt.processEvents()
            check.assert_not_called()

    def test_close_only_stops_monitor_and_batch_on_accept(self):
        from PySide6.QtWidgets import QApplication,QMessageBox
        from PySide6.QtTest import QTest
        from app import Window
        qt=QApplication.instance() or QApplication([])
        with patch.object(Window,'check_updates'),patch.object(QMessageBox,'information'):
            w=Window()
            try:
                w.show()
                w.busy=True
                self.assertFalse(w.close())
                self.assertTrue(w.sync_timer.isActive())
                self.assertTrue(w.bridge_timer.isActive())
                w.busy=False
                w.next_company_timer.start(20)
                w.sync_timer.start(20)
                self.assertTrue(w.close())
                self.assertIsNotNone(w.history_reader)
                self.assertFalse(w.history_reader.is_alive())
                for t in (w.timer,w.pilot_timer,w.next_company_timer,w.bridge_timer,w.sync_timer,
                          w.das_timer,w.daily_timer,w.refresh_timer,w.results_timer,w.startup_update_timer,
                          w.pgdas_clock_timer):
                    self.assertFalse(t.isActive())
                with patch('bridge_monitor.annotations') as sync, patch('bridge_job.active') as active:
                    QTest.qWait(80)
                    sync.assert_not_called()
                    active.assert_not_called()
            finally:
                w.busy=False
                w.close()
                w.deleteLater()
                qt.processEvents()

    def test_desktop_restart_rechecks_saved_queue(self):
        from PySide6.QtWidgets import QApplication,QMessageBox,QPushButton
        from app import Window
        from test_bridge_job import JobTests
        from core import valid_cnpj
        qt=QApplication.instance() or QApplication([])
        def open_window():
            w=Window()
            w.das_year.setValue(2026)
            w.das_month.setCurrentText('11')
            w.audit_root=str(self.root)
            for cnpj in ids:
                report=JobTests().report().replace('12345678000199',cnpj)
                w.add_das_row(report,'Demo '+cnpj)
            w.navigate(7)
            return w
        def click(w,title):
            btn=next(b for b in w.stack.widget(7).findChildren(QPushButton) if b.text()==title)
            self.assertTrue(btn.isEnabled(),title)
            btn.click()
        def close_window(w):
            self.assertTrue(w.close())
            self.assertFalse(any(t.isActive() for t in (w.pilot_timer,w.bridge_timer,w.sync_timer)))
            w.deleteLater()
            qt.processEvents()
        ids=[str(i).zfill(14) for i in range(1000,2000) if valid_cnpj(str(i).zfill(14))][:2]
        self.assertEqual(len(ids),2)
        with patch.object(Window,'check_updates'),patch('bridge_archive.destination'),patch.object(
                QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
            w=open_window()
            try:
                click(w,'Importar empresas disponíveis')
                click(w,'Transmitir lote')
                self.assertEqual(jobs.active()['cnpj'],ids[0])
                self.assertEqual(lot_store.snapshot()[0]['phase'],'review')
            finally:close_window(w)
            jobs.cancel()
            w=open_window()
            try:
                self.assertIsNone(jobs.active())
                click(w,'Retomar lote')
                job=jobs.active()
                self.assertEqual(job['cnpj'],ids[1])
                self.docs(job)
                self.assertTrue(jobs.progress(job['id'],'complete'))
                w.pilot_timer.timeout.emit()
                self.assertIsNone(jobs.active())
                self.assertEqual([r['phase'] for r in lot_store.snapshot()],['review','done'])
            finally:close_window(w)
