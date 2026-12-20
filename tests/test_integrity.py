import unittest
import tempfile
import gzip
import base64
from pathlib import Path
from safety import atomic_document
from core import decode, valid_cnpj
from updater import ReleaseRedirect
from urllib.request import Request

class IntegrityTests(unittest.TestCase):
    def test_preserve_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'note.xml'
            atomic_document(p,b'<original/>')
            atomic_document(p,b'<original/>')
            with self.assertRaises(OSError):
                atomic_document(p,b'<different/>')
            self.assertEqual(p.read_bytes(),b'<original/>')
            self.assertEqual(list(Path(tmp).iterdir()),[p])

    def test_decode_limit(self):
        data=base64.b64encode(gzip.compress(b'x'*(32*1024*1024+1)))
        with self.assertRaises(ValueError):
            decode(data)

    def test_decode_normal(self):
        self.assertEqual(decode(base64.b64encode(gzip.compress(b'<xml/>'))),b'<xml/>')

    def test_invalid_cnpj(self):
        self.assertFalse(valid_cnpj('A1234567890123'))

    def test_redirect_rejected(self):
        for url in ('http://github.com/file','https://example.org/file','https://github.com:444/file'):
            with self.assertRaises(ValueError):
                ReleaseRedirect().redirect_request(Request('https://github.com/file'),None,302,'',{},url)

class DistributionTests(unittest.TestCase):
    def test_batch_order_retry_cancel(self):
        from batch import parse_companies,execute,Control
        from unittest.mock import Mock
        companies=parse_companies('12.345.678/0001-95\n12345678000195')
        self.assertEqual(companies,['12345678000195'])
        control=Control()
        control.cancel()
        run=Mock()
        self.assertEqual(execute({},companies,control,lambda _:None,run),companies)
        run.assert_not_called()

    def test_only_explicit_end(self):
        from core import distribution_end
        end={'Codigo':'E2220'}
        self.assertTrue(distribution_end(404,[],[end],[]))
        for messages in [[end,{'Codigo':'E2210'}],[{'Descricao':'E2220'}],[{'Codigo':'E22201'}],[],['E2220']]:
            self.assertFalse(distribution_end(404,[],messages,[]))
        self.assertFalse(distribution_end(302,[],[end],[]))
        self.assertFalse(distribution_end(200,[{}],[end],[]))
