"""Local monitoring journal; no portal commands."""
import os, sqlite3, time, json
from pathlib import Path
from contextlib import closing
from bridge_control import root
from archive_checks import accessible, inspect_pair

def connect():
    db=sqlite3.connect(root()/'monitor.sqlite3',timeout=3)
    try:
        return initialize(db)
    except Exception:
        db.close()
        raise

def initialize(db):
    db.execute('CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, stamp REAL, job TEXT, stage TEXT, detail TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS documents (job TEXT, kind TEXT, cnpj TEXT, period TEXT, das TEXT, path TEXT, stamp REAL, PRIMARY KEY(job,kind))')
    db.execute('CREATE INDEX IF NOT EXISTS documents_by_stamp ON documents(stamp DESC,job,kind)')
    db.execute('CREATE TABLE IF NOT EXISTS annotations (job TEXT PRIMARY KEY, label TEXT, state TEXT)')
    if 'company' not in {r[1] for r in db.execute('PRAGMA table_info(documents)')}:
        db.execute('BEGIN IMMEDIATE')
        if 'company' not in {r[1] for r in db.execute('PRAGMA table_info(documents)')}:
            db.execute("ALTER TABLE documents ADD COLUMN company TEXT DEFAULT ''")
    db.execute('CREATE TABLE IF NOT EXISTS audit (key TEXT PRIMARY KEY, name TEXT, das TEXT, status TEXT, stamp REAL)')
    db.execute('CREATE TABLE IF NOT EXISTS stats_das (key TEXT PRIMARY KEY, revenue TEXT, declared TEXT, stamp REAL)')
    db.execute('CREATE TABLE IF NOT EXISTS stats_xml (key TEXT PRIMARY KEY, exported INTEGER)')
    db.execute('CREATE TABLE IF NOT EXISTS stats_nfse (key TEXT PRIMARY KEY, name TEXT, normal TEXT, issued INTEGER, valid INTEGER, cancelled INTEGER, retained INTEGER, stamp REAL)')
    db.commit()
    return db

def annotations():
    with closing(connect()) as db:
        return {job:dict(label=label,state=state) for job,label,state in db.execute('SELECT job,label,state FROM annotations')}

def annotate(job,label,state):
    import re
    if not isinstance(job,str) or not (re.fullmatch(r'[a-f0-9]{32}',job) or re.fullmatch(r'\d{14}\|(?:0[1-9]|1[0-2])/\d{4}',job)):
        raise ValueError('Registro inválido')
    if state not in ('Automática','Em revisão','Refazer','Arquivado','Pendente','Bloqueado','Disponível para envio de DAS'):raise ValueError('Situação inválida')
    with closing(connect()) as db, db:
        if label is None:
            db.execute("INSERT INTO annotations VALUES (?,'',?) ON CONFLICT(job) DO UPDATE SET state=excluded.state",(job,state))
        else:
            db.execute('INSERT OR REPLACE INTO annotations VALUES (?,?,?)',(job,str(label)[:120],state))

def record_document(job,kind,path):
    record_documents(job,{kind:path})

def record_documents(job,files):
    """Commit a recovered pair together so a failed write cannot mix revisions."""
    if not files or not set(files)<={'receipt','guide'}:raise ValueError('Tipo inválido')
    stamp=time.time()
    with closing(connect()) as db, db:
        db.executemany('INSERT OR REPLACE INTO documents (job,kind,cnpj,period,das,path,stamp,company) VALUES (?,?,?,?,?,?,?,?)',
                       [(job['id'],kind,job['cnpj'],job['period'],job['das'],str(path),stamp,job.get('companyName',''))
                        for kind,path in files.items()])

def archived_kinds(job):
    with closing(connect()) as db:
        rows=db.execute('SELECT kind,path FROM documents WHERE job=? AND cnpj=? AND period=? AND das=?',
                        (job['id'],job['cnpj'],job['period'],job['das'])).fetchall()
    return inspect_pair(dict(rows), header=True)[0]


def document_path(job_id, kind):
    """Use the primary key even for jobs outside the 400 most recent packages."""
    if not isinstance(job_id, str) or not job_id or kind not in ('receipt','guide'):
        return None
    with closing(connect()) as db:
        row = db.execute('SELECT path FROM documents WHERE job=? AND kind=?', (job_id,kind)).fetchone()
    if row and accessible(row[0], header=True):
        return Path(row[0])
    return None


def documents():
    with closing(connect()) as db:
        rows=db.execute('''SELECT job,kind,cnpj,period,das,path,stamp,company FROM documents
            WHERE job IN (SELECT job FROM documents GROUP BY job ORDER BY MAX(stamp) DESC,job LIMIT 400)
            ORDER BY stamp DESC,job''').fetchall()
    groups={}
    for job,kind,cnpj,period,das,path,stamp,company in rows:
        entry=groups.setdefault(job,dict(id=job,cnpj=cnpj,companyName=company,period=period,das=das,stamp=stamp,files={}))
        entry['files'][kind]={'path':path,'available':False}
        if (cnpj,period,das) != (entry['cnpj'],entry['period'],entry['das']):
            entry['conflict']=True
    for entry in groups.values():
        if not entry.get('conflict'):
            files=entry['files']
            valid,_=inspect_pair({k:v['path'] for k,v in files.items()})
            for kind in valid:
                files[kind]['available']=True
    return list(groups.values())

def event(stage,detail='',job=''):
    with closing(connect()) as db, db:
        last=db.execute('SELECT job,stage,detail FROM events ORDER BY seq DESC LIMIT 1').fetchone()
        row=(str(job),str(stage),str(detail)[:3000])
        if last!=row:db.execute('INSERT INTO events(stamp,job,stage,detail) VALUES(?,?,?,?)',(time.time(),*row))

def events():
    with closing(connect()) as db:
        return db.execute('SELECT stamp,job,stage,detail FROM events ORDER BY seq DESC LIMIT 500').fetchall()

def pending():
    inbox=root().parent/'bridge-inbox'
    result=[]
    for p in inbox.glob('*.json'):
        try:
            data=json.loads(p.read_text(encoding='utf-8'))
            source=Path(data['path'])
            result.append((p.stat().st_mtime,source.name,str(source),'Pendente' if source.is_file() else 'Origem indisponível'))
        except (OSError,ValueError,KeyError,TypeError):
            result.append((0,p.name,'','Entrada inválida'))
    return sorted(result,reverse=True)

def safe_event(stage,detail='',job=''):
    try:event(stage,detail,job)
    except (OSError,sqlite3.Error):pass


def key_for(report):
    import re
    fields=dict(s.split(': ',1) for s in report.splitlines() if ': ' in s)
    key=fields.get('CNPJ','')+'|'+fields.get('Competência','')
    return key if re.fullmatch(r'\d{14}\|(?:0[1-9]|1[0-2])/\d{4}',key) else None

def set_state(report,state):
    key=key_for(report)
    if key:annotate(key,None,state)

def audit_row(key,name='',das='',status=None,*,revenue=None,declared=None):
    if not key:return
    with closing(connect()) as db, db:
        if status is None:
            db.execute('DELETE FROM audit WHERE key=?',(key,))
            db.execute('DELETE FROM stats_das WHERE key=?',(key,))
        else:
            stamp=time.time()
            db.execute('INSERT OR REPLACE INTO audit VALUES(?,?,?,?,?)',(key,name,das,status,stamp))
            db.execute('INSERT OR REPLACE INTO stats_das VALUES(?,?,?,?)',(key,revenue,declared,stamp))

def audits():
    with closing(connect()) as db:
        return [dict(id=key,cnpj=key.split('|')[0],period=key.split('|')[1],companyName=name,das=das,status=status,files={}) for key,name,das,status in db.execute('SELECT key,name,das,status FROM audit ORDER BY stamp DESC LIMIT 500')]
