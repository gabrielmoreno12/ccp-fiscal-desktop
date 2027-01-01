"""Opt-in Domínio revenue. Review is specific to an immutable conference."""
from contextlib import closing
from decimal import Decimal
from pathlib import Path
import time

import bridge_monitor as journal
from bridge_control import root
from das_tax import calculate_commerce
from pgdas_assisted import MANUAL_SOURCE as SOURCE, candidate, tax_shares
import registry

SCHEMA="""CREATE TABLE IF NOT EXISTS manual_approvals (
    cnpj TEXT, period TEXT, fingerprint TEXT, stamp REAL, PRIMARY KEY(cnpj,period))"""


def enabled(base,cnpj):
    rows=registry.load(Path(base)/'empresas.json')
    return any(r['cnpj']==cnpj and r.get('manual_sn')=='sim' for r in rows)


def service_conflict(cached,cnpj,period):
    month,year=map(int,period.split('/'))
    for item in cached:
        if not isinstance(item,dict) or item.get('env')!='Produção':continue
        if (item.get('cnpj'),item.get('year'),item.get('month'))!=(cnpj,year,month):continue
        counts=item.get('counts') or {}
        if (counts.get('NORMAL') or counts.get('A CONFERIR') or item.get('failures')
                or Decimal(str((item.get('totals') or {}).get('NORMAL',0)))!=0
                or any(n.get('classification')=='NORMAL' for n in item.get('rows') or [])):
            return True
    return False


def evidence_state(evidence):
    if evidence['missing']:return 'ausente'
    if (evidence['complete'] and evidence['sales']==0 and not evidence['review']
            and not evidence['sale_notes']):return 'zerado'
    return 'incompatível'


def current(c):
    from sat import read_cache
    month,year=c['period'].split('/')
    base=root().parent
    if not enabled(base,c['cnpj']):return False
    evidence=read_cache(base,c['cnpj'],year+'-'+month)
    return evidence_state(evidence)==('ausente' if c.get('missingSAT') else 'zerado')


def propose(lines,evidence):
    state=evidence_state(evidence)
    if state=='incompatível':raise ValueError('Consulta SAT-SC incompatível.')
    return [line.replace('Diferença receita: ','Diferença entre notas e SN: ') for line in lines]+[
        'Base do DAS Proposto: '+SOURCE,'SAT-SC manual: '+state,
        'Faturamento manual: aprovação por competência obrigatória.']


def verify(c):
    if not c or not c.get('manualSN') or c['annex']!='I' or c['noMovement'] or c['retained'] or c['das']<=0:
        raise ValueError('Receita manual exige movimento tributável sem retenção.')
    lines=c['report'].splitlines()
    if any(line.startswith(('Atenção:', 'Apuração bloqueada:', 'REVISÃO MANUAL','Fator R:', 'Atividade mista:')) for line in lines):
        raise ValueError('Segregação ou pendência incompatível com receita manual.')
    fields=dict(line.split(': ',1) for line in lines if ': ' in line)
    try:
        if c.get('missingSAT'):
            valid='Receita SAT-SC' not in fields and 'Diferença entre notas e SN' not in fields
        else:
            valid=(fields.get('SAT-SC manual')=='zerado' and Decimal(fields['Receita SAT-SC'])==0
                   and Decimal(fields['Diferença entre notas e SN'])==-c['revenue'])
        if not valid or Decimal(fields['Diferença DAS'])!=0:
            raise ValueError('Confira os valores do relatório SN e das notas.')
        calc=calculate_commerce(c['revenue'],Decimal(fields['RBT12']),int(c['period'][-4:]))
    except (KeyError,ArithmeticError) as exc:
        raise ValueError('Evidência fiscal incompleta.') from exc
    shares=tax_shares(c)
    if not shares or calc['total']!=c['das'] or calc['amounts']!={k:v[1] for k,v in shares.items()}:
        raise ValueError('Partilha ou total do Domínio incompatível com o cálculo CCP.')
    if not current(c):raise ValueError('Cadastro ou consulta SAT-SC mudou. Refaça a conferência.')


def approved(c):
    with closing(journal.connect(max_wait=journal.UI_MAX_WAIT)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='manual_approvals'").fetchone():return False
        return bool(db.execute('SELECT 1 FROM manual_approvals WHERE cnpj=? AND period=? AND fingerprint=?',
                               (c['cnpj'],c['period'],c['fingerprint'])).fetchone())


def review(report,accept,*,confirm_no_notes=False):
    c=candidate(report)
    verify(c)
    if accept and c.get('missingSAT') and confirm_no_notes is not True:
        raise ValueError('Consulta SAT-SC ausente. Confirme a ausência de notas.')
    with closing(journal.connect(max_wait=journal.UI_MAX_WAIT)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute(SCHEMA)
        key=c['cnpj'],c['period']
        db.execute('DELETE FROM manual_approvals WHERE cnpj=? AND period=?',key)
        if accept:
            db.execute('INSERT INTO manual_approvals VALUES(?,?,?,?)',(*key,c['fingerprint'],time.time()))
        stage='Receita manual aprovada' if accept else 'Aprovação manual revogada'
        detail=f"{c['cnpj']} | {c['period']} | Anexo {c['annex']} | Receita {c['revenue']} | DAS {c['das']}"
        if c.get('missingSAT') and accept:detail+=' | SAT-SC ausente, operador confirmou ausência de notas'
        db.execute('INSERT INTO events(stamp,job,stage,detail) VALUES(?,?,?,?)',(time.time(),c['fingerprint'][:32],stage,detail))


def forget(cnpj):
    with closing(journal.connect(max_wait=journal.UI_MAX_WAIT)) as db,db:
        db.execute(SCHEMA)
        db.execute('DELETE FROM manual_approvals WHERE cnpj=?',(cnpj,))


def revoke_period(cnpj,period):
    with closing(journal.connect(max_wait=journal.UI_MAX_WAIT)) as db,db:
        db.execute(SCHEMA)
        db.execute('DELETE FROM manual_approvals WHERE cnpj=? AND period=?',(cnpj,period))
        db.execute('INSERT INTO events(stamp,job,stage,detail) VALUES(?,?,?,?)',
                   (time.time(),'','Receita original restaurada',cnpj+' | '+period))
