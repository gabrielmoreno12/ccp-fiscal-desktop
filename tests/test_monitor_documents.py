import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import bridge_monitor as monitor

class DocumentJournalTests(unittest.TestCase):
    def test_validated_documents_are_grouped_by_job(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'LOCALAPPDATA':tmp}):
            job={'id':'test','cnpj':'12345678000199','period':'11/2026','das':'60.00'}
            receipt=Path(tmp)/'receipt.pdf';receipt.write_bytes(b'fixture')
            guide=Path(tmp)/'guide.pdf';guide.write_bytes(b'fixture')
            monitor.record_document(job,'receipt',receipt)
            self.assertEqual(set(monitor.documents()[0]['files']),{'receipt'})
            monitor.record_document(job,'guide',guide)
            entry=monitor.documents()[0]
            self.assertEqual(set(entry['files']),{'receipt','guide'})
            self.assertTrue(entry['files']['guide']['available'])
            guide.unlink()
            self.assertFalse(monitor.documents()[0]['files']['guide']['available'])
            with self.assertRaises(ValueError):monitor.record_document(job,'other',receipt)

if __name__=='__main__':unittest.main()
