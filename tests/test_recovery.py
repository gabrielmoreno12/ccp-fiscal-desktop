"""Offline tests with simulated companies, local databases and mock I/O."""
from contextlib import closing
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import fiscal_backup as backup
import invoice_queue as queries
import bridge_control
import bridge_monitor
import lot_store
import registry
from sat import PREDATES_CLOSE, period_ready_at, read_cache
from sat_storage import sat_database
from pgdas_assisted import History

A,B='00000000001082','00000000001163'
PERIOD='2026-11'


def nfe_xml(key, cnpj, period=PERIOD):
    return f'''<nfeProc><NFe><infNFe Id="NFe{key}">
      <ide><finNFe>1</finNFe><tpNF>1</tpNF><nNF>1</nNF><dhEmi>{period}-10T10:00:00-03:00</dhEmi></ide>
      <emit><CNPJ>{cnpj}</CNPJ><xNome>Emitente ficticio</xNome></emit>
      <dest><CNPJ>{B}</CNPJ><xNome>Destino ficticio</xNome></dest>
      <det><prod><CFOP>5102</CFOP><vProd>100.00</vProd><vDesc>10.00</vDesc><indTot>1</indTot></prod></det>
      <total><ICMSTot><vNF>100.00</vNF></ICMSTot></total>
    </infNFe></NFe>
    <protNFe><infProt><cStat>100</cStat><chNFe>{key}</chNFe></infProt></protNFe></nfeProc>'''.encode()


def rewrite_backup_db(copy, name, builder):
    path=copy/name
    path.unlink(missing_ok=True)
    for extra in copy.glob(name+'*'):
        extra.unlink()
    builder(path)
    manifest=json.loads((copy/backup.MANIFEST).read_text(encoding='utf-8'))
    digest=sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
    manifest['files'][name]=digest.hexdigest()
    (copy/backup.MANIFEST).write_text(json.dumps(manifest),encoding='utf-8')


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

    def test_restore_schema_v2_sat_without_synced_at(self):
        xml=nfe_xml('1'*44,A)
        with sat_database(self.base) as db:
            db.execute('INSERT INTO docs VALUES (?,?,?)',(A,1,xml))
            db.commit()
        copy=backup.snapshot(self.base)

        def v2(path):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE state (cnpj TEXT PRIMARY KEY, nsu INTEGER, until REAL, status TEXT)')
                db.execute('CREATE TABLE docs (cnpj TEXT, nsu INTEGER, xml BLOB, PRIMARY KEY(cnpj,nsu))')
                db.execute('CREATE TABLE doc_index (cnpj TEXT, nsu INTEGER, period TEXT, PRIMARY KEY(cnpj,nsu))')
                db.execute('INSERT INTO state VALUES (?,?,?,?)',(A,1,0,'118 — DF-e localizados'))
                db.execute('INSERT INTO docs VALUES (?,?,?)',(A,1,xml))
                db.execute('INSERT INTO doc_index VALUES (?,?,?)',(A,1,PERIOD))
                db.execute('PRAGMA user_version=2')

        rewrite_backup_db(copy,backup.SAT,v2)
        self.assertIn(backup.SAT,backup.verify(copy))
        (self.base/backup.SAT).unlink()
        backup.restore(self.base,copy,backup.SAT)
        with sat_database(self.base) as db:
            row=db.execute('SELECT nsu,until,status,synced_at FROM state WHERE cnpj=?',(A,)).fetchone()
            self.assertEqual(row[:3],(1,0,'118 — DF-e localizados'))
            self.assertIsNone(row[3])
            self.assertEqual(db.execute('SELECT count(*) FROM docs WHERE cnpj=?',(A,)).fetchone()[0],1)
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],3)
        evidence=read_cache(self.base,A,PERIOD)
        self.assertFalse(evidence['complete'])
        self.assertIsNone(evidence['synced_at'])
        self.assertIn(PREDATES_CLOSE,evidence['status'])

    def test_restore_current_sat_keeps_synced_at_and_current_keys(self):
        xml=nfe_xml('1'*44,A)
        fresh=period_ready_at(PERIOD)+1
        with sat_database(self.base) as db:
            db.execute('INSERT INTO state (cnpj,nsu,until,status,synced_at) VALUES (?,?,?,?,?)',
                       (A,1,0,'118 — DF-e localizados',fresh))
            db.execute('INSERT INTO docs VALUES (?,?,?)',(A,1,xml))
            db.commit()
        copy=backup.snapshot(self.base)
        with sat_database(self.base) as db:
            db.execute('DELETE FROM docs')
            db.execute('DELETE FROM doc_index')
            db.execute('UPDATE state SET nsu=9, synced_at=? WHERE cnpj=?',(fresh+10,A))
            db.execute('INSERT INTO docs VALUES (?,?,?)',(A,9,xml))
            db.commit()
        backup.restore(self.base,copy,backup.SAT)
        with sat_database(self.base) as db:
            row=db.execute('SELECT nsu,synced_at FROM state WHERE cnpj=?',(A,)).fetchone()
            self.assertEqual(row,(9,fresh+10))
            self.assertEqual(db.execute('SELECT nsu FROM docs ORDER BY nsu').fetchall(),[(1,),(9,)])
        (self.base/backup.SAT).unlink()
        backup.restore(self.base,copy,backup.SAT)
        with sat_database(self.base) as db:
            self.assertEqual(db.execute('SELECT synced_at FROM state WHERE cnpj=?',(A,)).fetchone()[0],fresh)
        evidence=read_cache(self.base,A,PERIOD)
        self.assertTrue(evidence['complete'])
        self.assertEqual(evidence['synced_at'],fresh)

    def test_restore_pgdas_only_on_explicit_restore(self):
        import pgdas_history
        job=dict(id='a'*32,cnpj=A,period='11/2026',mode='pgdas-v2')
        pgdas_history.record(job,'skipped')
        copy=backup.snapshot(self.base)
        pgdas_history.clear('all')
        self.assertFalse(pgdas_history.snapshot())
        backup.restore(self.base,copy,backup.MONITOR)
        self.assertEqual(pgdas_history.snapshot()[0][7],'Pulado')

    def test_restore_monitor_without_company_column(self):
        bridge_monitor.event('sample')
        copy=backup.snapshot(self.base)

        def legacy(path):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE events (seq INTEGER PRIMARY KEY, stamp REAL, job TEXT, stage TEXT, detail TEXT)')
                db.execute('CREATE TABLE documents (job TEXT, kind TEXT, cnpj TEXT, period TEXT, das TEXT, path TEXT, stamp REAL, PRIMARY KEY(job,kind))')
                db.execute('CREATE TABLE annotations (job TEXT PRIMARY KEY, label TEXT, state TEXT)')
                db.execute('CREATE TABLE audit (key TEXT PRIMARY KEY, name TEXT, das TEXT, status TEXT, stamp REAL)')
                db.execute('CREATE TABLE stats_das (key TEXT PRIMARY KEY, revenue TEXT, declared TEXT, stamp REAL)')
                db.execute('CREATE TABLE stats_xml (key TEXT PRIMARY KEY, exported INTEGER)')
                db.execute('CREATE TABLE stats_nfse (key TEXT PRIMARY KEY, name TEXT, normal TEXT, issued INTEGER, valid INTEGER, cancelled INTEGER, retained INTEGER, stamp REAL)')
                db.execute("INSERT INTO documents VALUES ('job','receipt',?,'11/2026','1','x.pdf',1)",(A,))
                db.execute("INSERT INTO events (seq,stamp,job,stage,detail) VALUES (9999,1,'job','ok','legado')")

        rewrite_backup_db(copy,backup.MONITOR,legacy)
        self.assertIn(backup.MONITOR,backup.verify(copy))
        backup.restore(self.base,copy,backup.MONITOR)
        with closing(sqlite3.connect(bridge_control.root()/backup.MONITOR)) as db:
            row=db.execute('SELECT cnpj,company FROM documents WHERE job=?',('job',)).fetchone()
            self.assertEqual(row,(A,''))
            self.assertEqual(db.execute("SELECT detail FROM events WHERE job='job'").fetchone()[0],'legado')

    def test_restore_assisted_without_shares_column(self):
        history=History(self.base/backup.ASSISTED)
        candidate=dict(cnpj=A,period='11/2026',fingerprint='f',das=Decimal('10'))
        history.save(candidate,candidate['das'],True)
        copy=backup.snapshot(self.base)

        def legacy(path):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE assisted (cnpj TEXT, period TEXT, fingerprint TEXT, official TEXT, transmitted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(cnpj,period))')
                db.execute('INSERT INTO assisted VALUES (?,?,?,?,?)',(A,'11/2026','f','10',1))

        rewrite_backup_db(copy,backup.ASSISTED,legacy)
        self.assertIn(backup.ASSISTED,backup.verify(copy))
        (self.base/backup.ASSISTED).unlink()
        history=History(self.base/backup.ASSISTED)
        history.save(candidate,candidate['das'],False)
        backup.restore(self.base,copy,backup.ASSISTED)
        fingerprint,official,transmitted,shares=history.get(candidate)
        self.assertEqual((fingerprint,official,transmitted,shares),('f','10',1,'{}'))

    def test_restore_sat_backup_ignores_unknown_source_columns(self):
        xml=nfe_xml('1'*44,A)
        with sat_database(self.base) as db:
            db.execute('INSERT INTO docs VALUES (?,?,?)',(A,1,xml))
            db.commit()
        copy=backup.snapshot(self.base)

        def extra(path):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE state (cnpj TEXT PRIMARY KEY, nsu INTEGER, until REAL, status TEXT, synced_at REAL, future TEXT)')
                db.execute('CREATE TABLE docs (cnpj TEXT, nsu INTEGER, xml BLOB, PRIMARY KEY(cnpj,nsu))')
                db.execute('CREATE TABLE doc_index (cnpj TEXT, nsu INTEGER, period TEXT, PRIMARY KEY(cnpj,nsu))')
                db.execute('INSERT INTO state VALUES (?,?,?,?,?,?)',(A,1,0,'118 — DF-e localizados',None,'ignore'))
                db.execute('INSERT INTO docs VALUES (?,?,?)',(A,1,xml))
                db.execute('INSERT INTO doc_index VALUES (?,?,?)',(A,1,PERIOD))
                db.execute('PRAGMA user_version=3')

        rewrite_backup_db(copy,backup.SAT,extra)
        self.assertIn(backup.SAT,backup.verify(copy))
        (self.base/backup.SAT).unlink()
        backup.restore(self.base,copy,backup.SAT)
        with sat_database(self.base) as db:
            self.assertEqual([row[1] for row in db.execute('PRAGMA table_info(state)')],
                             ['cnpj','nsu','until','status','synced_at'])
            self.assertIsNone(db.execute('SELECT synced_at FROM state WHERE cnpj=?',(A,)).fetchone()[0])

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
                import backup_ui
                backup_ui.release(w)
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

