"""Offline tests with simulated companies, local databases and mock I/O."""
from decimal import Decimal
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import fiscal_backup as backup
import invoice_queue as queries
import bridge_control
import bridge_monitor
import lot_store
import registry
from sat_storage import sat_database
from pgdas_assisted import History

A,B='00000000001082','00000000001163'


class Recovery(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env=patch.dict(os.environ,LOCALAPPDATA=temp.name,QT_QPA_PLATFORM='offscreen')
        env.start()
        self.addCleanup(env.stop)
        self.base=bridge_control.root().parent
        self.cfg=dict(env='Produção',year='2026',month='11',format='XML',out=str(self.base),
                      cert='exclude.pfx',password='exclude-this',folders={A:'1-A',B:'2-B'})
        self.plan=queries.plan(self.cfg,[A,B],'CCP')
        self.result=dict(cnpj=A,complete=True,env='Produção',month=11,year=2026,download=True)

    def test_checkpoint_and_destination(self):
        queries.save(self.base,self.plan)
        for key,val in [('cnpj',B),('month',12),('year',2027),('complete',False),('download',False),('env','Testes')]:
            with self.assertRaises(ValueError):queries.complete(self.base,self.plan,A,dict(self.result,**{key:val}))
            self.assertEqual(queries.read(self.base)['done'],[])
        with patch('invoice_queue.write',side_effect=OSError('disk full')):
            with self.assertRaises(OSError):queries.complete(self.base,self.plan,A,self.result)
        self.assertFalse(self.plan['done'])
        queries.complete(self.base,self.plan,A,self.result)
        saved=queries.read(self.base)
        self.assertNotIn('exclude',str(saved))
        self.assertEqual(queries.check(saved,self.cfg,'CCP'),[B])
        for key,val in [('out','other'),('folders',{B:'2-other'}),('env','Testes')]:
            with self.assertRaises(ValueError):queries.check(saved,dict(self.cfg,**{key:val}),'CCP')
        with self.assertRaises(ValueError):queries.check(saved,self.cfg,'WILSON')

    def test_repeated_or_foreign_checkpoint_does_not_poison_queue(self):
        queries.complete(self.base,self.plan,A,self.result)
        before=(self.base/queries.FILE).read_bytes()
        for cnpj in [A,'00000000001244']:
            with self.assertRaises(ValueError):
                queries.complete(self.base,self.plan,cnpj,dict(self.result,cnpj=cnpj))
            self.assertEqual((self.base/queries.FILE).read_bytes(),before)
            self.assertEqual(self.plan,queries.read(self.base))
            self.assertEqual(queries.pending(self.plan),[B])

    def test_no_commands_or_secrets_and_corrupt_copy(self):
        bridge_control.write(self.base/'configuracoes.json',self.cfg)
        bridge_control.write(bridge_control.root()/'job.json',{'password':'exclude'})
        (self.base/'exclude.pfx').write_bytes(b'exclude')
        p=self.base/'empresas.json'
        registry.save(p,[registry.entry('1','Teste',A)])
        copy=backup.snapshot(self.base)
        self.assertFalse(any(b'exclude' in f.read_bytes() for f in copy.iterdir()))
        registry.save(p,[])
        previous=backup.restore(self.base,copy,p.name)
        self.assertEqual(registry.load(previous/p.name),[])
        self.assertEqual(registry.load(p)[0]['cnpj'],A)
        (copy/p.name).write_text('[]')
        with self.assertRaises(ValueError):backup.restore(self.base,copy,p.name)
        self.assertEqual(registry.load(p)[0]['cnpj'],A)

    def test_restore_damaged_registry(self):
        p=self.base/'empresas.json'
        registry.save(p,[registry.entry('1','Demo',A)])
        original=backup.snapshot(self.base)
        p.write_bytes(b'{')
        backup.restore(self.base,original,p.name)
        self.assertEqual(registry.load(p)[0]['cnpj'],A)
        broken,=(backup.folder(self.base)/'Recuperacao').glob('*')
        self.assertEqual(broken.read_bytes(),b'{')

    def test_restore_never_displaces_pending_queries(self):
        queries.save(self.base,self.plan)
        previous=backup.snapshot(self.base)
        queries.complete(self.base,self.plan,A,self.result)
        with self.assertRaises(ValueError):backup.restore(self.base,previous,queries.FILE)
        self.assertEqual(queries.pending(queries.read(self.base)),[B])

    def test_backup_honors_guards_and_existing_queue(self):
        keys=[((A,'11/2026'),'a'*64),((B,'11/2026'),'b'*64)]
        lot_store.create(keys,self.base)
        f=bridge_control.root()/f'envio-{A}-11-2026.json'
        bridge_control.write(f,dict(id='old'))
        bridge_monitor.annotate(A+'|11/2026','antigo','Em revisão')
        copy=backup.snapshot(self.base)
        bridge_monitor.annotate(A+'|11/2026','atual','Bloqueado')
        bridge_control.write(f,dict(id='new'))
        backup.restore(self.base,copy,backup.MONITOR)
        self.assertEqual(json.loads(f.read_text())['id'],'new')
        self.assertEqual(bridge_monitor.annotations()[A+'|11/2026']['state'],'Bloqueado')
        self.assertEqual(lot_store.snapshot()[0]['phase'],'waiting')
        lot_store.discard()
        f.unlink()
        backup.restore(self.base,copy,backup.MONITOR)
        self.assertEqual(json.loads(f.read_text())['id'],'old')
        self.assertEqual([x['phase'] for x in lot_store.snapshot()],['review','review'])
        with self.assertRaises(ValueError):lot_store.remaining(lot_store.snapshot(),[],self.base)

    def test_wal_and_newer_sat(self):
        def insert(db,n):
            db.execute('INSERT INTO docs VALUES (?,?,?)',(A,n,b'test'))
            db.commit()
        with sat_database(self.base) as db:
            insert(db,1)
            copy=backup.snapshot(self.base)
            db.execute('DELETE FROM docs')
            insert(db,2)
        backup.restore(self.base,copy,backup.SAT)
        with sat_database(self.base) as db:
            self.assertEqual(db.execute('SELECT nsu FROM docs ORDER BY nsu').fetchall(),[(1,),(2,)])

    def test_assisted_preserves_confirmation(self):
        h=History(self.base/backup.ASSISTED)
        c=dict(cnpj=A,period='11/2026',fingerprint='f',das=Decimal('10'))
        h.save(c,c['das'],True)
        copy=backup.snapshot(self.base)
        (self.base/backup.ASSISTED).unlink()
        h=History(self.base/backup.ASSISTED)
        h.save(c,c['das'],False)
        backup.restore(self.base,copy,backup.ASSISTED)
        self.assertEqual(h.get(c)[2],1)

    def test_daily_replaces_corruption_and_caches_only_unchanged(self):
        cache={}
        damaged=backup.snapshot(self.base,'diario')
        backup.daily(self.base,cache)
        with patch.object(backup,'verify',side_effect=AssertionError):
            backup.daily(self.base,cache)
        (damaged/backup.LEDGER).write_bytes(b'invalid')
        backup.daily(self.base,cache)
        created,=set(damaged.parent.glob('diario-*'))-{damaged}
        self.assertIn(backup.LEDGER,backup.verify(created))
        self.assertTrue(damaged.exists())
        (created/backup.MANIFEST).write_text('null')
        backup.daily(self.base,cache)
        newest,=set(damaged.parent.glob('diario-*'))-{damaged,created}
        self.assertIn(backup.LEDGER,backup.verify(newest))

    def test_no_unverified_database_sidecars(self):
        bridge_monitor.event('sample')
        copy=backup.snapshot(self.base)
        for ext in ('-wal','-shm','-journal'):
            sidecar=copy/(backup.MONITOR+ext)
            sidecar.write_bytes(b'example')
            with self.assertRaises(ValueError):
                backup.verify(copy)
            sidecar.unlink()
        self.assertIn(backup.MONITOR,backup.verify(copy))

    def test_daily_and_retention(self):
        normal=backup.snapshot(self.base)
        for i in range(8):
            backup.snapshot(self.base).rename(normal.parent/f'diario-2026010{i+1}-120000-aaaaaaaa')
        backup.daily(self.base)
        backup.daily(self.base)
        self.assertEqual(len(list(normal.parent.glob('diario-*'))),7)
        self.assertTrue(normal.exists())

    def test_resume_only_pending_via_desktop(self):
        from app import Window
        from PySide6.QtWidgets import QApplication,QMessageBox
        from PySide6.QtTest import QTest
        qt=QApplication.instance() or QApplication([])
        queries.complete(self.base,self.plan,A,self.result)
        cert=self.base/'fake.pfx'
        cert.touch()
        cfg=dict(self.cfg,cert=str(cert))
        response=dict(self.result,cnpj=B,company='Teste',rows=[],counts={},totals={'NORMAL':Decimal(0)},imported=0)
        with patch.object(Window,'check_updates'), patch('app.run',return_value=response) as run, patch.object(
                QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'warning') as warning:
            w=Window()
            w.show()
            try:
                w.navigate(3)
                with patch.object(w,'get_config',return_value=cfg):
                    self.assertTrue(w.resume_batch_button.isVisible())
                    w.resume_batch_button.click()
                    for _ in range(100):
                        QTest.qWait(20)
                        if not w.busy:break
                warning.assert_not_called()
                self.assertFalse(w.busy)
                run.assert_called_once()
                self.assertEqual(run.call_args.args[0]['cnpj'],B)
                self.assertEqual(queries.pending(queries.read(self.base)),[])
                self.assertFalse(w.resume_batch_button.isVisible())
            finally:
                w.close()
                w.deleteLater()
                qt.processEvents()

    def test_offline_faults(self):
        from PySide6.QtWidgets import QApplication
        from practice import Practice
        qt=QApplication.instance() or QApplication([])
        with patch('requests.sessions.Session.request') as request,patch('bridge_job.dispatch') as send, patch('bridge_monitor.connect',side_effect=AssertionError('Acesso ao banco na simulação')) as database:
            panel=Practice(None,[Decimal('120'),Decimal('80')])
            panel.source.setCurrentIndex(1)
            panel.case.setCurrentIndex(1)
            panel.step()
            self.assertEqual(panel.table.item(0,4).text(),'Bloqueada')
            for scenario in (2,3):
                panel.case.setCurrentIndex(scenario)
                panel.step()
                panel.step()
                self.assertEqual(panel.phase,1)
                folder=Path(panel.tmp.name)
                only,=folder.glob('*.pdf')
                stamp=only.stat().st_mtime_ns
                for _ in range(3):panel.step()
                self.assertEqual(len(list(folder.glob('*.pdf'))),4)
                self.assertEqual(only.stat().st_mtime_ns,stamp)
            panel.reject()
            panel.deleteLater()
            qt.processEvents()
            send.assert_not_called()
            request.assert_not_called()
            database.assert_not_called()

