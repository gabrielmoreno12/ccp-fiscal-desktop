"""Single active, expiring PGDAS pilot package; no transmission authorization."""
import re, time, uuid, json
from decimal import Decimal
from bridge_control import root, write
from pgdas_assisted import tax_shares

def create(c,regime):
    shares=tax_shares(c)
    if c['annex']!='III' or c['retained']!=0 or not shares or regime!='competencia':
        raise ValueError('Piloto restrito ao Anexo III sem retenção, regime competência confirmado')
    if not re.fullmatch(r'\d{14}',c['cnpj']) or not re.fullmatch(r'(0[1-9]|1[0-2])/2026',c['period']):
        raise ValueError('Identidade ou competência inválida')
    if active():raise ValueError('Já existe pacote ativo; encerre antes de criar outro')
    job={'id':uuid.uuid4().hex,'cnpj':c['cnpj'],'period':c['period'],'regime':regime,'annex':'III','revenue':str(c['revenue']),'das':str(c['das']),'shares':{k:str(v[1]) for k,v in shares.items()},'expires':time.time()+900,'mode':'pilot'}
    write(root()/'job.json',job)
    return job

def active():
    try:
        j=json.loads((root()/'job.json').read_text(encoding='utf-8'))
        if time.time()>=j['expires']:return None
        return j
    except (OSError,ValueError,KeyError,TypeError):return None

def cancel():
    (root()/'job.json').unlink(missing_ok=True)

def progress(token,stage):
    j=active()
    if not j or token!=j['id'] or stage not in ('received','profile-confirmed','profile-required','pgdas-opened','manual-check','blocked','paused','cancelled'):return False
    write(root()/'job-status.json',{'id':token,'stage':stage,'time':time.time()})
    return True

def status(token):
    try:
        s=json.loads((root()/'job-status.json').read_text(encoding='utf-8'))
        return s if s['id']==token else None
    except (OSError,ValueError,KeyError):return None
