import json
from bridge_control import write
from pathlib import Path
import keyring
from keyring.backends.Windows import WinVaultKeyring
SERVICE='CCP-NFSe'; ACCOUNT='certificado-procurador'
_PASSWORD_CACHE={}
def vault():
    return WinVaultKeyring()
def load(path):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
def clear_password_cache():
    _PASSWORD_CACHE.clear()
def save(path, settings, password):
    v=vault()
    if password is not None:
        v.set_password(SERVICE, ACCOUNT, password)
    else:
        forget_password()
    clear_password_cache()
    write_settings(path,settings)
def forget_password():
    v=vault()
    if v.get_password(SERVICE,ACCOUNT) is not None: v.delete_password(SERVICE,ACCOUNT)
    clear_password_cache()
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

def profile_password_or_empty(name,profile):
    account=profile_account(name,profile)
    key=(name,account)
    cached=_PASSWORD_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        value=profile_password(name,profile)
    except Exception:
        return ''
    _PASSWORD_CACHE[key]=value
    return value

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
    clear_password_cache()
    write_settings(path,settings)

def write_settings(path,settings):
    write(path,settings)

