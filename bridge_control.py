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

def request():
    token=uuid.uuid4().hex
    write(root()/'request.json',{'id':token,'expires':time.time()+120,'action':'ping'})
    return token

def poll():
    try:
        p=json.loads((root()/'request.json').read_text(encoding='utf-8'))
        if p['action']=='ping' and time.time()<p['expires']:
            return {'command':'ping','id':p['id']}
    except (OSError,ValueError,KeyError,TypeError):pass
    return {'command':None}

def acknowledge(token):
    p=poll()
    if p.get('id')!=token or not token:return False
    write(root()/'response.json',{'id':token,'time':time.time()})
    return True

def answered(token):
    try:
        p=json.loads((root()/'response.json').read_text(encoding='utf-8'))
        return p['id']==token
    except (OSError,ValueError,KeyError):return False
