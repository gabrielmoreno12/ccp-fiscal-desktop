"""PGDAS-D transmission stopwatch: monotonic clock, exact PDF stop, Qt cleanup."""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pgdas_timer import (
    TransmissionSession,
    TransmissionTimer,
    company_pdfs_saved,
    format_elapsed,
    should_stop_after_company,
)


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FormatTests(unittest.TestCase):
    def test_mm_ss_under_one_hour(self):
        self.assertEqual(format_elapsed(0), '00:00')
        self.assertEqual(format_elapsed(59), '00:59')
        self.assertEqual(format_elapsed(60), '01:00')
        self.assertEqual(format_elapsed(3599), '59:59')

    def test_hh_mm_ss_from_one_hour(self):
        self.assertEqual(format_elapsed(3600), '01:00:00')
        self.assertEqual(format_elapsed(3661), '01:01:01')

    def test_negative_elapsed_is_clamped(self):
        self.assertEqual(format_elapsed(-12), '00:00')


class LifecycleTests(unittest.TestCase):
    def test_start_tick_stop_uses_injected_monotonic_clock(self):
        clock = FakeClock()
        timer = TransmissionTimer(clock=clock)
        self.assertEqual(timer.display(), '00:00')
        self.assertTrue(timer.start())
        self.assertEqual(timer.display(), '00:00')
        clock.advance(12)
        self.assertEqual(timer.display(), '00:12')
        clock.advance(50)
        self.assertEqual(timer.display(), '01:02')
        self.assertEqual(timer.stop(), '01:02')
        clock.advance(30)
        self.assertEqual(timer.display(), '01:02')
        self.assertFalse(timer.running)

    def test_restart_resets_and_duplicate_start_is_ignored(self):
        clock = FakeClock()
        timer = TransmissionTimer(clock=clock)
        timer.start()
        clock.advance(9)
        self.assertFalse(timer.start())
        self.assertEqual(timer.display(), '00:09')
        timer.stop()
        clock.advance(5)
        self.assertTrue(timer.start())
        self.assertEqual(timer.display(), '00:00')
        clock.advance(3)
        self.assertEqual(timer.display(), '00:03')

    def test_clock_going_backwards_never_yields_negative_elapsed(self):
        clock = FakeClock(50)
        timer = TransmissionTimer(clock=clock)
        timer.start()
        clock.now = 40
        self.assertEqual(timer.elapsed(), 0.0)
        self.assertEqual(timer.display(), '00:00')


class ExactStopTests(unittest.TestCase):
    def test_pair_required_before_company_is_saved(self):
        self.assertFalse(company_pdfs_saved(set()))
        self.assertFalse(company_pdfs_saved({'receipt'}))
        self.assertFalse(company_pdfs_saved({'guide'}))
        self.assertTrue(company_pdfs_saved({'receipt', 'guide'}))

    def test_timer_stays_running_until_last_pdf_of_last_company(self):
        clock = FakeClock()
        session = TransmissionSession(TransmissionTimer(clock=clock))
        session.started()
        clock.advance(4)
        self.assertFalse(session.company_archived({'receipt'}, remaining_companies=1))
        self.assertTrue(session.timer.running)
        self.assertFalse(session.company_archived({'receipt', 'guide'}, remaining_companies=1))
        self.assertTrue(session.timer.running)
        self.assertEqual(session.timer.display(), '00:04')
        clock.advance(8)
        self.assertFalse(session.company_archived({'guide'}, remaining_companies=0))
        self.assertTrue(session.timer.running)
        self.assertTrue(session.company_archived({'receipt', 'guide'}, remaining_companies=0))
        self.assertFalse(session.timer.running)
        self.assertEqual(session.timer.display(), '00:12')

    def test_should_stop_only_after_last_company_pair(self):
        self.assertFalse(should_stop_after_company(pdfs_saved=False, remaining_companies=0))
        self.assertFalse(should_stop_after_company(pdfs_saved=True, remaining_companies=2))
        self.assertTrue(should_stop_after_company(pdfs_saved=True, remaining_companies=0))

    def test_cancel_and_error_stop_cleanly(self):
        clock = FakeClock()
        session = TransmissionSession(TransmissionTimer(clock=clock))
        session.started()
        clock.advance(7)
        self.assertEqual(session.terminated(), '00:07')
        self.assertFalse(session.timer.running)
        self.assertFalse(session.active)
        clock.advance(4)
        self.assertEqual(session.timer.display(), '00:07')
        session.started()
        clock.advance(2)
        self.assertEqual(session.terminated(), '00:02')
        self.assertFalse(session.timer.running)


class QtClockTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=tmp.name, QT_QPA_PLATFORM='offscreen'))
        from PySide6.QtWidgets import QApplication
        from app import Window
        self.qt = QApplication.instance() or QApplication([])
        self.enterContext(patch.object(Window, 'check_updates'))
        self.enterContext(patch('slate_ui.refresh'))
        self.enterContext(patch('pgdas_ui.ring'))
        self.w = Window()
        self.w.show()
        self.qt.processEvents()
        self.clock = FakeClock()
        self.w.pgdas_clock.timer._clock = self.clock

    def tearDown(self):
        self.w.busy = False
        if self.w.isVisible() or self.w.pgdas_clock.timer.running:
            self.w.close()
        self.assertFalse(self.w.pgdas_clock_timer.isActive())
        self.w.deleteLater()
        from PySide6.QtCore import QEvent
        self.qt.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.qt.processEvents()

    def test_label_is_visible_on_pgdas_page(self):
        self.w.navigate(7)
        self.qt.processEvents()
        self.assertEqual(self.w.pgdas_clock_label.text(), '00:00')
        self.assertTrue(self.w.pgdas_clock_label.isVisible())
        self.assertFalse(self.w.pgdas_clock_timer.isActive())

    def test_tick_updates_only_label_text(self):
        self.w.start_pgdas_clock()
        sheet = self.w.pgdas_clock_label.styleSheet()
        self.clock.advance(65)
        self.w.pgdas_clock_timer.timeout.emit()
        self.assertEqual(self.w.pgdas_clock_label.text(), '01:05')
        self.assertEqual(self.w.pgdas_clock_label.styleSheet(), sheet)
        self.w.stop_pgdas_clock()
        self.assertFalse(self.w.pgdas_clock_timer.isActive())
        self.assertEqual(self.w.pgdas_clock_label.text(), '01:05')

    def test_restart_resets_label_and_ignores_duplicate_start(self):
        self.w.start_pgdas_clock()
        origin = self.w.pgdas_clock.timer._origin
        self.clock.advance(11)
        self.w.start_pgdas_clock()
        self.assertEqual(self.w.pgdas_clock.timer._origin, origin)
        self.w.pgdas_clock_timer.timeout.emit()
        self.assertEqual(self.w.pgdas_clock_label.text(), '00:11')
        self.w.stop_pgdas_clock()
        self.w.start_pgdas_clock()
        self.assertEqual(self.w.pgdas_clock_label.text(), '00:00')
        self.assertTrue(self.w.pgdas_clock_timer.isActive())

    def test_background_stop_is_marshaled_to_qt_thread(self):
        self.w.start_pgdas_clock()
        self.clock.advance(6)
        worker = threading.Thread(target=self.w.stop_pgdas_clock)
        worker.start()
        worker.join(2)
        self.qt.processEvents()
        self.assertFalse(self.w.pgdas_clock.timer.running)
        self.assertFalse(self.w.pgdas_clock_timer.isActive())
        self.assertEqual(self.w.pgdas_clock_label.text(), '00:06')

    def empty_report(self, **changes):
        from decimal import Decimal
        from das_tax import TAXES
        zero = Decimal('0.00')
        amounts = dict.fromkeys(TAXES, zero)
        data = dict(cnpj='12345678000195', year=2026, month=11, revenue=zero,
                    rbt12=Decimal('81000'), due=zero,
                    calculation=dict(band=None, effective=None, total=zero,
                                     amounts=amounts, reported=amounts, differences=amounts))
        notes = dict(cnpj=data['cnpj'], year=2026, month=11, env='Produção', complete=True,
                     totals={'NORMAL':zero}, counts={'NORMAL':0,'A CONFERIR':0}, rows=[])
        notes.update(changes)
        with patch('das_report.read_pdf', return_value=data):
            return self.w.audit_das_file('sn.pdf', None, [notes], set(), (2026,11), data['cnpj'])

    def test_zero_available_and_receipt_completes_lot(self):
        import bridge_job as jobs
        import bridge_monitor as journal
        import document_library
        import lot_store
        report = self.empty_report()
        self.w.add_das_row(report,'Teste')
        self.assertEqual(self.w.das_rows[-1][1],jobs.AVAILABLE,self.w.das_rows[-1][0])
        c = jobs.eligible(report)
        lot_store.create([((c['cnpj'],c['period']),c['fingerprint'])],self.base)
        job = jobs.dispatch(report,before_publish=lot_store.claim)
        self.assertTrue(job['noMovement'])
        self.assertTrue(jobs.progress(job['id'],'summary','0.00'))
        self.assertFalse(jobs.reserve(job['id'],'0.01'))
        self.assertTrue(jobs.reserve(job['id'],'0.00'))
        self.assertFalse(jobs.reserve(job['id'],'0.00'))
        self.w.start_pgdas_clock()
        self.assertFalse(jobs.progress(job['id'],'complete'))
        path = self.base/'recibo.pdf'
        path.write_bytes(b'%PDF-1.4 receipt')
        journal.record_document(job,'receipt',path)
        self.assertTrue(jobs.progress(job['id'],'complete'))
        lot_store.reconcile()
        self.assertEqual(lot_store.snapshot(),[])
        self.assertTrue(document_library.load()[0].complete)
        self.w.pilot_timer.timeout.emit()
        self.assertFalse(self.w.pgdas_clock.timer.running)
        self.assertIsNone(jobs.active())
        with self.assertRaises(ValueError):
            jobs.eligible(report)
        recovered = jobs.documents_only(c,'Teste')
        self.assertTrue(recovered['noMovement'])
        self.assertEqual(journal.required_documents(recovered),{'receipt'})
        jobs.cancel()

    def test_no_movement_requires_complete_matching_notes(self):
        import bridge_job as jobs
        for changes in [dict(complete=False),dict(month=10),dict(cnpj='00000000001082'),
                        dict(failures=1),dict(counts={'NORMAL':0,'A CONFERIR':1}),
                        dict(totals={'NORMAL':1}),dict(env='Homologação')]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                jobs.eligible(self.empty_report(**changes))
        with patch('das_sat.read_cache',return_value={'missing':False,'sales':100}):
            with self.assertRaises(ValueError):
                jobs.eligible(self.empty_report())

    def test_zero_receipt_archive_recovery_and_zip(self):
        from test_pgdas_documents import RECEIPT
        from bridge_archive import archive, recover_documents
        import bridge_job as jobs
        import document_library as library
        import zipfile
        from reportlab.pdfgen.canvas import Canvas
        c = jobs.eligible(self.empty_report())
        folders = {c['cnpj']:'7 - Teste'}
        folder = self.base/'7 - Teste'/'2026'/'11-2026'
        folder.mkdir(parents=True)
        receipt = RECEIPT.replace('0001-99','0001-95').replace('8.400,00','0,00').replace('504,00','0,00')
        path = self.base/'in.pdf'
        canvas = Canvas(str(path))
        for i,line in enumerate(receipt.splitlines()):
            canvas.drawString(20, 780-i*20, line)
        canvas.save()
        with self.assertRaises(ValueError):
            archive(path,c,self.base,folders,parsed=(path.read_bytes(),receipt.replace('0,00','1,00',1)))
        kind, _, target = archive(path,c,self.base,folders)
        self.assertEqual(kind,'receipt')
        self.assertTrue(target.parent.samefile(folder))
        from bridge_archive import scan_period
        self.assertEqual(next(scan_period([c],self.base,folders))[4:],['Válido','Dispensada','Documentação completa'])
        self.assertTrue(recover_documents(c,self.base,folders))
        package = library.load()
        self.assertTrue(package[0].complete)
        self.assertEqual(library.filtered(package,status='guide'),[])
        dest = self.base/'pacote.zip'
        library.bundle(dest,package)
        with zipfile.ZipFile(dest) as z:
            self.assertEqual(sum(name.endswith('.pdf') for name in z.namelist()),1)
            self.assertIn('RECIBO PGDAS',z.namelist()[0])

    def _complete_job(self, job):
        import bridge_job as jobs
        import bridge_monitor as journal
        files = {}
        for kind in ('receipt', 'guide'):
            path = self.base / f'{kind}-{job["id"]}.pdf'
            path.write_bytes(b'%PDF-1.4 ' + kind.encode())
            files[kind] = path
        journal.record_documents(job, files)
        self.assertTrue(jobs.progress(job['id'], 'complete'))
        return files

    def test_ui_stays_running_until_last_pdf_then_stops(self):
        import bridge_job as jobs
        import bridge_monitor as journal
        from test_bridge_job import JobTests
        report = JobTests().report()
        job = jobs.dispatch(report)
        self.w.start_pgdas_clock()
        receipt = self.base / 'receipt.pdf'
        receipt.write_bytes(b'%PDF-1.4 receipt')
        journal.record_document(job, 'receipt', receipt)
        self.w.pilot_timer.timeout.emit()
        self.assertTrue(self.w.pgdas_clock.timer.running)
        self.assertTrue(self.w.pgdas_clock_timer.isActive())
        self.assertFalse(jobs.progress(job['id'], 'complete'))
        self.clock.advance(5)
        guide = self.base / 'guide.pdf'
        guide.write_bytes(b'%PDF-1.4 guide')
        journal.record_document(job, 'guide', guide)
        self.assertTrue(jobs.progress(job['id'], 'complete'))
        self.w.pilot_timer.timeout.emit()
        self.assertFalse(self.w.pgdas_clock.timer.running)
        self.assertFalse(self.w.pgdas_clock_timer.isActive())
        self.assertEqual(self.w.pgdas_clock_label.text(), '00:05')
        self.assertIsNone(jobs.active())

    def test_ui_cancel_and_error_stop_the_clock(self):
        import bridge_job as jobs
        from PySide6.QtWidgets import QPushButton
        from test_bridge_job import JobTests
        report = JobTests().report()
        jobs.dispatch(report)
        self.w.start_pgdas_clock()
        self.clock.advance(3)
        stop = next(b for b in self.w.stack.widget(7).findChildren(QPushButton) if b.text() == 'Encerrar processo')
        self.w.pilot_timer.timeout.emit()
        self.assertTrue(stop.isEnabled())
        stop.click()
        self.assertFalse(self.w.pgdas_clock.timer.running)
        self.assertFalse(self.w.pgdas_clock_timer.isActive())
        self.assertEqual(self.w.pgdas_clock_label.text(), '00:03')
        jobs.dispatch(report.replace('11/2026', '10/2026'))
        self.w.start_pgdas_clock()
        self.clock.advance(4)
        jobs.progress(jobs.active()['id'], 'blocked')
        self.w.pilot_timer.timeout.emit()
        self.assertTrue(self.w.pgdas_clock.timer.running)
        stop.click()
        self.assertFalse(self.w.pgdas_clock.timer.running)
        self.assertEqual(self.w.pgdas_clock_label.text(), '00:04')

    def test_manual_commerce_approval_dialog(self):
        import bridge_job as jobs
        import registry
        import das_report
        from test_manual_sn import SN,CNPJ
        from PySide6.QtWidgets import QCheckBox,QPushButton,QMessageBox,QDialog
        registry.save(self.w.registry_path,[registry.entry('7','Teste',CNPJ,manual_sn='sim')])
        self.w.das_year.setValue(2026)
        self.w.das_month.setCurrentText('11')
        self.w.navigate(6)
        with patch('das_report.read_pdf',return_value=das_report.parse(SN)):
            report=self.w.audit_das_file('sn.pdf',None,[],set(),(2026,11),CNPJ)
        self.w.add_das_row(report,'Teste')
        self.assertEqual(self.w.das_rows[0][1],'Pendente')
        def approve(dialog):
            ok=next(b for b in dialog.findChildren(QPushButton) if b.text()=='Aprovar competência')
            self.assertFalse(ok.isEnabled())
            dialog.findChild(QCheckBox).click()
            self.assertTrue(ok.isEnabled())
            ok.click()
            return dialog.result()
        self.w.das_table.selectRow(0)
        with patch.object(QDialog,'exec',approve),patch.object(QMessageBox,'warning') as warning:
            self.w.review_manual_sn()
            warning.assert_not_called()
        self.assertEqual(self.w.das_rows[0][1],jobs.AVAILABLE)
        self.w.navigate(7)
        next(b for b in self.w.stack.widget(7).findChildren(QPushButton) if b.text()=='Importar empresas disponíveis').click()
        self.assertTrue(jobs.eligible(self.w.das_rows[0][0])['manualSN'])

    def test_edit_revenue_dialog_with_notes_and_without_registration(self):
        import bridge_job as jobs
        import test_bridge_job
        from PySide6.QtWidgets import QCheckBox,QPushButton,QMessageBox,QDialog,QLineEdit
        from app import DAS_NUMBER
        self.w.das_year.setValue(2026)
        self.w.das_month.setCurrentText('11')
        self.w.navigate(6)
        report=test_bridge_job.JobTests().report().replace('12345678000199','12345678000195').replace('Receita NFS-e: 100','Receita NFS-e: 350').replace('Diferença receita: 0','Diferença receita: 250')
        self.w.add_das_row(report,'Teste')
        self.assertEqual(self.w.das_rows[0][1],'Divergência')
        def approve(dialog):
            ok=next(b for b in dialog.findChildren(QPushButton) if b.text()=='Salvar e aprovar receita')
            self.assertFalse(ok.isEnabled())
            dialog.findChild(QLineEdit).setText('2000,00')
            dialog.findChild(QCheckBox).click()
            self.assertTrue(ok.isEnabled())
            ok.click()
            return dialog.result()
        self.w.das_table.selectRow(0)
        with patch.object(QDialog,'exec',approve),patch.object(QMessageBox,'warning') as warning:
            next(b for b in self.w.stack.widget(6).findChildren(QPushButton) if b.text()=='Editar receita').click()
            warning.assert_not_called()
        adjusted,status=self.w.das_rows[0]
        self.assertEqual(status,jobs.AVAILABLE)
        self.assertEqual(self.w.das_table.item(0,2).data(DAS_NUMBER),'2000.00')
        self.assertEqual(self.w.das_table.item(0,5).data(DAS_NUMBER),'120.00')
        self.assertIn('Receita NFS-e: 350',adjusted)
        self.assertEqual(jobs.eligible(adjusted)['revenue'],__import__('decimal').Decimal(2000))
        def restore(dialog):
            next(b for b in dialog.findChildren(QPushButton) if b.text()=='Restaurar original').click()
            return dialog.result()
        self.w.das_table.selectRow(0)
        with patch.object(QDialog,'exec',restore),patch.object(QMessageBox,'warning') as warning:
            self.w.edit_das_revenue()
            warning.assert_not_called()
        self.assertEqual(self.w.das_rows[0],(report,'Divergência'))
        with self.assertRaises(ValueError):jobs.eligible(adjusted)

    def test_skip_first_then_finish(self):
        self._batch(skip=True)

    def test_batch_stops_only_after_last_company_pdfs(self):
        self._batch(skip=False)

    def _batch(self,skip):
        import bridge_job as jobs
        import lot_store
        from PySide6.QtWidgets import QMessageBox, QPushButton
        from core import valid_cnpj
        from test_bridge_job import JobTests
        ids = [str(i).zfill(14) for i in range(1000, 2000) if valid_cnpj(str(i).zfill(14))][:2]
        self.w.das_year.setValue(2026)
        self.w.das_month.setCurrentText('11')
        self.w.audit_root = str(self.base)
        extra = next(str(i).zfill(14) for i in range(2000,3000) if valid_cnpj(str(i).zfill(14)))
        for cnpj in (ids if skip else [ids[0], extra, ids[1]]):
            self.w.add_das_row(JobTests().report().replace('12345678000199', cnpj), 'Demo ' + cnpj)
        self.w.navigate(7)
        click = lambda title: next(b for b in self.w.stack.widget(7).findChildren(QPushButton) if b.text() == title).click()
        with patch('bridge_archive.destination'), patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
            click('Importar empresas disponíveis')
            if skip:
                click('Transmitir lote')
            else:
                from PySide6.QtCore import QItemSelectionModel
                table = self.w.pgdas_table
                for row in (0,2):
                    table.selectionModel().select(table.model().index(row,0),
                        QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
                click('Transmitir selecionadas')
            self.assertTrue(self.w.pgdas_clock.timer.running)
            first = jobs.active()
            self.assertEqual(first['cnpj'], ids[0])
            ring=self.enterContext(patch('pgdas_ui.ring'))
            self.enterContext(patch.object(self.w.pgdas_bell,'isChecked',return_value=True))
            if skip:
                self.assertTrue(jobs.progress(first['id'],'skipped'))
            else:self._complete_job(first)
            self.clock.advance(6)
            self.w.pilot_timer.timeout.emit()
            self.assertTrue(self.w.pgdas_clock.timer.running)
            self.assertTrue(self.w.lot_pending())
            self.w.next_company_timer.timeout.emit()
            second = jobs.active()
            self.assertIsNotNone(second)
            self.assertEqual(second['cnpj'], ids[1])
            self.assertEqual(ring.call_count,0 if skip else 1)
            if not skip:
                table = self.w.pgdas_table
                row = next(i for i in range(table.rowCount()) if table.item(i,1).text()==ids[0])
                self.assertEqual(table.item(row,5).text(), 'OK · Concluído')
                self.assertTrue(all(table.item(row,i).background().color().green() >
                                    table.item(row,i).background().color().red() for i in range(6)))
            self.assertFalse(jobs.progress(first['id'],'received'))
            self.assertTrue(self.w.pgdas_clock.timer.running)
            receipt = self.base / f'receipt-{second["id"]}.pdf'
            receipt.write_bytes(b'%PDF-1.4 receipt')
            import bridge_monitor as journal
            journal.record_document(second, 'receipt', receipt)
            self.w.pilot_timer.timeout.emit()
            self.assertTrue(self.w.pgdas_clock.timer.running)
            self.assertEqual(ring.call_count,0 if skip else 1)
            if not skip:
                table = self.w.pgdas_table
                row = next(i for i in range(table.rowCount()) if table.item(i,1).text()==ids[0])
                self.assertEqual(table.item(row,5).text(), 'OK · Concluído')
                self.assertTrue(all(table.item(row,i).background().color().green() >
                                    table.item(row,i).background().color().red() for i in range(6)))
            self._complete_job(second)
            self.clock.advance(4)
            self.w.pilot_timer.timeout.emit()
        self.assertFalse(self.w.pgdas_clock.timer.running)
        self.assertFalse(self.w.pgdas_clock_timer.isActive())
        self.assertEqual(ring.call_count,1 if skip else 2)
        self.assertTrue(self.w.pgdas_scan.isVisible())
        self.assertEqual(self.w.pgdas_clock_label.text(), '00:10')
        self.assertFalse(lot_store.snapshot())

    def test_close_stops_clock_timer(self):
        from PySide6.QtWidgets import QMessageBox
        import bridge_job as jobs
        from test_bridge_job import JobTests
        jobs.dispatch(JobTests().report())
        self.w.start_pgdas_clock()
        self.clock.advance(2)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
            self.assertTrue(self.w.close())
        self.assertFalse(self.w.pgdas_clock.timer.running)
        self.assertFalse(self.w.pgdas_clock_timer.isActive())
        self.assertEqual(self.w.pgdas_clock_label.text(), '00:02')
