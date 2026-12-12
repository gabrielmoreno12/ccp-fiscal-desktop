import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization.pkcs12 import serialize_key_and_certificates
from certificate import checked_pfx

class CertificateTests(unittest.TestCase):
    def test_valid_and_expired(self):
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Synthetic test')])
        now=datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.pfx'
            for expired in (False,True):
                cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(days=3)).not_valid_after(now+timedelta(days=-1 if expired else 1)).sign(key,hashes.SHA256()))
                data=serialize_key_and_certificates(b'test',key,cert,None,serialization.BestAvailableEncryption(b'test-password'))
                path.write_bytes(data)
                if expired:
                    with self.assertRaises(ValueError): checked_pfx(path,'test-password')
                else:
                    self.assertEqual(checked_pfx(path,'test-password'),data)
                    with self.assertRaises(ValueError): checked_pfx(path,'wrong')
