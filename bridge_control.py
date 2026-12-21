"""Local, bounded bridge handshake. No portal mutations."""
import json, os, time, uuid, re
from pathlib import Path
from exercises import approved_period

def root():
    p=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'/'bridge-control'
    p.mkdir(parents=True,exist_ok=True)
    return p

def write(path,data,*,indent=None):
    tmp=path.with_name(uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('x',encoding='utf-8') as stream:
            json.dump(data,stream,allow_nan=False,ensure_ascii=False,indent=indent)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

def request(action='ping',cnpj=None,period=None):
    if action not in ('ping','inspect','controls','open-profile','profile-form','pgdas-menu','open-pgdas','documents-menu','fill-cnpj','verify-profile','open-simples','period-form','fill-period','official-table','monthly-menu','query-menu'):raise ValueError('Comando não permitido')
    if action in ('fill-cnpj','verify-profile','period-form','fill-period','official-table','monthly-menu','query-menu'):
        if not isinstance(cnpj,str) or not re.fullmatch(r'\d{14}',cnpj):raise ValueError('CNPJ inválido')
    if action in ('fill-period','official-table'):
        if not approved_period(period):raise ValueError('Competência inválida')
    token=uuid.uuid4().hex
    write(root()/'request.json',{'id':token,'expires':time.time()+120,'action':action,'cnpj':cnpj,'period':period})
    return token

def poll(include_answered=False):
    try:
        p=json.loads((root()/'request.json').read_text(encoding='utf-8'))
        if p['action'] in ('ping','inspect','controls','open-profile','profile-form','pgdas-menu','open-pgdas','documents-menu','fill-cnpj','verify-profile','open-simples','period-form','fill-period','official-table','monthly-menu','query-menu') and time.time()<p['expires']:
            if not include_answered and response(p['id']):return {'command':None}
            return dict({'command':p['action'],'id':p['id']},**{k:p[k] for k in ('cnpj','period') if p.get(k) is not None})
    except (OSError,ValueError,KeyError,TypeError):pass
    return {'command':None}

def acknowledge(token,screen=None,values=None):
    p=poll(include_answered=True)
    if p.get('id')!=token or not token:return False
    if p['command']=='inspect' and screen not in ('ecac','pgdas','simples','other','unavailable'):return False
    if p['command']=='controls' and screen not in ('profile-found','profile-ambiguous','profile-missing','unavailable','other'):return False
    allowed={
        'open-profile':('profile-opened','profile-missing','profile-ambiguous','already-attempted','other','unavailable'),
        'profile-form':('form-found','form-missing','form-ambiguous','other','unavailable'),
        'pgdas-menu':('pgdas-found','pgdas-missing','pgdas-ambiguous','other','unavailable'),
        'open-pgdas':('pgdas-opened','pgdas-missing','pgdas-ambiguous','already-attempted','other','unavailable'),
        'fill-cnpj':('cnpj-filled','form-missing','form-ambiguous','already-attempted','other','unavailable'),
        'verify-profile':('profile-match','profile-mismatch','profile-unverified','other','unavailable'),
        'open-simples':('simples-opened','simples-missing','simples-ambiguous','already-attempted','other','unavailable'),
        'period-form':('period-found','period-missing','period-ambiguous','profile-mismatch','profile-unverified','other','unavailable'),
        'fill-period':('period-filled','period-missing','period-ambiguous','profile-mismatch','profile-unverified','already-attempted','other','unavailable'),
        'official-table':('official-found','official-missing','official-ambiguous','profile-mismatch','profile-unverified','period-unverified','other','unavailable'),
        'monthly-menu':('monthly-opened','monthly-missing','monthly-ambiguous','profile-mismatch','profile-unverified','already-attempted','other','unavailable'),
        'query-menu':('query-opened','query-missing','query-ambiguous','profile-mismatch','profile-unverified','already-attempted','other','unavailable'),
        'documents-menu':('docs-both','docs-guide','docs-receipt','docs-query','docs-missing','other','unavailable'),
    }
    if p['command'] in allowed and screen not in allowed[p['command']]:return False
    if screen=='official-found':
        keys={'IRPJ','CSLL','COFINS','PIS','CPP','IPI','ICMS','ISS','TOTAL'}
        if not isinstance(values,dict) or set(values)!=keys or any(not isinstance(v,str) or not re.fullmatch(r'(?:\d+|\d{1,3}(?:\.\d{3})+),\d{2}',v) for v in values.values()):return False
    else:values=None
    write(root()/'response.json',{'id':token,'time':time.time(),'screen':screen,'values':values})
    return True

def response(token):
    try:
        p=json.loads((root()/'response.json').read_text(encoding='utf-8'))
        return p if p['id']==token else None
    except (OSError,ValueError,KeyError,TypeError):return None

def answered(token):return bool(response(token))
