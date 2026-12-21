"""Synthetic local records, no network, no portal and no customer directories."""
from contextlib import closing
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import archive_checks
import bridge_control
import bridge_monitor as journal
import document_library
import lot_store
from test_bridge_capture import native


class StabilityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=temp.name)
        env.start()
        self.addCleanup(env.stop)
        self.base = Path(temp.name)
        self.job = dict(id='a'*32,cnpj='00000000001082',period='11/2026',das='10.00')
        self.files = {k:self.base/(k+'.pdf') for k in ('receipt','guide')}
        for k,p in self.files.items():
            p.write_bytes(b'%PDF-1.4 '+k.encode())
        journal.record_documents(self.job,self.files)

    def test_snapshot_while_writer_reserved(self):
        self.assertEqual(lot_store.snapshot(),[])
        lot_store.create([((self.job['cnpj'],self.job['period']),'b'*64)],self.base)
        with closing(journal.connect()) as writer:
            writer.execute('BEGIN IMMEDIATE')
            writer.execute("UPDATE pending_lot SET phase='review'")
            self.assertEqual(lot_store.snapshot()[0]['phase'],'waiting')
            writer.rollback()

    def test_same_file_under_two_names(self):
        self.assertTrue(lot_store.has_pair(self.job))
        self.files['guide'].unlink()
        os.link(self.files['receipt'],self.files['guide'])
        self.assertFalse(lot_store.has_pair(self.job))
        self.assertEqual(journal.archived_kinds(self.job),set())
        self.assertFalse(document_library.load()[0].complete)
        self.assertFalse(any(f['available'] for f in journal.documents()[0]['files'].values()))

    def test_invalid_or_replaced_document(self):
        msg = dict(action='open-document',kind='receipt',id=self.job['id'])
        with patch.object(os,'startfile',create=True) as launch:
            for name in ('bad.pdf','wrong.exe','empty.pdf'):
                p=self.base/name
                p.write_bytes({'bad.pdf':b'error','wrong.exe':b'%PDF-1.4','empty.pdf':b''}[name])
                journal.record_document(self.job,'receipt',p)
                self.assertFalse(native.handle(msg)['ok'])
                self.assertFalse(lot_store.has_pair(self.job))
            launch.assert_not_called()
        for path in (None, 'relative.pdf', self.base, str(self.base/'bad\0.pdf')):
            self.assertFalse(archive_checks.accessible(path))
        with patch.object(archive_checks,'LIMIT',2):
            self.assertFalse(archive_checks.accessible(self.files['guide']))

    def test_single_lookup_beyond_recent_window(self):
        with closing(journal.connect()) as db,db:
            db.executemany('INSERT INTO documents VALUES (?,?,?,?,?,?,?,?)',
                           [(str(i),'receipt','0','11/2026','10',str(self.base),3000000000+i,'') for i in range(402)])
        with patch.object(journal,'documents',side_effect=AssertionError),patch.object(os,'startfile',create=True) as launch:
            msg = dict(action='open-document',kind='receipt',id=self.job['id'])
            self.assertTrue(native.handle(msg)['ok'])
            self.assertFalse(native.handle(dict(msg,id=None))['ok'])
            launch.assert_called_once_with(str(self.files['receipt']))

    def test_sync_failure_keeps_last_good_file(self):
        p=self.base/'config.json'
        bridge_control.write(p,{'value':1})
        original=p.read_bytes()
        with patch.object(os,'fsync',side_effect=OSError), self.assertRaises(OSError):
            bridge_control.write(p,{'value':2})
        self.assertEqual(original,p.read_bytes())
        self.assertEqual(list(self.base.glob('*.tmp')),[])
