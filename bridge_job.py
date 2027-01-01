"""Expiring PGDAS jobs and persistent per-period submission guard."""
import re, time, uuid, json
from decimal import Decimal
from exercises import approved_period
from bridge_control import root, write
from pgdas_assisted import tax_shares
from bridge_monitor import safe_event
import pgdas_history as ledger

TERMINAL={'skipped','blocked','cancelled','divergent','identity','unknown','complete','existing','payroll'}

def heartbeat(job):
    path=root()/('live-'+job['id'])
    path.touch()

def desktop_ready(job):
    if not job.get('desktopRequired'):return True
    try:
        age=time.time()-(root()/('live-'+job['id'])).stat().st_mtime
        # Windows file times can sit slightly ahead of time.time(); keep the 12s stale window.
        return -2 <= age < 12
    except OSError:return False

def publish(job):
    # Serialize the final check and publication, including competing Desktop processes.
    with ledger.serialized():
        if active():raise ValueError('Já existe um envio em andamento')
        ledger.record(job,'started')
        write(root()/'job.json',job)

def create(c,regime):
    shares=tax_shares(c)
    if c['annex']!='III' or c['retained']!=0 or not shares or regime!='competencia':
        raise ValueError('Piloto restrito ao Anexo III sem retenção, regime competência confirmado')
    if not re.fullmatch(r'\d{14}',c['cnpj']) or not approved_period(c['period']):
        raise ValueError('Identidade ou competência inválida')
    if active():raise ValueError('Já existe pacote ativo; encerre antes de criar outro')
    job={'id':uuid.uuid4().hex,'cnpj':c['cnpj'],'period':c['period'],'regime':regime,'regime_verified':False,'annex':'III','revenue':str(c['revenue']),'das':str(c['das']),'shares':{k:str(v[1]) for k,v in shares.items()},'expires':time.time()+900,'mode':'pilot'}
    publish(job)
    safe_event('Pacote criado',job['cnpj']+' | '+job['period'],job['id'])
    return job

def active():
    try:
        j=json.loads((root()/'job.json').read_text(encoding='utf-8'))
        if not isinstance(j,dict) or not isinstance(j.get('expires'),(int,float)) or not time.time()<j['expires']<float('inf'):return None
        if not re.fullmatch(r'[a-f0-9]{32}',j.get('id','')) or j.get('mode') not in ('pilot','pgdas-v2','documents-only'):return None
        if not re.fullmatch(r'[0-9]{14}',j['cnpj']) or not approved_period(j['period']):return None
        if not isinstance(j.get('das'),str):return None
        return j
    except (OSError,ValueError,KeyError,TypeError):return None

def cancel():
    with ledger.serialized():
        _cancel()

def _cancel():
    j=active()
    (root()/'job.json').unlink(missing_ok=True)
    if j and (status(j['id']) or {}).get('stage') not in TERMINAL:
        # A busy monitor must never leave an operator-cancelled job live.
        import sqlite3
        try:ledger.record(j,'cancelled')
        except (sqlite3.Error,OSError):pass
    if j:
        (root()/('live-'+j['id'])).unlink(missing_ok=True)
        for kind in ('receipt','guide'):
            try:(root().parent/'bridge-staging'/(j['id']+'-'+kind+'.pdf')).unlink(missing_ok=True)
            except OSError:pass
    if j:safe_event('Pacote encerrado','Encerrado no Desktop',j['id'])

def progress(token,stage,total=None,**metadata):
    with ledger.serialized():
        return _progress(token,stage,total,**metadata)

def _progress(token,stage,total,**metadata):
    j=active()
    if not j or token!=j['id']:return False
    if j['mode'] in ('pgdas-v2','documents-only'):
        if not isinstance(stage,str) or stage not in STAGES:return False
        if stage=='complete':
            from bridge_monitor import archived_kinds, required_documents
            if archived_kinds(j)!=required_documents(j):return False
    elif stage not in ('received','profile-confirmed','profile-required','pgdas-opened','manual-check','blocked','paused','cancelled'):return False
    if not isinstance(total,str) or not re.fullmatch(r'[0-9]{1,15}\.[0-9]{2}',total):total=None
    previous=status(token)
    if previous and previous.get('stage') in TERMINAL:
        return previous['stage']==stage
    if stage in ('skipped','retry') and (j['mode']!='pgdas-v2' or lock_path(j).exists()):return False
    if stage=='sent' and (not previous or previous['stage'] not in ('submitting','sent') or not lock_path(j).exists()):return False
    ledger.record(j,stage,**metadata)
    if stage=='complete' and j.get('originalId'):
        from bridge_monitor import reconcile_recovery
        reconcile_recovery(j)
    if not previous or previous.get('stage')!=stage:safe_event(stage,j['cnpj']+' | '+j['period']+(' | DAS e-CAC '+total if total else ''),token)
    write(root()/'job-status.json',{'id':token,'stage':stage,'time':time.time(),'total':total})
    return True

def status(token):
    try:
        s=json.loads((root()/'job-status.json').read_text(encoding='utf-8'))
        return s if s['id']==token else None
    except (OSError,ValueError,KeyError,TypeError):return None

def automatic_review(c):
    """Validate the report at the fiscal audit boundary."""
    if not c:raise ValueError('Selecione uma empresa')
    from pgdas_assisted import candidate
    if candidate(c['report'])!=c:raise ValueError('Conferência fiscal inconsistente')
    if c.get('adjustedRevenue'):
        from pgdas_manual import approved
        if not approved(c):raise ValueError('Confirme a receita informada para esta competência.')
        return True
    if c.get('manualSN'):
        import pgdas_manual
        pgdas_manual.verify(c)
        if not pgdas_manual.approved(c):raise ValueError('Revise e aprove o faturamento manual desta competência.')
        return True
    if (c['annex']!='III' and not c.get('noMovement')) or c['retained']!=0:raise ValueError('Anexo ou retenção fora do piloto')
    shares=tax_shares(c)
    if not shares:raise ValueError('Partilha incompleta ou divergente')
    fields=dict(line.split(': ',1) for line in c['report'].splitlines() if ': ' in line)
    from das_tax import check_iss_distribution
    try:rbt12=Decimal(fields['RBT12'])
    except (KeyError,ArithmeticError):raise ValueError('RBT12 ausente ou inválida') from None
    if c['noMovement']:
        if not rbt12.is_finite() or rbt12 < 0:raise ValueError('RBT12 inválida')
        return True
    check_iss_distribution(c['revenue'],rbt12,{k:v[1] for k,v in shares.items()})
    if fields.get('ISS nos XMLs')!='Sem retenção explícita':raise ValueError('Consulte NFS-e: retenção não comprovada')
    if any(line.startswith('Atenção:') for line in c['report'].splitlines()):raise ValueError('Competência das notas não conciliada')
    if fields.get('Base do DAS Proposto')!='receita NFS-e; RBT12 informado pelo Domínio.':raise ValueError('Execute conferência DAS com consulta NFS-e completa')
    for key,expected in [('Receita NFS-e',c['revenue']),('Diferença receita',Decimal(0)),('Diferença receita retida',Decimal(0)),('Receita com ISS retido (NFS-e)',Decimal(0)),('Diferença DAS',Decimal(0))]+[('NFS-e '+k,v[1]) for k,v in shares.items()]:
        try:actual=Decimal(fields[key])
        except (KeyError,ArithmeticError,ValueError):raise ValueError('Evidência ausente: '+key)
        if not actual.is_finite() or actual!=expected:raise ValueError('Divergência: '+key)
    return True

AVAILABLE = 'Disponível para envio de DAS'
STAGES = {'skipped','retry','sent','received','profile','period','revenue','activity','allocation','summary',
          'divergent','submitting','confirmed','documents','complete','unknown',
          'blocked','paused','cancelled','waiting','captcha','existing','payroll','identity'}

def lock_path(c):
    return root() / ('envio-'+c['cnpj']+'-'+c['period'].replace('/','-')+'.json')

def eligible(report, test_mode=False):
    from pgdas_assisted import candidate, History
    c = candidate(report)
    automatic_review(c)
    if 'Fator R:' in report:
        factors = [line for line in report.splitlines() if line.startswith('Fator R:')]
        if factors != ['Fator R: sujeito conforme relatório SN'] or c['annex'] != 'III':
            raise ValueError('Confira a identificação do Fator R no relatório SN')
    if 'Atividade mista:' in report or ('REVISÃO MANUAL OBRIGATÓRIA' in report and not c.get('adjustedRevenue')) or (c['das']<=0 and not c['noMovement']):
        raise ValueError('Segregação ou DAS fora do escopo')
    old = History(root().parent/'pgdas_assisted.sqlite3').get(c)
    lock=lock_path(c)
    # A confirmed repeat moves the previous lock aside. Cancellation, expiry
    # or a crash before reserve() must not erase its production effect.
    if not test_mode and (lock.exists() or old and old[2] or any(lock.parent.glob(lock.stem+'-historico-*.json'))):
        raise ValueError('Envio já registrado ou aguardando confirmação')
    return c

def dispatch(report, test_mode=False, confirm_repeat=False, company_name='', *, before_publish=None, desktop_required=False):
    c = eligible(report, test_mode=test_mode)
    if active():
        raise ValueError('Já existe um envio em andamento')
    if test_mode:
        # Recheck production eligibility. Releasing a previous attempt needs
        # explicit confirmation for this company and competence.
        try:
            eligible(report)
        except ValueError as exc:
            if str(exc) != 'Envio já registrado ou aguardando confirmação':
                raise
            if not confirm_repeat:
                raise ValueError('Confirme a repetição desta empresa antes de enviar')
            previous=lock_path(c)
            if previous.exists():
                backup=previous.with_name(previous.stem+'-historico-'+uuid.uuid4().hex+'.json')
                previous.rename(backup)
    job = dict(id=uuid.uuid4().hex, mode='pgdas-v2', cnpj=c['cnpj'], companyName=str(company_name)[:160], period=c['period'],
               regime='competencia', annex=c['annex'], noMovement=c['noMovement'], factor='Fator R:' in report and not c['noMovement'], allowRectification=True,
               revenue=format(c['revenue'],'.2f'), das=format(c['das'],'.2f'),
               expires=time.time()+900, fingerprint=c['fingerprint'])
    if c.get('adjustedRevenue'):
        job['adjustedRevenue']=True
        if c['annex']=='I':job['icms']=format(tax_shares(c)['ICMS'][1],'.2f')
    if c.get('manualSN'):
        job.update(manualSN=True,missingSAT=c['missingSAT'],icms=format(tax_shares(c)['ICMS'][1],'.2f'))
    if desktop_required:
        job['desktopRequired']=True
        heartbeat(job)
    if before_publish is not None:
        before_publish(job)
    publish(job)
    safe_event('Envio solicitado',job['cnpj']+' | '+job['period'],job['id'])
    return job

def reserve(token, total):
    with ledger.serialized():
        return _reserve(token,total)

def _reserve(token, total):
    """One durable attempt per CNPJ/period, even after a crash or an expired job."""
    job=active()
    if not job or not desktop_ready(job) or job['mode']!='pgdas-v2' or token!=job['id'] or total!=job['das']:
        return False
    if job.get('adjustedRevenue'):
        from pgdas_manual import approved
        if not approved(job):return False
    if job.get('manualSN'):
        import pgdas_manual
        if not pgdas_manual.current(job) or not pgdas_manual.approved(job):return False
    last=status(token) or {}
    if last.get('stage')!='summary' or last.get('total')!=total:
        return False
    try:
        with lock_path(job).open('x',encoding='utf-8') as f:
            json.dump({'id':token,'das':total,'time':time.time(),'fingerprint':job['fingerprint']},f)
    except FileExistsError:
        return False
    return _progress(token,'submitting',total)

def documents_only(c,name,*,desktop_required=False,receipt_folder=None):
    if active():raise ValueError('Existe um pacote ativo')
    lock=json.loads(lock_path(c).read_text(encoding='utf-8'))
    if lock.get('das')!=format(c['das'],'.2f'):raise ValueError('DAS diferente da tentativa anterior')
    if not re.fullmatch('[a-f0-9]{32}',lock.get('id','')) or lock.get('fingerprint',c['fingerprint'])!=c['fingerprint']:
        raise ValueError('Relatório diferente da tentativa original')
    job=dict(id=uuid.uuid4().hex,originalId=lock['id'],mode='documents-only',cnpj=c['cnpj'],period=c['period'],
             companyName=name,regime='competencia',annex=c['annex'],noMovement=c['noMovement'],factor=False,allowRectification=False,
             revenue=format(c['revenue'],'.2f'),das=lock['das'],expires=time.time()+900,fingerprint=c['fingerprint'])
    if desktop_required:
        job['desktopRequired']=True
        heartbeat(job)
    if c.get('adjustedRevenue'):
        job['adjustedRevenue']=True
        if c['annex']=='I':job['icms']=format(tax_shares(c)['ICMS'][1],'.2f')
    if c.get('manualSN'):
        job.update(manualSN=True,missingSAT=c['missingSAT'],icms=format(tax_shares(c)['ICMS'][1],'.2f'))
    if receipt_folder and not c['noMovement'] and lock.get('fingerprint') == c['fingerprint']:
        from bridge_monitor import reuse_receipt
        job['reuseReceipt'] = reuse_receipt(job,receipt_folder)
    publish(job)
    safe_event('Somente documentos',c['cnpj']+' | '+c['period'],job['id'])
    return job

