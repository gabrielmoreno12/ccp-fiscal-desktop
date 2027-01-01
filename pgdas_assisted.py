"""Local assisted PGDAS workflow; never accesses or submits portal data."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from exercises import approved_period

ECAC="https://cav.receita.fazenda.gov.br/autenticacao/login"

def parse_money(value):
    value=value.strip()
    if not re.fullmatch(r'(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{1,2})?',value):
        raise ValueError("Informe um valor em reais, por exemplo 504,00")
    return Decimal(value.replace('.','').replace(',','.')).quantize(Decimal('.01'))

MANUAL_SOURCE='Relatório SN do Domínio (manual)'

def candidate(report):
    from pgdas_adjustment import MARKER
    if MARKER in report:
        try:
            from pgdas_adjustment import candidate as adjusted_candidate
            return adjusted_candidate(report)
        except (ValueError,ArithmeticError,KeyError):return None
    fields=dict(line.split(': ',1) for line in report.splitlines() if ': ' in line)
    try:
        if not re.fullmatch(r'\d{14}',fields['CNPJ']) or not approved_period(fields['Competência']):
            return None
        sn=Decimal(fields['DAS Domínio']); proposed=Decimal(fields['DAS calculado']); revenue=Decimal(fields['Receita Domínio'])
        if not all(x.is_finite() and x>=0 and x==x.quantize(Decimal('.01')) for x in (sn,proposed,revenue)) or sn!=proposed:
            return None
        if any(Decimal(fields[k])!=0 for k in ('Diferença receita','Diferença receita retida') if k in fields):
            return None
        annex=fields.get('Anexo')
        if revenue == 0:
            source = 'SAT-SC' if annex == 'I' else 'NFS-e'
            if (annex not in ('Não aplicável','I','III') or sn != 0
                    or fields.get('Sem movimento confirmado') != source
                    or any(Decimal(fields[k]) != 0 for k in ('Receita '+source,'Diferença receita','Diferença DAS'))
                    or any(line.startswith(('Atenção:', 'Apuração bloqueada:', 'REVISÃO MANUAL')) for line in report.splitlines())):
                return None
        elif annex not in ('I','III') or 'Sem movimento confirmado' in fields:return None
        retained=Decimal(fields.get('Receita com ISS retido (SN)','0'))
        if not retained.is_finite() or not 0<=retained<=revenue:return None
        manual=fields.get('Base do DAS Proposto')==MANUAL_SOURCE
        if manual and (annex!='I' or revenue<=0 or retained):return None
        return dict(**({'manualSN':True,'missingSAT':fields.get('SAT-SC manual')=='ausente'} if manual else {}),noMovement=revenue==0,cnpj=fields['CNPJ'],period=fields['Competência'],annex=annex, revenue=revenue,retained=retained,das=sn,report=report,fingerprint=hashlib.sha256(report.encode()).hexdigest())
    except (KeyError,ArithmeticError,ValueError):
        return None

def tax_shares(c):
    """Return complete consistent expected shares, or None."""
    if c.get('adjustedRevenue'):
        from pgdas_adjustment import calculated
        try:return {name:(value,value) for name,value in calculated(c['report'])['amounts'].items()}
        except (ValueError,ArithmeticError,KeyError):return None
    names=('IRPJ','CSLL','COFINS','PIS','CPP','ISS' if c['annex']!='I' else 'ICMS')
    values={}
    try:
        for line in c['report'].splitlines():
            m=re.fullmatch(r'(IRPJ|CSLL|COFINS|PIS|CPP|ISS|ICMS): CCP (\S+) \| Domínio (\S+) \| Diferença (\S+)',line)
            if not m:continue
            name=m[1]
            if name in values or name not in names:return None
            proposed,sn,diff=map(Decimal,m.groups()[1:])
            if not all(v.is_finite() for v in (proposed,sn,diff)) or min(proposed,sn)<0 or proposed!=sn or diff!=0:return None
            values[name]=(sn,proposed)
        if set(values)!=set(names) or sum(v[0] for v in values.values())!=c['das']:return None
        return {name:values[name] for name in names}
    except (ArithmeticError,ValueError):return None

def shares_match(c,official):
    expected=tax_shares(c)
    return bool(expected and set(official)==set(expected) and all(official[k]==v[1] for k,v in expected.items()))

class History:
    def __init__(self,path):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS assisted (cnpj TEXT, period TEXT, fingerprint TEXT, official TEXT, transmitted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(cnpj,period))')
            db.execute('BEGIN IMMEDIATE')
            columns={row[1] for row in db.execute('PRAGMA table_info(assisted)')}
            if 'shares' not in columns:db.execute("ALTER TABLE assisted ADD COLUMN shares TEXT NOT NULL DEFAULT '{}'")
    def get(self,c):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute('SELECT fingerprint,official,transmitted,shares FROM assisted WHERE cnpj=? AND period=?',(c['cnpj'],c['period'])).fetchone()
    def save(self,c,official,transmitted=False,shares=None):
        if not official.is_finite() or official<0 or (transmitted and official!=c['das']):raise ValueError("Valor inválido ou divergente")
        if shares is not None and transmitted and not shares_match(c,shares):raise ValueError("Partilha tributária divergente ou incompleta")
        with closing(sqlite3.connect(self.path)) as db, db:
            old=db.execute('SELECT transmitted FROM assisted WHERE cnpj=? AND period=?',(c['cnpj'],c['period'])).fetchone()
            if old and old[0]:raise ValueError("Transmissão já registrada; revisão manual necessária")
            db.execute('INSERT OR REPLACE INTO assisted (cnpj,period,fingerprint,official,transmitted,shares) VALUES (?,?,?,?,?,?)',(c['cnpj'],c['period'],c['fingerprint'],str(official),int(transmitted),json.dumps({k:str(v) for k,v in (shares or {}).items()})))
