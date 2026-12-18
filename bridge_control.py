"""Local, bounded bridge handshake. No portal mutations."""
import json, os, time, uuid
from pathlib import Path

def root():
    p=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'/'bridge-control'
    p.mkdir(parents=True,exist_ok=True)
    return p

def write(path,data):
    tmp=path.with_name(uuid.uuid4().hex+'.tmp')
    tmp.write_text(json.dumps(data),encoding='utf-8')
    tmp.replace(path)

def request(action='ping'):
    if action not in ('ping','inspect','controls'):raise ValueError('Comando não permitido')
    token=uuid.uuid4().hex
    write(root()/'request.json',{'id':token,'expires':time.time()+120,'action':action})
    return token

def poll():
    try:
        p=json.loads((root()/'request.json').read_text(encoding='utf-8'))
        if p['action'] in ('ping','inspect','controls') and time.time()<p['expires']:
            return {'command':p['action'],'id':p['id']}
    except (OSError,ValueError,KeyError,TypeError):pass
    return {'command':None}

def acknowledge(token,screen=None):
    p=poll()
    if p.get('id')!=token or not token:return False
    if p['command']=='inspect' and screen not in ('ecac','pgdas','simples','other','unavailable'):return False
    if p['command']=='controls' and screen not in ('profile-found','profile-ambiguous','profile-missing','unavailable','other'):return False
    write(root()/'response.json',{'id':token,'time':time.time(),'screen':screen})
    return True

def response(token):
    try:
        p=json.loads((root()/'response.json').read_text(encoding='utf-8'))
        return p if p['id']==token else None
    except (OSError,ValueError,KeyError):return None

def answered(token):return bool(response(token))
