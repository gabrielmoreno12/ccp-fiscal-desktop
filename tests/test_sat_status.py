import unittest
from sat import sat_status

class SatStatusTests(unittest.TestCase):
    def test_error(self):
        ref='00000000-0000-0000-0000-000000000001'
        self.assertIn(ref,sat_status(9999,'Erro '+ref))
        self.assertIn('cache',sat_status(9999,'Erro'))
        self.assertNotIn('segredo',sat_status(9999,'segredo'))

    def test_previous_118_is_not_a_fresh_sync(self):
        from unittest.mock import patch
        import tempfile,time
        from sat import sync
        from sat_storage import sat_database
        with tempfile.TemporaryDirectory() as base,patch('sat.requests.Session') as network:
            with sat_database(base) as db:
                db.execute('INSERT INTO state (cnpj,nsu,until,status,synced_at) VALUES (?,?,?,?,?)',('test',1,time.time()+3600,'118 — DF-e localizados',time.time()))
                db.commit()
            status,_,rows=sync(base,'','','test','2026-11')
            network.assert_not_called()
            self.assertTrue(status.startswith('CACHE'))
            self.assertEqual(rows,[])
