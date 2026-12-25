import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
import credentials

class Vault:
    def __init__(self): self.data={}
    def get_password(self,s,a): return self.data.get((s,a))
    def set_password(self,s,a,p): self.data[s,a]=p
    def delete_password(self,s,a): del self.data[s,a]

class ProfilesTests(unittest.TestCase):
    def setUp(self):
        credentials.clear_password_cache()

    def tearDown(self):
        credentials.clear_password_cache()

    def test_isolation_and_legacy(self):
        v=Vault()
        v.set_password(credentials.SERVICE,credentials.ACCOUNT,'old')
        with tempfile.TemporaryDirectory() as tmp, patch.object(credentials,'vault',return_value=v):
            p=Path(tmp)/'config.json'
            s={'cert':'ccp.pfx','remember_password':True}
            self.assertEqual(credentials.profile_password('CCP',credentials.profiles(s)['CCP']),'old')
            credentials.save_profile(p,s,'WILSON','wilson.pfx','second',True)
            credentials.save_profile(p,s,'OUTRO','other.pfx','third',True)
            items=credentials.profiles(credentials.load(p))
            self.assertEqual(credentials.profile_password('CCP',items['CCP']),'old')
            self.assertEqual(credentials.profile_password('WILSON',items['WILSON']),'second')
            self.assertNotIn('second',p.read_text())
            credentials.save_profile(p,s,'WILSON','','',False)
            self.assertEqual(credentials.profile_password('WILSON',credentials.profiles(s)['WILSON']),'')
            self.assertEqual(credentials.profile_password('CCP',credentials.profiles(s)['CCP']),'old')
