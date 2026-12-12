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

def profiles(settings):
    result={'CCP':{},'WILSON':{}}
    result.update(settings.get('profiles',{}))
    if 'profiles' not in settings:
        result['CCP']={'cert':settings.get('cert',''),'remember_password':bool(settings.get('remember_password')),'legacy':True}
    return result

def profile_account(name,profile):
    return ACCOUNT if profile.get('legacy') else ACCOUNT+'-'+name

def profile_password(name,profile):
    return vault().get_password(SERVICE,profile_account(name,profile)) or ''

def save_profile(path,settings,name,cert,password,remember):
    items=profiles(settings)
    old=items.get(name,{})
    account=profile_account(name,old)
    v=vault()
    if remember and password:
        v.set_password(SERVICE,account,password)
    elif v.get_password(SERVICE,account) is not None:
        v.delete_password(SERVICE,account)
    items[name]={'cert':cert,'remember_password':bool(remember and password),'legacy':bool(old.get('legacy'))}
    settings.update(profiles=items,active_profile=name,cert=cert,remember_password=bool(remember and password))
    write_settings(path,settings)

def write_settings(path,settings):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(settings,ensure_ascii=False),encoding='utf-8')
    os.replace(tmp,path)
