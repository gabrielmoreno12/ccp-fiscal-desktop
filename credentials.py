import json, os
from pathlib import Path
import keyring
from keyring.backends.Windows import WinVaultKeyring
SERVICE='CCP-NFSe'; ACCOUNT='certificado-procurador'
def vault():
    return WinVaultKeyring()
def load(path):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
def save(path, settings, password):
    v=vault()
    if password is not None:
        v.set_password(SERVICE, ACCOUNT, password)
    else:
        forget_password()
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(settings,ensure_ascii=False),encoding='utf-8'); os.replace(tmp,path)
def forget_password():
    v=vault()
    if v.get_password(SERVICE,ACCOUNT) is not None: v.delete_password(SERVICE,ACCOUNT)
def password():
    return vault().get_password(SERVICE,ACCOUNT) or ''
