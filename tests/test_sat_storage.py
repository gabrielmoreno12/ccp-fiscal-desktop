import unittest
import tempfile
import sqlite3
from pathlib import Path
from sat_storage import sat_database, period_documents, backup_database

class StorageTests(unittest.TestCase):
    def test_migration_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            with sqlite3.connect(Path(tmp)/'sat.sqlite') as db:
                db.execute('CREATE TABLE state (cnpj TEXT PRIMARY KEY, nsu INTEGER, until REAL, status TEXT)')
                db.execute("INSERT INTO state VALUES ('test',42,123,'ok')")
            db.close()
            with sat_database(tmp) as db:
                self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],3)
                self.assertEqual(db.execute('SELECT nsu FROM state').fetchone()[0],42)
                self.assertIn('synced_at',[row[1] for row in db.execute('PRAGMA table_info(state)')])
                with self.assertRaises(RuntimeError):
                    with sat_database(tmp): pass
                db.execute('UPDATE state SET nsu=99')
            with sat_database(tmp) as db:
                self.assertEqual(db.execute('SELECT nsu FROM state').fetchone()[0],42)
    def test_future_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            with sqlite3.connect(Path(tmp)/'sat.sqlite') as db:
                db.execute('PRAGMA user_version=99')
            db.close()
            with self.assertRaises(RuntimeError):
                with sat_database(tmp): pass

    def test_period_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            with sat_database(tmp) as db:
                for n in range(1,3001):
                    month='11' if n%2 else '12'
                    xml=f'<nfeProc><NFe><infNFe><ide><dhEmi>2026-{month}-01</dhEmi></ide></infNFe></NFe></nfeProc>'.encode()
                    db.execute('INSERT INTO docs VALUES (?,?,?)',('test',n,xml))
                db.execute('INSERT INTO docs VALUES (?,?,?)',('test',3001,b'<procEventoNFe/>'))
                db.commit()
                import time
                start=time.perf_counter()
                self.assertEqual(len(list(period_documents(db,'test','2026-11'))),1501)
                first=time.perf_counter()-start
                start=time.perf_counter()
                self.assertEqual(len(list(period_documents(db,'test','2026-11'))),1501)
                print('SAT synthetic 3001 docs: initial',first,'seconds; indexed',time.perf_counter()-start,'seconds')
                backup_database(db,tmp)
                with sqlite3.connect(Path(tmp)/'sat_backups'/'sat-latest.sqlite') as copy:
                    self.assertEqual(copy.execute('SELECT count(*) FROM docs').fetchone()[0],3001)
                copy.close()
