"""Local monitoring journal; no portal commands."""
import os, sqlite3, time, json
from pathlib import Path
from contextlib import closing
from bridge_control import root

def connect():
    db=sqlite3.connect(root()/'monitor.sqlite3',timeout=3)
    db.execute('CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, stamp REAL, job TEXT, stage TEXT, detail TEXT)')
    return db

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
