"""Local assisted PGDAS workflow; never accesses or submits portal data."""
import hashlib
import re
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

ECAC="https://cav.receita.fazenda.gov.br/autenticacao/login"

def parse_money(value):
    value=value.strip()
    if not re.fullmatch(r'(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{1,2})?',value):
        raise ValueError("Informe um valor em reais, por exemplo 504,00")
    return Decimal(value.replace('.','').replace(',','.')).quantize(Decimal('.01'))

def candidate(report):
    fields=dict(line.split(': ',1) for line in report.splitlines() if ': ' in line)
    try:
        if not re.fullmatch(r'\d{14}',fields['CNPJ']) or not re.fullmatch(r'(?:0[1-9]|1[0-2])/2026',fields['Competência']):
            return None
        sn=Decimal(fields['DAS Domínio']); proposed=Decimal(fields['DAS calculado']); revenue=Decimal(fields['Receita Domínio'])
        if not all(x.is_finite() and x>=0 and x==x.quantize(Decimal('.01')) for x in (sn,proposed,revenue)) or sn!=proposed:
            return None
        if any(Decimal(fields[k])!=0 for k in ('Diferença receita','Diferença receita retida') if k in fields):
            return None
        annex=fields.get('Anexo')
        if annex not in ('I','III') or revenue<=0:return None
        retained=Decimal(fields.get('Receita com ISS retido (SN)','0'))
        if not retained.is_finite() or not 0<=retained<=revenue:return None
        return dict(cnpj=fields['CNPJ'],period=fields['Competência'],annex=annex, revenue=revenue,retained=retained,das=sn,report=report,fingerprint=hashlib.sha256(report.encode()).hexdigest())
    except (KeyError,ArithmeticError,ValueError):
        return None

class History:
    def __init__(self,path):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS assisted (cnpj TEXT, period TEXT, fingerprint TEXT, official TEXT, transmitted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(cnpj,period))')
    def get(self,c):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute('SELECT fingerprint,official,transmitted FROM assisted WHERE cnpj=? AND period=?',(c['cnpj'],c['period'])).fetchone()
    def save(self,c,official,transmitted=False):
        if not official.is_finite() or official<0 or (transmitted and official!=c['das']):raise ValueError("Valor inválido ou divergente")
        with closing(sqlite3.connect(self.path)) as db, db:
            old=db.execute('SELECT transmitted FROM assisted WHERE cnpj=? AND period=?',(c['cnpj'],c['period'])).fetchone()
            if old and old[0]:raise ValueError("Transmissão já registrada; revisão manual necessária")
            db.execute('INSERT OR REPLACE INTO assisted VALUES (?,?,?,?,?)',(c['cnpj'],c['period'],c['fingerprint'],str(official),int(transmitted)))
