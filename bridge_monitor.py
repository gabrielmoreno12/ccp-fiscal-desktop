"""Local monitoring journal; no portal commands."""
import os, sqlite3, time, json
from pathlib import Path
from contextlib import closing
from bridge_control import root

def connect():
    db=sqlite3.connect(root()/'monitor.sqlite3',timeout=3)
    db.execute('CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, stamp REAL, job TEXT, stage TEXT, detail TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS documents (job TEXT, kind TEXT, cnpj TEXT, period TEXT, das TEXT, path TEXT, stamp REAL, PRIMARY KEY(job,kind))')
    db.execute('CREATE TABLE IF NOT EXISTS annotations (job TEXT PRIMARY KEY, label TEXT, state TEXT)')
    if 'company' not in {r[1] for r in db.execute('PRAGMA table_info(documents)')}:
        db.execute("ALTER TABLE documents ADD COLUMN company TEXT DEFAULT ''")
    return db

def annotations():
    with closing(connect()) as db:
        return {job:dict(label=label,state=state) for job,label,state in db.execute('SELECT job,label,state FROM annotations')}

def annotate(job,label,state):
    import re
    if not isinstance(job,str) or not (re.fullmatch(r'[a-f0-9]{32}',job) or re.fullmatch(r'\d{14}\|(?:0[1-9]|1[0-2])/\d{4}',job)):
        raise ValueError('Registro inválido')
    if state not in ('Automática','Em revisão','Refazer','Arquivado'):raise ValueError('Situação inválida')
    with closing(connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO annotations VALUES (?,?,?)',(job,str(label)[:120],state))

def record_document(job,kind,path):
    if kind not in ('receipt','guide'):raise ValueError('Tipo inválido')
    with closing(connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO documents (job,kind,cnpj,period,das,path,stamp,company) VALUES (?,?,?,?,?,?,?,?)',
                   (job['id'],kind,job['cnpj'],job['period'],job['das'],str(path),time.time(),job.get('companyName','')))

def documents():
    with closing(connect()) as db:
        rows=db.execute('SELECT job,kind,cnpj,period,das,path,stamp,company FROM documents ORDER BY stamp DESC LIMIT 400').fetchall()
    groups={}
    for job,kind,cnpj,period,das,path,stamp,company in rows:
        entry=groups.setdefault(job,dict(id=job,cnpj=cnpj,companyName=company,period=period,das=das,stamp=stamp,files={}))
        entry['files'][kind]={'path':path,'available':Path(path).is_file()}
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
