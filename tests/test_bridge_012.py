"""Offline integration tests for Bridge 0.12.0."""
import os, unittest, tempfile, time
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
import bridge_job as jobs
import bridge_monitor as journal
import lot_store
from test_bridge_capture import native
import test_bridge_job as fixtures

class BridgeStability(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=tmp.name,QT_QPA_PLATFORM='offscreen'))
        self.report=fixtures.JobTests().report()

    def pair(self,j):
        files={k:self.base/(k+'.pdf') for k in ('guide','receipt')}
        for k,p in files.items():p.write_bytes(b'%PDF-'+k.encode())
        journal.record_documents(j,files)
        return files

    def test_run_confirmation_and_cleanup(self):
        import pgdas_history as ledger
        j=jobs.dispatch(self.report)
        token=j['id']
        clear=dict(action='clear-pgdas',scope='all',confirm=True)
        self.assertIn('error',native.handle(clear))
        self.assertTrue(native.handle(dict(action='job-progress',id=token,stage='allocation',
                                           payroll=['1250.00',None]))['ok'])
        jobs.progress(token,'retry')
        jobs.progress(token,'retry')
        jobs.progress(token,'summary',j['das'],company='Empresa Exemplo')
        self.assertTrue(jobs.reserve(token,j['das']))
        self.assertFalse(jobs.progress(token,'skipped'))
        self.assertFalse(jobs.progress(token,'retry'))
        self.assertTrue(jobs.progress(token,'sent',sent=time.time()*1000))
        row=ledger.snapshot()[0]
        self.assertEqual(row[0],'Empresa Exemplo')
        self.assertNotEqual(row[4],'—')
        self.assertEqual(row[5:9],['—','—','Pendente',2])
        self.assertIn('1250,00',row[-1])
        self.assertTrue(jobs.progress(token,'confirmed'))
        self.assertFalse(jobs.progress(token,'complete'))
        self.assertNotEqual(ledger.snapshot()[0][5],'—')
        self.assertEqual(ledger.snapshot()[0][6],'—')
        pair=self.pair(j)
        self.assertTrue(jobs.progress(token,'complete'))
        jobs.cancel()
        self.assertEqual(native.handle({'action':'monitor'})['runs'][0][7],'Sucesso')
        journal.event('Externo','','outro')
        journal.annotate('12345678000199|11/2026','Preservar','Automática')
        with self.assertRaises(ValueError):native.handle(dict(clear,confirm=False))
        self.assertEqual(len(ledger.export()['runs']),1)
        ledger.clear('events')
        self.assertEqual(len(journal.events()),1)
        self.assertEqual(len(ledger.snapshot()),1)
        self.assertTrue(native.handle(clear)['ok'])
        self.assertTrue(jobs.lock_path(j).is_file())
        self.assertTrue(pair['receipt'].is_file())
        self.assertTrue(journal.annotations())
        self.assertFalse(journal.documents())
        self.assertFalse(ledger.snapshot())
        self.assertFalse(jobs.progress(token,'complete'))

    def test_skip_race_and_late_messages(self):
        import pgdas_history as ledger
        from concurrent.futures import ThreadPoolExecutor
        j=jobs.dispatch(self.report)
        jobs.progress(j['id'],'summary',j['das'])
        with ThreadPoolExecutor(2) as pool:
            skip=pool.submit(jobs.progress,j['id'],'skipped')
            reserve=pool.submit(jobs.reserve,j['id'],j['das'])
        self.assertNotEqual(skip.result(),reserve.result())
        self.assertEqual(jobs.lock_path(j).exists(),reserve.result())
        if skip.result():self.assertEqual(ledger.snapshot()[0][7],'Pulado')
        jobs.cancel()
        self.assertFalse(jobs.progress(j['id'],'received'))

    def test_scan_real_pdfs(self):
        from reportlab.pdfgen.canvas import Canvas
        from test_pgdas_documents import C,RECEIPT,GUIDE
        from bridge_archive import scan_period
        folder=self.base/'7 - Exemplo'/'2026'/'11-2026'
        folder.mkdir(parents=True)
        def put(prefix,text):
            canvas=Canvas(str(folder/(prefix+' Exemplo 11-26.pdf')))
            for i,line in enumerate(text.splitlines()):canvas.drawString(15,800-i*20,line)
            canvas.save()
        def scan():
            return next(scan_period([C],self.base,{C['cnpj']:'7 - Exemplo'}))[4:]
        put('RECIBO PGDAS',RECEIPT)
        self.assertEqual(scan(),['Válido','Ausente','Revisar'])
        put('GUIA DAS',GUIDE.replace('0001-99','0001-98'))
        self.assertIn('divergente',scan()[1])
        put('GUIA DAS',GUIDE)
        self.assertEqual(scan(),['Válido','Válido','Documentação completa'])
        self.assertFalse(journal.documents())
        self.assertFalse(jobs.lock_path(C).exists())

    def test_replacement_blocks_completion(self):
        j=jobs.dispatch(self.report)
        files=self.pair(j)
        files['guide'].write_bytes(b'%PDF-another')
        self.assertFalse(jobs.progress(j['id'],'complete'))
        self.assertIsNone(journal.document_path(j['id'],'guide'))

    def test_cancel_late_messages(self):
        j=jobs.dispatch(self.report)
        jobs.progress(j['id'],'summary',j['das'])
        self.assertTrue(jobs.reserve(j['id'],j['das']))
        self.assertTrue(jobs.progress(j['id'],'cancelled'))
        self.assertFalse(jobs.progress(j['id'],'documents'))
        self.assertTrue(jobs.lock_path(j).exists())
        jobs.cancel()
        p=self.base/'test.pdf'
        p.write_bytes(b'%PDF-test')
        self.assertFalse(native.handle(dict(action='download',path=str(p),id=j['id']))['ok'])
        self.assertFalse(journal.pending())

    def test_recovery_reconciles_the_original_lot(self):
        c=jobs.eligible(self.report)
        lot_store.create([((c['cnpj'],c['period']),c['fingerprint'])],self.base)
        original=jobs.dispatch(self.report,before_publish=lot_store.claim)
        jobs.progress(original['id'],'summary',original['das'])
        self.assertTrue(jobs.reserve(original['id'],original['das']))
        jobs.cancel()
        j=jobs.documents_only(c,'Exemplo')
        self.pair(j)
        self.assertFalse(journal.reconcile_recovery(dict(j,fingerprint='x')))
        self.assertTrue(jobs.progress(j['id'],'complete'))
        self.assertEqual(lot_store.reconcile(),[])
        self.assertTrue(jobs.lock_path(c).exists())

    def test_stale_desktop_blocks_reservation(self):
        j=jobs.dispatch(self.report,desktop_required=True)
        jobs.progress(j['id'],'summary',j['das'])
        old=time.time()-60
        os.utime(jobs.root()/('live-'+j['id']),(old,old))
        self.assertFalse(jobs.reserve(j['id'],j['das']))
        self.assertNotIn('job',native.handle(dict(action='job-poll',protocol=12)))
        jobs.heartbeat(j)
        live=jobs.root()/('live-'+j['id'])
        future=time.time()+1
        os.utime(live,(future,future))
        self.assertTrue(jobs.desktop_ready(j))
        self.assertEqual(native.handle(dict(action='job-poll',protocol=12))['job']['id'],j['id'])
        self.assertFalse(native.handle(dict(action='reserve',id=j['id'],total=j['das']))['ok'])

    def test_visible_annotations_only(self):
        with closing(journal.connect()) as db,db:
            db.executemany('INSERT INTO annotations VALUES(?,?,?)',[(str(i).zfill(32),'Revisão'*12,'Pendente') for i in range(7500)])
        self.assertEqual(native.handle(dict(action='monitor'))['annotations'],{})

    def test_close_with_active_job(self):
        from app import Window,QApplication,QMessageBox
        qt=QApplication.instance() or QApplication([])
        with patch.object(Window,'check_updates'),patch('slate_ui.refresh'),patch.object(QMessageBox,'question') as confirm:
            w=Window()
            j=jobs.dispatch(self.report)
            confirm.return_value=QMessageBox.StandardButton.No
            self.assertFalse(w.close())
            self.assertEqual(jobs.active()['id'],j['id'])
            confirm.return_value=QMessageBox.StandardButton.Yes
            self.assertTrue(w.close())
            self.assertIsNone(jobs.active())
            self.assertFalse(w.bridge_timer.isActive())
            w.deleteLater()
            qt.processEvents()
