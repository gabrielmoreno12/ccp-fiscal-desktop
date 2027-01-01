"""Local reporting only. Nothing in this module authorizes a fiscal operation."""
from contextlib import closing
from decimal import Decimal, InvalidOperation
import re
import time
import unicodedata

import bridge_monitor as journal

AVAILABLE = 'Disponível para envio de DAS'
STATES = {AVAILABLE:'Disponível', 'Pendente':'Pendente', 'Divergência':'Divergência',
          'Bloqueado':'Bloqueado', 'Sem conferência':'Sem conferência'}
PERIOD = re.compile(r'(0[1-9]|1[0-2])/([0-9]{4})')
METRICS = {'sn':'Receita SN', 'das':'DAS proposto', 'normal':'Faturamento NFS-e',
           'issued':'NFS-e emitidas', 'gap':'Diferença absoluta de DAS'}


def amount(value):
    try:
        n = Decimal(str(value))
        if n.is_finite() and 0 <= n < 10**20 and n == n.quantize(Decimal('.01')):
            return n
    except (InvalidOperation, ValueError):
        pass
    return None


def save_invoices(result):
    """One last complete production snapshot per issuer/month, never individual invoices."""
    if result.get('env') != 'Produção' or result.get('complete') is not True:
        return
    period = f"{result['month']:02d}/{result['year']:04d}"
    key = result['cnpj']+'|'+period
    counts = result['counts']
    rows = result['rows']
    retained = sum(1 for row in rows if row['classification']=='NORMAL' and row.get('iss_retention')=='SIM')
    with closing(journal.connect()) as db, db:
        if result.get('download') and 'imported' in result:
            db.execute('INSERT OR REPLACE INTO stats_xml VALUES(?,?)',(key,result['imported']))
        db.execute('''INSERT OR REPLACE INTO stats_nfse
            (key,name,normal,issued,valid,cancelled,retained,stamp) VALUES(?,?,?,?,?,?,?,?)''',
            (key, result.get('company',''), str(result['totals']['NORMAL']), len(rows),
             counts['NORMAL'], counts['CANCELADA'], retained, time.time()))


def period_index(period):
    month, year = period.split('/')
    return int(year)*12 + int(month)-1


def previous_six(period):
    end = period_index(period)
    return [f'{i%12+1:02d}/{i//12:04d}' for i in range(end-5,end+1)]


def read_data(registry_path, *, period=None):
    """Read outside the GUI thread. Older audit rows may only have a proposed amount."""
    import registry
    try:
        aliases = {e['cnpj']:e['alias'] for e in registry.load(registry_path) if e['cnpj']}
    except (OSError, KeyError, ValueError, TypeError):
        aliases = {}
    records = {}

    def row(key, name):
        cnpj, _, period = key.partition('|')
        if not re.fullmatch('[0-9]{14}',cnpj) or not PERIOD.fullmatch(period):
            return None
        name=re.sub(r'^RELATORIO[ _-]+SN[ _-]+','',name or '',flags=re.I)
        r = records.setdefault(key,dict(cnpj=cnpj, period=period, status='Sem conferência',
                                         name=aliases.get(cnpj) or name or cnpj))
        if r['name']==cnpj and name:
            r['name']=name
        return r

    with closing(journal.connect()) as db:
        db.execute('BEGIN')
        # Composite keys are CNPJ (14 digits), a separator, then MM/YYYY.
        params = () if period is None else (period,)
        audit_filter = '' if period is None else ' WHERE substr(a.key,16) = ?'
        nfse_filter = '' if period is None else ' WHERE substr(key,16) = ?'
        doc_filter = '' if period is None else ' WHERE period = ?'
        for key,name,das,status,sn,declared in db.execute('''
                SELECT a.key,a.name,a.das,a.status,d.revenue,d.declared
                FROM audit a LEFT JOIN stats_das d ON a.key=d.key AND a.stamp=d.stamp''' + audit_filter, params):
            r = row(key,name)
            if r is None:
                continue
            r.update(status=status, das=amount(das), sn=amount(sn), declared=amount(declared))
            if r['das'] is not None and r['declared'] is not None:
                r['diff']=r['das']-r['declared']
                r['gap']=abs(r['diff'])
        for key,name,total,issued,valid,cancelled,retained,stamp in db.execute('SELECT * FROM stats_nfse' + nfse_filter, params):
            r = row(key,name)
            if r is not None:
                r.update(normal=amount(total), issued=issued, valid=valid, cancelled=cancelled,
                         retained=retained, stamp=stamp)
        # Never pair a receipt and a guide from different attempts.
        jobs = {}
        for job,kind,cnpj,period,das,path,name in db.execute('''
                SELECT job,kind,cnpj,period,das,path,company FROM documents''' + doc_filter + ' ORDER BY stamp DESC,job', params):
            key=cnpj+'|'+period
            r=row(key,name)
            if r is None or jobs.setdefault(key,(job,das))!=(job,das):
                continue
            if kind in ('receipt','guide') and path:
                r['package']=job
                r['package_das']=amount(das)
                r.setdefault('paths',{})[kind]=path
    periods={}
    for r in records.values():
        periods.setdefault(r['period'],[]).append(r)
    return periods


def normalized(text):
    return ''.join(ch for ch in unicodedata.normalize('NFD',text.casefold())
                   if not unicodedata.combining(ch))


def filtered(rows,query='',status=''):
    term=normalized(query.strip())
    digits=re.sub('[./ -]','',term)
    return [r for r in rows if (not status or r['status']==status)
            and (term in normalized(r['name']) or (digits.isdigit() and digits in r['cnpj']))]


def total(rows,key):
    values=[r[key] for r in rows if r.get(key) is not None]
    return sum(values) if values else None


def top(rows,key):
    return sorted((r for r in rows if r.get(key) is not None),
                  key=lambda r:(-r[key],r['name'].casefold(),r['cnpj']))[:5]
