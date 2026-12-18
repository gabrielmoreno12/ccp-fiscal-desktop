"""Single active, expiring PGDAS pilot package; no transmission authorization."""
import re, time, uuid, json
from decimal import Decimal
from bridge_control import root, write
from pgdas_assisted import tax_shares
from bridge_monitor import safe_event

def create(c,regime):
    shares=tax_shares(c)
    if c['annex']!='III' or c['retained']!=0 or not shares or regime!='competencia':
        raise ValueError('Piloto restrito ao Anexo III sem retenção, regime competência confirmado')
    if not re.fullmatch(r'\d{14}',c['cnpj']) or not re.fullmatch(r'(0[1-9]|1[0-2])/2026',c['period']):
        raise ValueError('Identidade ou competência inválida')
    if active():raise ValueError('Já existe pacote ativo; encerre antes de criar outro')
    job={'id':uuid.uuid4().hex,'cnpj':c['cnpj'],'period':c['period'],'regime':regime,'regime_verified':False,'annex':'III','revenue':str(c['revenue']),'das':str(c['das']),'shares':{k:str(v[1]) for k,v in shares.items()},'expires':time.time()+900,'mode':'pilot'}
    write(root()/'job.json',job)
    safe_event('Pacote criado',job['cnpj']+' | '+job['period'],job['id'])
    return job

def active():
    try:
        j=json.loads((root()/'job.json').read_text(encoding='utf-8'))
        if time.time()>=j['expires']:return None
        return j
    except (OSError,ValueError,KeyError,TypeError):return None

def cancel():
    j=active()
    (root()/'job.json').unlink(missing_ok=True)
    if j:safe_event('Pacote encerrado','Encerrado no Desktop',j['id'])

def progress(token,stage):
    j=active()
    if not j or token!=j['id'] or stage not in ('received','profile-confirmed','profile-required','pgdas-opened','manual-check','blocked','paused','cancelled'):return False
    previous=status(token)
    if not previous or previous.get('stage')!=stage:safe_event(stage,j['cnpj']+' | '+j['period'],token)
    write(root()/'job-status.json',{'id':token,'stage':stage,'time':time.time()})
    return True

def status(token):
    try:
        s=json.loads((root()/'job-status.json').read_text(encoding='utf-8'))
        return s if s['id']==token else None
    except (OSError,ValueError,KeyError):return None

def automatic_review(c):
    """Eligibility for navigation-only pilot; never authorizes a declaration."""
    if not c:raise ValueError('Selecione uma empresa')
    from pgdas_assisted import candidate
    if candidate(c['report'])!=c:raise ValueError('Conferência fiscal inconsistente')
    if c['annex']!='III' or c['retained']!=0:raise ValueError('Anexo ou retenção fora do piloto')
    shares=tax_shares(c)
    if not shares:raise ValueError('Partilha incompleta ou divergente')
    fields=dict(line.split(': ',1) for line in c['report'].splitlines() if ': ' in line)
    if fields.get('ISS nos XMLs')!='Sem retenção explícita':raise ValueError('Consulte NFS-e: retenção não comprovada')
    if any(line.startswith('Atenção:') for line in c['report'].splitlines()):raise ValueError('Competência das notas não conciliada')
    if fields.get('Base do DAS Proposto')!='receita NFS-e; RBT12 informado pelo Domínio.':raise ValueError('Execute conferência DAS com consulta NFS-e completa')
    for key,expected in [('Receita NFS-e',c['revenue']),('Diferença receita',Decimal(0)),('Diferença receita retida',Decimal(0)),('Receita com ISS retido (NFS-e)',Decimal(0)),('Diferença DAS',Decimal(0))]+[('NFS-e '+k,v[1]) for k,v in shares.items()]:
        try:actual=Decimal(fields[key])
        except (KeyError,ArithmeticError,ValueError):raise ValueError('Evidência ausente: '+key)
        if not actual.is_finite() or actual!=expected:raise ValueError('Divergência: '+key)
    return True
