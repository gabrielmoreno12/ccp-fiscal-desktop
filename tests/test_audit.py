"""Regressions with synthetic data only. No browser, network or client files."""
import base64
import hashlib
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree
import bridge_control as control
import bridge_job as jobs
import bridge_monitor as monitor
import report
import safety
import update_runner
from test_bridge_capture import native
import test_bridge_job as fixtures


class AuditTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        env=patch.dict(os.environ,LOCALAPPDATA=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.report=fixtures.JobTests().report()

    def reserve(self):
        job=jobs.dispatch(self.report)
        self.assertTrue(jobs.progress(job['id'],'summary','6.00'))
        self.assertTrue(jobs.reserve(job['id'],'6.00'))
        return job

    def test_cancelled_repeat_protects_period(self):
        self.reserve()
        jobs.cancel()
        jobs.dispatch(self.report,test_mode=True,confirm_repeat=True)
        jobs.cancel()
        with self.assertRaisesRegex(ValueError,'Envio já registrado'):
            jobs.dispatch(self.report)
        self.assertTrue(jobs.eligible(self.report.replace('11/2026','10/2026')))

    def test_race_reserves_once(self):
        job=jobs.dispatch(self.report)
        jobs.progress(job['id'],'summary','6.00')
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda _:jobs.reserve(job['id'],'6.00'),range(24)))
        self.assertEqual(sum(results),1)

    def test_simultaneous_first_database_access(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda i:monitor.annotate(f'{i:032x}','Teste','Pendente'),range(24)))
        self.assertEqual(len(monitor.annotations()),24)

    def test_both_archives_must_belong_to_job_and_exist(self):
        j=self.reserve()
        a,b=self.base/'a.pdf',self.base/'b.pdf'
        a.write_bytes(b'%PDF-1')
        b.write_bytes(b'%PDF-2')
        monitor.record_document(j,'receipt',a)
        for wrong in [dict(j,id='b'*32),dict(j,period='10/2026'),dict(j,das='6.01'),dict(j,cnpj='0'*14)]:
            monitor.record_document(wrong,'guide',b)
            self.assertFalse(jobs.progress(j['id'],'complete'))
        monitor.record_document(j,'guide',b)
        self.assertTrue(jobs.progress(j['id'],'complete'))
        b.unlink()
        self.assertEqual(native.handle({'action':'job-poll'})['docs'],['receipt'])
        self.assertFalse(jobs.progress(j['id'],'complete'))

    def test_recent_history_does_not_split_pairs(self):
        with closing(monitor.connect()) as db,db:
            db.executemany('INSERT INTO documents VALUES (?,?,?,?,?,?,?,?)',
                [(str(i),'receipt','0','11/2026','6',str(self.base),i,'') for i in range(401)]
                + [('0','guide','0','11/2026','6',str(self.base),999,'')])
        result=monitor.documents()
        self.assertEqual(len(result),400)
        self.assertEqual(set(result[0]['files']),{'receipt','guide'})

    def test_abort_after_queueing_keeps_immutable_snapshot(self):
        job=self.reserve()
        msg=dict(id=job['id'],kind='receipt')
        for content in [b'%PDF-one',b'%PDF-two']:
            native.handle(dict(msg,action='pdf-abort'))
            native.handle(dict(msg,action='pdf-chunk',offset=0,data=base64.b64encode(content).decode()))
            native.handle(dict(msg,action='pdf-finish'))
        native.handle(dict(msg,action='pdf-abort'))
        inbox=control.root().parent/'bridge-inbox'
        self.assertEqual({Path(json.loads(p.read_text('utf8'))['path']).read_bytes()
                          for p in inbox.glob('*.json')},{b'%PDF-one',b'%PDF-two'})

    def test_cleanup_requires_matching_job_kind_and_contents(self):
        job=self.reserve()
        p=self.base/'PGDASD-RECIBO-123.pdf'
        p.write_bytes(b'%PDF-one')
        archived=self.base/'archive.pdf'
        archived.write_bytes(p.read_bytes())
        monitor.record_document(job,'receipt',archived)
        msg=dict(action='verify-copy',id=job['id'],kind='receipt',path=str(p))
        self.assertTrue(native.handle(msg)['ok'])
        for wrong in [dict(msg,id='0'*32),dict(msg,kind='guide')]:
            self.assertFalse(native.handle(wrong)['ok'])
        p.write_bytes(b'%PDF-two')
        self.assertFalse(native.handle(msg)['ok'])

    def test_interrupted_write_preserves_previous(self):
        p=control.root()/'state.json'
        control.write(p,{'old':True})
        with patch.object(Path,'replace',side_effect=OSError),self.assertRaises(OSError):
            control.write(p,{'old':False})
        self.assertTrue(json.loads(p.read_text())['old'])
        self.assertFalse(list(p.parent.glob('*.tmp')))

    def test_invalid_state_files(self):
        for s in ['null','[]','{','{"expires":Infinity}','{"expires":9999999999}']:
            for name in ('job.json','job-status.json'):
                (control.root()/name).write_text(s)
            self.assertIsNone(jobs.active())
            self.assertIsNone(jobs.status('x'))
            (control.root()/'response.json').write_text(s)
            self.assertIsNone(control.response('x'))

    def test_das_requires_production_and_reviewed_notes(self):
        k=('0'*14,2026,11)
        r=dict(env='Produção',cnpj=k[0],year=2026,month=11,complete=True,counts={'A CONFERIR':0})
        self.assertTrue(safety.das_evidence(r,k))
        for diff in [dict(env='Testes'),dict(env=None),dict(complete=False),dict(month=10),
                     dict(year=2025),dict(cnpj='1'*14),dict(counts={'A CONFERIR':1}),dict(counts={})]:
            self.assertFalse(safety.das_evidence(dict(r,**diff),k))

    def test_service_amount(self):
        for value in ('NaN','Infinity','-0.01'):
            dps=ElementTree.fromstring(f'<infDPS><valores><vServPrest><vServ>{value}</vServ></vServPrest></valores></infDPS>')
            with self.assertRaises(ValueError):report.note(dps,dps,'test')

    def test_setup_changed_while_waiting(self):
        p=self.base/'test.exe'
        p.write_bytes(b'changed')
        with patch('update_runner.subprocess.Popen') as run,self.assertRaises(OSError):
            update_runner.launch(p,'v0.36',self.base,hashlib.sha256(b'original').hexdigest())
        run.assert_not_called()

    def test_bulk_classification(self):
        notes={str(i):dict(issuer='0'*14,date='2026-11-08',number=str(i),company='Fictícia',desc='Serviço',
                           key=str(i),status='100',competence='2026-11',replaces='',taker='Exemplo',
                           taxid='',amount=Decimal('10.00')) for i in range(20000)}
        events={str(i):{'CANCELADA'} for i in range(0,len(notes),5)}
        result=report.build_report(notes,events,'0'*14,2026,11,True,0,0)
        self.assertEqual(result['totals']['NORMAL'],Decimal('160000.00'))
        self.assertEqual(result['counts']['CANCELADA'],4000)
        self.assertEqual(len(result['rows']),20000)

    def test_near_tax_band_boundaries(self):
        from das_tax import calculate
        for band,edge in enumerate([180000,360000,720000,1800000],1):
            for delta in ('-0.01','0','0.01'):
                x=calculate('10000',Decimal(edge)+Decimal(delta),2026)
                self.assertEqual(x['band'],band+int(delta=='0.01'))
                self.assertEqual(sum(x['amounts'].values()),x['total'])
        self.assertEqual(calculate(10000,3600000,2026)['amounts']['ISS'],Decimal('500.00'))
        with self.assertRaises(ValueError):calculate(10000,'3600000.01',2026)

    def test_snapshot_cleanup_only_after_archive(self):
        from bridge_archive import cleanup_snapshot
        folder=control.root().parent/'bridge-staging'
        folder.mkdir()
        job,entry='a'*32,'b'*32
        snapshot=folder/f'{job}-receipt-{entry}.pdf'
        archive=self.base/'final.pdf'
        snapshot.write_bytes(b'%PDF-one')
        archive.write_bytes(b'%PDF-two')
        self.assertFalse(cleanup_snapshot(snapshot,archive,job,'receipt',entry))
        archive.write_bytes(snapshot.read_bytes())
        self.assertFalse(cleanup_snapshot(snapshot,archive,job,'guide',entry))
        self.assertFalse(cleanup_snapshot(archive,snapshot,job,'receipt',entry))
        self.assertTrue(cleanup_snapshot(snapshot,archive,job,'receipt',entry))
        self.assertTrue(archive.exists())
        self.assertFalse(snapshot.exists())

    def test_distribution_cap_cross_check(self):
        from das_tax import calculate, check_iss_distribution
        rbt=Decimal(3600000)
        revenue=Decimal(10000)
        expected=dict(zip(('IRPJ','CSLL','COFINS','PIS','CPP','ISS'),
                          map(Decimal, ('75.31','65.80','241.19','52.29','816.40','500.00'))))
        check_iss_distribution(revenue,rbt,expected)
        with self.assertRaisesRegex(ValueError,'partilha'):
            check_iss_distribution(revenue,rbt,calculate(revenue,rbt,2026)['amounts'])
        with self.assertRaisesRegex(ValueError,'partilha'):
            jobs.eligible(self.report.replace('RBT12: 100','RBT12: 3600000'),test_mode=True)
        for invalid in ('', 'NaN', '-1', '3600000.01'):
            with self.assertRaisesRegex(ValueError,'RBT12'):
                jobs.eligible(self.report.replace('RBT12: 100','RBT12: '+invalid))

    def test_recover_unique_revision_or_require_review(self):
        from bridge_archive import recover_documents
        from test_pgdas_documents import C, RECEIPT, GUIDE
        dest=self.base/'01 - Exemplo'/'2026'/'11-2026'
        dest.mkdir(parents=True)
        folders={C['cnpj']:'1-Exemplo'}
        def put(name,txt):
            (dest/(name+'.pdf')).write_bytes(b'%PDF-'+txt.encode())
        put('RECIBO PGDAS Exemplo 11-26',RECEIPT)
        put('GUIA DAS Exemplo 11-26',GUIDE)
        put('RECIBO PGDAS Exemplo 11-26 - REV 01',RECEIPT.replace('202611001','202611002'))
        with patch('bridge_archive.read_text',side_effect=lambda p:p.read_bytes()[5:].decode()):
            with self.assertRaisesRegex(ValueError,'revisões'):
                recover_documents(C,self.base,folders)
            self.assertEqual(monitor.documents(),[])
            put('RECIBO PGDAS Exemplo 11-26',RECEIPT.replace('8.400,00','7.000,00'))
            self.assertTrue(recover_documents(C,self.base,folders))
            row=monitor.documents()[0]
            self.assertIn('REV 01',row['files']['receipt']['path'])
            self.assertTrue(row['files']['guide']['available'])
            jobs.lock_path(C).write_text('null')
            with self.assertRaises(ValueError):
                recover_documents(C,self.base,folders)

    def test_pair_write_rolls_back(self):
        import sqlite3
        with closing(monitor.connect()) as db,db:
            db.execute("""CREATE TRIGGER stop_guide BEFORE INSERT ON documents
                WHEN new.kind='guide' BEGIN SELECT RAISE(ABORT,'simulated'); END""")
        job=dict(id='e'*32,cnpj='12345678000199',period='11/2026',das='6.00')
        with self.assertRaises(sqlite3.IntegrityError):
            monitor.record_documents(job,{'receipt':'one.pdf','guide':'two.pdf'})
        self.assertEqual(monitor.documents(),[])
