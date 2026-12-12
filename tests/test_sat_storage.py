import unittest
import tempfile
import sqlite3
from pathlib import Path
from sat_storage import sat_database

class StorageTests(unittest.TestCase):
    def test_migration_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            with sqlite3.connect(Path(tmp)/'sat.sqlite') as db:
                db.execute('CREATE TABLE state (cnpj TEXT PRIMARY KEY, nsu INTEGER, until REAL, status TEXT)')
                db.execute("INSERT INTO state VALUES ('test',42,123,'ok')")
            db.close()
            with sat_database(tmp) as db:
                self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],1)
                self.assertEqual(db.execute('SELECT nsu FROM state').fetchone()[0],42)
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
