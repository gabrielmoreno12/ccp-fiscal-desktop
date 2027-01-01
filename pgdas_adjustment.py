"""Explicit operator revenue adjustment; original SN and notes remain intact."""
from decimal import Decimal
import hashlib
import re
from contextlib import closing

from exercises import approved_period
from das_tax import calculate, calculate_commerce, check_iss_distribution
import bridge_monitor as journal

MARKER = '\nReceita informada manualmente: '
ANNEX = 'Anexo para receita informada'
SOURCE = 'Receita informada pelo operador'


def original(report):
    return report.split(MARKER, 1)[0].split('\nPendência: ', 1)[0]


def fields(report):
    return dict(line.split(': ', 1) for line in original(report).splitlines() if ': ' in line)


def monetary(value):
    amount=Decimal(value)
    if (not amount.is_finite() or amount<0 or amount>Decimal('9999999999999.99')
            or amount!=amount.quantize(Decimal('.01'))):
        raise ValueError('Informe uma receita não negativa com até duas casas decimais.')
    return amount.quantize(Decimal('.01'))


def proposal(report, amount, annex):
    base=original(report)
    data=fields(base)
    amount=monetary(amount)
    if not re.fullmatch(r'\d{14}', data.get('CNPJ','')) or not re.fullmatch(r'(0[1-9]|1[0-2])/\d{4}',data.get('Competência','')):
        raise ValueError('Empresa ou competência inválida.')
    initial=data.get('Anexo','Não aplicável')
    if initial not in ('Não aplicável','') and annex!=initial:
        raise ValueError('Anexo do relatório não pode ser alterado nesta edição.')
    if initial in ('Não aplicável','') and annex not in ('I','III','Não aplicável'):
        raise ValueError('Anexo inválido.')
    return base+MARKER+format(amount,'.2f')+'\n'+ANNEX+': '+annex


def read(report):
    if MARKER not in report:return None
    base,tail=report.split(MARKER,1)
    lines=tail.splitlines()
    if len(lines)!=2 or not lines[1].startswith(ANNEX+': '):
        raise ValueError('Edição de receita inválida.')
    amount=monetary(lines[0])
    annex=lines[1][len(ANNEX)+2:]
    if proposal(base,amount,annex)!=report:raise ValueError('Edição de receita inconsistente.')
    return amount,annex


def calculated(report):
    """Calculate only tax situations that the existing Bridge handles."""
    amount,annex=read(report)
    data=fields(report)
    raw=original(report)
    if not approved_period(data.get('Competência')):
        raise ValueError('Competência sem tabela homologada.')
    if ('Apuração bloqueada:' in raw or 'Atividade mista:' in raw or ('Fator R:' in raw and (data.get('Fator R') != 'sujeito conforme relatório SN' or annex != 'III'))
            or Decimal(data.get('Receita com ISS retido (SN)','0'))!=0
            or data.get('ISS nos XMLs')=='Retenção identificada'):
        raise ValueError('A receita foi registrada; a segregação tributária exige apuração manual.')
    if amount and annex not in ('I','III'):
        raise ValueError('Selecione o anexo para calcular a receita informada.')
    rbt=monetary(data['RBT12'])
    year=int(data['Competência'][-4:])
    if not amount and annex=='Não aplicável':
        annex='III'
    result=(calculate_commerce if annex=='I' else calculate)(amount,rbt,year)
    if annex=='III':check_iss_distribution(amount,rbt,result['amounts'])
    if amount and result['total']<=0:
        raise ValueError('Receita positiva sem DAS calculado exige conferência manual.')
    return result


def candidate(report):
    amount,annex=read(report)
    data=fields(report)
    calc=calculated(report)
    return dict(adjustedRevenue=True,noMovement=amount==0,cnpj=data['CNPJ'],
                period=data['Competência'],annex=annex,revenue=amount,retained=Decimal(0),
                das=calc['total'],report=report,fingerprint=hashlib.sha256(report.encode()).hexdigest())


def approve(report, *, confirmed=False):
    """Save explicit approval without changing imported evidence."""
    if confirmed is not True:raise ValueError('Confirme a receita informada.')
    from pgdas_manual import SCHEMA
    c=None
    amount,annex=read(report)
    data=fields(report)
    try:c=candidate(report)
    except (ValueError,ArithmeticError,KeyError):pass
    with closing(journal.connect(max_wait=journal.UI_MAX_WAIT)) as db,db:
        db.execute('BEGIN IMMEDIATE')
        db.execute(SCHEMA)
        key=data['CNPJ'],data['Competência']
        db.execute('DELETE FROM manual_approvals WHERE cnpj=? AND period=?',key)
        if c:
            import time
            db.execute('INSERT INTO manual_approvals VALUES(?,?,?,?)',(*key,c['fingerprint'],time.time()))
        import time
        db.execute('INSERT INTO events(stamp,job,stage,detail) VALUES(?,?,?,?)',
                   (time.time(),hashlib.sha256(report.encode()).hexdigest()[:32],
                    'Receita informada pelo operador',
                    f"{key[0]} | {key[1]} | SN {data.get('Receita Domínio','—')} | Informada {amount:.2f} | Anexo {annex} | "+('Aprovada' if c else 'Conferência manual')))
    return c
