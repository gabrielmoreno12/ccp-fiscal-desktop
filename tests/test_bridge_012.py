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
        self.assertTrue(jobs.desktop_ready(j))
        poll=native.handle(dict(action='job-poll',protocol=12))
        self.assertEqual(poll['job']['id'],j['id'])
        self.assertFalse(native.handle(dict(action='reserve',id=j['id'],total=j['das']))['ok'])
        future=time.time()+1
        os.utime(jobs.root()/('live-'+j['id']),(future,future))
        self.assertTrue(jobs.desktop_ready(j))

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
