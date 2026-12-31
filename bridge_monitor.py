"""Local monitoring journal; no portal commands."""
import os, sqlite3, time, json, hashlib
from pathlib import Path
from contextlib import closing
from bridge_control import root
from archive_checks import accessible, inspect_pair

DEFAULT_MAX_WAIT=10.0
UI_MAX_WAIT=2.0

def is_busy(exc):
    message=str(exc).lower()
    return 'locked' in message or 'busy' in message

def _deadline(max_wait):
    if max_wait is None:
        max_wait=DEFAULT_MAX_WAIT
    return time.monotonic()+float(max_wait)

def _remaining(deadline):
    return deadline-time.monotonic()

def _apply_busy_timeout(db, deadline):
    remaining=_remaining(deadline)
    if remaining<=0:
        raise sqlite3.OperationalError('database is locked')
    db.execute('PRAGMA busy_timeout=%d'%max(1,int(remaining*1000)))

def connect(*, max_wait=None):
    deadline=_deadline(max_wait)
    last=None
    while True:
        remaining=_remaining(deadline)
        if remaining<=0:
            if last is not None:raise last
            raise sqlite3.OperationalError('database is locked')
        db=sqlite3.connect(root()/'monitor.sqlite3',timeout=remaining)
        try:
            _apply_busy_timeout(db, deadline)
            return initialize(db, deadline)
        except Exception as exc:
            db.close()
            if isinstance(exc, sqlite3.OperationalError) and is_busy(exc) and _remaining(deadline)>0:
                last=exc
                time.sleep(min(0.05, max(0.0, _remaining(deadline))))
                continue
            raise

_MONITOR_TABLES={'events','documents','annotations','audit','stats_das','stats_xml','stats_nfse','validated_pdf'}

def _schema_ready(db):
    tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not _MONITOR_TABLES<=tables:
        return False
    indexes={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    if 'documents_by_stamp' not in indexes:
        return False
    return 'company' in {row[1] for row in db.execute('PRAGMA table_info(documents)')}

def initialize(db, deadline=None):
    # Readers must keep working while another connection holds BEGIN IMMEDIATE.
    # Take the reserved lock only when the schema still has to be created or migrated.
    if deadline is None:
        deadline=_deadline(None)
    last=None
    while True:
        try:
            _apply_busy_timeout(db, deadline)
            if _schema_ready(db):
                return db
            db.execute('BEGIN IMMEDIATE')
            if not _schema_ready(db):
                db.execute('CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, stamp REAL, job TEXT, stage TEXT, detail TEXT)')
                db.execute('CREATE TABLE IF NOT EXISTS documents (job TEXT, kind TEXT, cnpj TEXT, period TEXT, das TEXT, path TEXT, stamp REAL, PRIMARY KEY(job,kind))')
                db.execute('CREATE INDEX IF NOT EXISTS documents_by_stamp ON documents(stamp DESC,job,kind)')
                db.execute('CREATE TABLE IF NOT EXISTS annotations (job TEXT PRIMARY KEY, label TEXT, state TEXT)')
                if 'company' not in {r[1] for r in db.execute('PRAGMA table_info(documents)')}:
                    db.execute("ALTER TABLE documents ADD COLUMN company TEXT DEFAULT ''")
                db.execute('CREATE TABLE IF NOT EXISTS audit (key TEXT PRIMARY KEY, name TEXT, das TEXT, status TEXT, stamp REAL)')
                db.execute('CREATE TABLE IF NOT EXISTS stats_das (key TEXT PRIMARY KEY, revenue TEXT, declared TEXT, stamp REAL)')
                db.execute('CREATE TABLE IF NOT EXISTS stats_xml (key TEXT PRIMARY KEY, exported INTEGER)')
                db.execute('CREATE TABLE IF NOT EXISTS stats_nfse (key TEXT PRIMARY KEY, name TEXT, normal TEXT, issued INTEGER, valid INTEGER, cancelled INTEGER, retained INTEGER, stamp REAL)')
                db.execute('CREATE TABLE IF NOT EXISTS validated_pdf (job TEXT,kind TEXT,digest TEXT,PRIMARY KEY(job,kind))')
            db.commit()
            return db
        except sqlite3.OperationalError as exc:
            last=exc
            try: db.rollback()
            except sqlite3.Error: pass
            if not is_busy(exc):
                raise
            remaining=_remaining(deadline)
            if remaining<=0:
                raise
            time.sleep(min(0.05, remaining))
    raise last

def annotations(keys=None, *, max_wait=None):
    with closing(connect(max_wait=max_wait)) as db:
        sql='SELECT job,label,state FROM annotations'
        if keys is None:rows=db.execute(sql)
        else:
            ids=list(keys)
            rows=[]
            for start in range(0,len(ids),500):
                batch=ids[start:start+500]
                rows.extend(db.execute(sql+' WHERE job IN ('+','.join('?' for _ in batch)+')',batch))
        return {job:dict(label=label,state=state) for job,label,state in rows}

def annotate(job,label,state, *, max_wait=None):
    import re
    if not isinstance(job,str) or not (re.fullmatch(r'[a-f0-9]{32}',job) or re.fullmatch(r'\d{14}\|(?:0[1-9]|1[0-2])/\d{4}',job)):
        raise ValueError('Registro inválido')
    if state not in ('Automática','Em revisão','Refazer','Arquivado','Pendente','Bloqueado','Disponível para envio de DAS'):raise ValueError('Situação inválida')
    with closing(connect(max_wait=max_wait)) as db, db:
        if label is None:
            db.execute("INSERT INTO annotations VALUES (?,'',?) ON CONFLICT(job) DO UPDATE SET state=excluded.state",(job,state))
        else:
            db.execute('INSERT OR REPLACE INTO annotations VALUES (?,?,?)',(job,str(label)[:120],state))

def digest(path):
    try:
        if not accessible(path):return None
        with Path(path).open('rb') as src:
            return hashlib.file_digest(src,'sha256').hexdigest()
    except OSError:return None

def record_document(job,kind,path,expected=None):
    record_documents(job,{kind:path},expected={kind:expected} if expected else None)

def record_documents(job,files,expected=None):
    """Commit a recovered pair together so a failed write cannot mix revisions."""
    if not files or not set(files)<={'receipt','guide'}:raise ValueError('Tipo inválido')
    stamp=time.time()
    digests={kind:digest(path) for kind,path in files.items()}
    if expected and (not all(digests.values()) or digests!=expected):raise ValueError('PDF modificado após validação')
    with closing(connect()) as db, db:
        db.executemany('INSERT OR REPLACE INTO validated_pdf VALUES(?,?,?)',
                       [(job['id'],k,v) for k,v in digests.items()])
        db.executemany('INSERT OR REPLACE INTO documents (job,kind,cnpj,period,das,path,stamp,company) VALUES (?,?,?,?,?,?,?,?)',
                       [(job['id'],kind,job['cnpj'],job['period'],job['das'],str(path),stamp,job.get('companyName',''))
                        for kind,path in files.items()])

def reuse_receipt(job, folder):
    """Bind only the unchanged receipt of the original submission to recovery."""
    with closing(connect()) as db:
        row = db.execute("""SELECT d.path, v.digest FROM documents d
            JOIN validated_pdf v ON v.job=d.job AND v.kind=d.kind
            WHERE d.job=? AND d.kind='receipt' AND d.cnpj=? AND d.period=? AND d.das=?""",
            (job['originalId'], job['cnpj'], job['period'], job['das'])).fetchone()
    if not row or not row[1]:
        return False
    path = Path(row[0])
    if (not accessible(path, header=True) or path.is_symlink()
            or path.resolve().parent != Path(folder).resolve() or digest(path) != row[1]):
        return False
    record_document(job, 'receipt', path, expected=row[1])
    return True


def required_documents(job):
    # A persisted lot retains the canonical DAS amount but not the revenue.
    # Only confirmed no-movement jobs may be dispatched with DAS 0.00.
    if job.get('das') == '0.00' and (job.get('phase') == 'review' or (job.get('revenue') == '0.00' and job.get('noMovement') is True)):
        return {'receipt'}
    return {'receipt', 'guide'}


def archived_kinds(job, *, max_wait=None):
    with closing(connect(max_wait=max_wait)) as db:
        rows=db.execute('SELECT kind,path FROM documents WHERE job=? AND cnpj=? AND period=? AND das=?',
                        (job['id'],job['cnpj'],job['period'],job['das'])).fetchall()
        saved=dict(db.execute('SELECT kind,digest FROM validated_pdf WHERE job=?',(job['id'],)))
    paths=dict(rows)
    valid=inspect_pair(paths,header=True)[0]
    return {k for k in valid if saved.get(k) and digest(paths[k])==saved[k]}

def reconcile_recovery(job):
    original=job.get('originalId')
    if not original or archived_kinds(job)!=required_documents(job):return False
    with closing(connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pending_lot'").fetchone():return False
        row=db.execute("SELECT folder FROM pending_lot WHERE phase='review' AND job=? AND cnpj=? AND period=? AND das=? AND fingerprint=?",
          (original,job['cnpj'],job['period'],job['das'],job['fingerprint'])).fetchone()
        if not row:return False
        files=db.execute('SELECT d.path FROM documents d WHERE d.job=?',(job['id'],)).fetchall()
        if len(files)!=2 or not all(Path(p).resolve().is_relative_to(Path(row[0]).resolve()) for p, in files):return False
        db.execute("UPDATE pending_lot SET job=? WHERE job=? AND phase='review'",(job['id'],original))
        return True


def document_path(job_id, kind):
    """Use the primary key even for jobs outside the 400 most recent packages."""
    if not isinstance(job_id, str) or not job_id or kind not in ('receipt','guide'):
        return None
    with closing(connect()) as db:
        row = db.execute('SELECT path FROM documents WHERE job=? AND kind=?', (job_id,kind)).fetchone()
        saved=db.execute('SELECT digest FROM validated_pdf WHERE job=? AND kind=?',(job_id,kind)).fetchone()
    if row and accessible(row[0], header=True) and (not saved or digest(row[0])==saved[0]):
        return Path(row[0])
    return None


def documents(*,header=False, max_wait=None):
    with closing(connect(max_wait=max_wait)) as db:
        rows=db.execute('''SELECT job,kind,cnpj,period,das,path,stamp,company FROM documents
            WHERE job IN (SELECT job FROM documents GROUP BY job ORDER BY MAX(stamp) DESC,job LIMIT 400)
            ORDER BY stamp DESC,job''').fetchall()
        ids=list({row[0] for row in rows})
        checks={(j,k):d for j,k,d in db.execute(
            'SELECT job,kind,digest FROM validated_pdf WHERE job IN ('+','.join('?' for _ in ids)+')',ids)} if ids else {}
    groups={}
    for job,kind,cnpj,period,das,path,stamp,company in rows:
        entry=groups.setdefault(job,dict(id=job,cnpj=cnpj,companyName=company,period=period,das=das,stamp=stamp,files={}))
        entry['files'][kind]={'path':path,'available':False,'stamp':stamp}
        if (cnpj,period,das) != (entry['cnpj'],entry['period'],entry['das']):
            entry['conflict']=True
    for entry in groups.values():
        if not entry.get('conflict'):
            files=entry['files']
            valid,_=inspect_pair({k:v['path'] for k,v in files.items()},header=header)
            for kind in valid:
                file=files[kind]
                saved=checks.get((entry['id'],kind))
                try:
                    changed=Path(file['path']).stat().st_mtime>file['stamp']
                    file['available']=not saved or not changed or digest(file['path'])==saved
                except OSError:pass
    return list(groups.values())

def event(stage,detail='',job=''):
    with closing(connect()) as db, db:
        last=db.execute('SELECT job,stage,detail FROM events ORDER BY seq DESC LIMIT 1').fetchone()
        row=(str(job),str(stage),str(detail)[:3000])
        if last!=row:db.execute('INSERT INTO events(stamp,job,stage,detail) VALUES(?,?,?,?)',(time.time(),*row))

def events(*, max_wait=None):
    with closing(connect(max_wait=max_wait)) as db:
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

def set_state(report,state, *, max_wait=None):
    key=key_for(report)
    if key:annotate(key,None,state, max_wait=max_wait)

def audit_row(key,name='',das='',status=None,*,revenue=None,declared=None, max_wait=None):
    if not key:return
    with closing(connect(max_wait=max_wait)) as db, db:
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
