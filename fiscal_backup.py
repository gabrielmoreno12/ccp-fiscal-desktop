"""Local, versioned snapshots. Never include credentials or runnable Bridge commands."""
from contextlib import closing
from datetime import datetime
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
import time
import uuid

import bridge_control
import invoice_queue
import registry

MONITOR='monitor.sqlite3'
ASSISTED='pgdas_assisted.sqlite3'
SAT='sat.sqlite'
REINF='reinf.sqlite'
LEDGER='bloqueios.json'
PREFS={'configuracoes.json':('out','env','cnpj'),'aparencia.json':('theme','size','channel','density')}
LABELS={'empresas.json':'Cadastro de empresas', 'configuracoes.json':'Pasta, ambiente e CNPJ',
        'aparencia.json':'Aparência', invoice_queue.FILE:'Fila de consultas NFS-e',
        MONITOR:'Histórico, estatísticas e fila PGDAS-D', SAT:'Cache SAT',
        ASSISTED:'Histórico de declarações assistidas', REINF:'Registro EFD-Reinf',
        LEDGER:'Bloqueios de envio'}
TABLES={MONITOR:('events','documents','annotations','audit','stats_das','stats_xml','stats_nfse'),
        ASSISTED:('assisted',),SAT:('docs','doc_index','state'),
        REINF:('attempts','event_results','leases','r1000_periodos',
               'r1000_consultas','r1000_marcacoes','batch_leases','batch_items',
               'batch_stages')}
LOCK=re.compile(r'envio-[0-9]{14}-(?:0[1-9]|1[0-2])-[0-9]{4}(?:-historico-[a-f0-9]{32})?\.json')
MANIFEST='manifesto.json'
LOG=logging.getLogger('ccp.fiscal_backup')
ORPHAN_AGE=3600
TMP_DIR=re.compile(r'\.(?:manual|diario|anterior)-\d{8}-\d{6}-[a-f0-9]{8}\.tmp')
LEGACY_TMP=re.compile(r'\.criando-[A-Za-z0-9_-]+')


class BackupCancelled(Exception):
    """Raised when a snapshot is cancelled between stages."""


def folder(base):
    return base/'Backups'/'Fiscal'


def _cancelled(cancel):
    if cancel is not None and cancel.is_set():
        raise BackupCancelled('Backup cancelado')


def _fsync_file(path):
    path=Path(path)
    try:
        # Windows requires a writable handle for os.fsync.
        with path.open('r+b') as stream:
            os.fsync(stream.fileno())
    except OSError as exc:
        LOG.warning('Falha ao sincronizar arquivo de backup %s: %s', path.name, type(exc).__name__)
        raise


def _fsync_dir(path):
    try:
        fd=os.open(path,os.O_RDONLY)
    except OSError as exc:
        LOG.info('Sincronização de pasta de backup indisponível: %s', type(exc).__name__)
        return
    try:
        os.fsync(fd)
    except OSError as exc:
        LOG.info('Sincronização de pasta de backup indisponível: %s', type(exc).__name__)
    finally:
        os.close(fd)


def temps_remain(base, destination=None):
    root=Path(destination) if destination is not None else folder(base)
    if not root.is_dir():
        return False
    try:
        names=[p.name for p in root.iterdir()]
    except OSError:
        return True
    return any(TMP_DIR.fullmatch(name) or LEGACY_TMP.fullmatch(name) for name in names)


def cleanup_orphans(base, *, max_age=ORPHAN_AGE, backup_running=False):
    """Remove only this application's leftover temp backup folders."""
    if backup_running:
        return []
    root=folder(base)
    if not root.is_dir():
        return []
    removed=[]
    now=time.time()
    try:
        entries=list(root.iterdir())
    except OSError as exc:
        LOG.warning('Não foi possível listar temporários de backup: %s', type(exc).__name__)
        return []
    for path in entries:
        name=path.name
        if not (TMP_DIR.fullmatch(name) or LEGACY_TMP.fullmatch(name)):
            continue
        if path.is_symlink() or getattr(path,'is_junction',lambda:False)():
            continue
        if not path.is_dir():
            continue
        try:
            age=now-path.stat().st_mtime
        except OSError:
            continue
        if age<max_age:
            continue
        _discard(path)
        if not path.exists():
            removed.append(name)
    if removed:
        LOG.info('Backup: removidos %d temporários órfãos', len(removed))
    return removed


def _discard(path):
    if path is None:
        return
    try:
        if path.is_symlink() or path.is_file():
            path.unlink(missing_ok=True)
        elif path.is_dir():
            shutil.rmtree(path,ignore_errors=True)
    except OSError:
        pass


def digest(path):
    result=sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):result.update(chunk)
    return result.hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def filtered(path):
    data=read(path)
    return {k:data[k] for k in PREFS[path.name] if k in data and type(data[k]) in (int,str)}


def location(base,name):
    return (base/'bridge-control' if name==MONITOR else base)/name


def source_db(path):
    db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
    db.execute('PRAGMA trusted_schema=OFF')
    return db


def database_copy(src,dst,cancel=None):
    deadline=time.monotonic()+120
    def progress(*args):
        _cancelled(cancel)
        if time.monotonic()>deadline:raise TimeoutError('Banco ocupado')
    with closing(source_db(src)) as source,closing(sqlite3.connect(dst)) as target:
        source.backup(target,pages=512,progress=progress)
        target.execute('PRAGMA journal_mode=DELETE')
    _fsync_file(dst)


def verify(path):
    manifest=path/MANIFEST
    if (path.is_symlink() or getattr(path,'is_junction',lambda:False)() or manifest.is_symlink()
            or not manifest.is_file() or manifest.stat().st_size>65536):
        raise ValueError('Manifesto de backup ausente ou inválido')
    header=read(manifest)
    if not isinstance(header,dict):
        raise ValueError('Manifesto de backup inválido')
    files=header.get('files')
    if not isinstance(files,dict) or header.get('format')!='ccp-1' or not files or not set(files)<=LABELS.keys() or LEDGER not in files:
        raise ValueError('Formato de backup incompatível')
    for name,expected in files.items():
        file=path/name
        if file.is_symlink() or not file.is_file() or digest(file)!=expected:
            raise ValueError('Arquivo ausente ou alterado — '+name)
        if name in TABLES:
            for suffix in ('-wal','-shm','-journal'):
                extra=path/(name+suffix)
                if extra.exists() or extra.is_symlink():
                    raise ValueError('Cópia contém arquivos auxiliares do banco')
            with closing(source_db(file)) as db:
                tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                required=set(TABLES[name])
                # Old copies predate the Reinf registry tables; restore still has to accept them.
                if name==REINF:
                    legacy={'attempts','event_results','leases','r1000_periodos','sqlite_sequence'}
                    if tables and not tables<=required|{'sqlite_sequence'}:
                        raise ValueError('Banco de dados inválido')
                    if tables and not tables<=legacy and not required<=tables:
                        raise ValueError('Banco de dados inválido')
                elif not required<=tables:
                    raise ValueError('Banco de dados inválido')
                if (db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]
                    or db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view')").fetchone()):
                    raise ValueError('Banco de dados inválido')
        elif name=='empresas.json':registry.load(file)
        elif name==invoice_queue.FILE:invoice_queue.read(path)
        elif name in PREFS:
            if filtered(file)!=read(file):raise ValueError('Configurações inválidas')
        elif name==LEDGER:
            locks=read(file)
            if not isinstance(locks,dict):raise ValueError('Bloqueios inválidos')
            for key,value in locks.items():
                if not LOCK.fullmatch(key) or not isinstance(value,dict):raise ValueError('Bloqueio inválido')
    return files


def snapshot(base,kind='manual',destination=None,*,omit=None,cancel=None):
    root=destination or folder(base)
    root.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now().strftime('%Y%m%d-%H%M%S')
    final=root/f'{kind}-{stamp}-{uuid.uuid4().hex[:8]}'
    work=root/f'.{final.name}.tmp'
    published=False
    try:
        _cancelled(cancel)
        work.mkdir()
        for name in LABELS:
            _cancelled(cancel)
            src=location(base,name)
            if name in (LEDGER,omit) or not src.is_file():continue
            if src.is_symlink():raise ValueError('Link não permitido')
            if name in TABLES:database_copy(src,work/name,cancel)
            elif name in PREFS:bridge_control.write(work/name,filtered(src))
            else:
                shutil.copyfile(src,work/name)
                _fsync_file(work/name)
        locks={}
        for p in (base/'bridge-control').glob('envio-*.json'):
            _cancelled(cancel)
            if LOCK.fullmatch(p.name):
                if p.is_symlink():raise ValueError('Link não permitido')
                locks[p.name]=read(p)
        bridge_control.write(work/LEDGER,locks)
        files={p.name:digest(p) for p in work.iterdir()}
        bridge_control.write(work/MANIFEST,dict(format='ccp-1',files=files))
        for item in work.iterdir():
            if item.is_file() and not item.is_symlink():
                _fsync_file(item)
        _fsync_dir(work)
        verify(work)
        _cancelled(cancel)
        os.replace(work,final)
        published=True
        _fsync_dir(root)
        return final
    except Exception:
        if not published:
            _discard(work)
            if final.exists() and not (final/MANIFEST).is_file():
                _discard(final)
        raise


def signature(path):
    return tuple(sorted((p.name,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_ino)
                        for p in path.iterdir() for st in [p.lstat()]))


def daily(base, cache=None, cancel=None):
    """The hourly timer can reuse validation only for an unchanged snapshot.
    Restores always perform full verification independently.
    """
    _cancelled(cancel)
    root=folder(base)
    today=datetime.now().strftime('%Y%m%d')
    for path in sorted(root.glob('diario-'+today+'-*'),reverse=True):
        if path.is_symlink() or getattr(path,'is_junction',lambda:False)():
            continue
        try:
            before=signature(path)
            if cache is not None and cache.get(path)==before:
                return
            verify(path)
            if signature(path)!=before:
                continue
        except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, RecursionError):
            continue
        if cache is not None:
            cache.clear()
            cache[path]=before
        return
    snapshot(base,'diario',cancel=cancel)
    copies=sorted((p for p in root.glob('diario-*') if re.fullmatch(r'diario-\d{8}-\d{6}-[a-f0-9]{8}',p.name)
                   and p.is_dir() and not p.is_symlink()),reverse=True)
    # Two attempts on the same day must not evict another recovery date.
    keep=set(sorted({p.name[7:15] for p in copies}, reverse=True)[:7])
    for old in copies:
        if old.name[7:15] in keep:continue
        if getattr(old,'is_junction',lambda:False)():continue
        if (old/MANIFEST).is_file() and all(f.name in {*LABELS,MANIFEST} and f.is_file() and not f.is_symlink() for f in old.iterdir()):
            shutil.rmtree(old)


def merge_locks(base,path):
    root=base/'bridge-control'
    root.mkdir(exist_ok=True)
    for name,value in read(path/LEDGER).items():
        if not LOCK.fullmatch(name):raise ValueError('Nome de bloqueio inválido')
        try:
            with (root/name).open('x',encoding='utf-8') as f:json.dump(value,f)
        except FileExistsError:pass


def table_info(db,table):
    rows=list(db.execute(f'PRAGMA table_info({table})'))
    names=[row[1] for row in rows]
    if not names or not all(re.fullmatch('[a-z_]+',x) for x in names):
        raise ValueError('Tabela inválida')
    return rows


def source_has_table(src,table):
    return bool(src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone())


def merge_table(src,db,table,suffix=''):
    """Insert backup rows using columns present in both schemas.

    Columns added after the snapshot stay NULL or take the current default, so
    older copies remain restorable after a schema migration.
    """
    target=table_info(db,table)
    source={row[1] for row in table_info(src,table)}
    fields=[row[1] for row in target if row[1] in source]
    if not fields:raise ValueError('Tabela inválida')
    for _cid,name,_typ,notnull,default,pk in target:
        if name not in source and notnull and default is None and not pk:
            raise ValueError('Tabela inválida')
    if suffix and not {'cnpj','period','transmitted'}<=set(fields):
        raise ValueError('Tabela inválida')
    cols=','.join(fields)
    marks=','.join('?' for _ in fields)
    sql=f'INSERT OR IGNORE INTO {table} ({cols}) VALUES ({marks}){suffix}'
    db.executemany(sql,src.execute(f'SELECT {cols} FROM {table}'))


def merge_db(base,path,name):
    """Copy data into application-owned schemas, retaining current keys and send history."""
    from bridge_monitor import initialize
    from pgdas_assisted import History
    from sat_storage import sat_database
    target=location(base,name)
    if name==ASSISTED:History(target)
    if name==SAT:
        context=sat_database(base)
    elif name==REINF:
        from reinf_api.store import connect as reinf_connect
        context=reinf_connect(base)
    else:
        context=closing(sqlite3.connect(target,timeout=5))
    with closing(source_db(path/name)) as src,context as db:
        if name==MONITOR:initialize(db)
        with db:
            db.execute('BEGIN IMMEDIATE')
            tables=TABLES[name]
            if name==MONITOR and source_has_table(src,'pgdas_runs'):
                import pgdas_history
                db.execute(pgdas_history.SCHEMA)
                tables+=('pgdas_runs',)
            if name==MONITOR and source_has_table(src,'validated_pdf'):
                tables+=('validated_pdf',)
            required=set(TABLES[name])
            for table in tables:
                if not source_has_table(src,table):
                    if table in required and name!=REINF:raise ValueError('Banco de dados inválido')
                    continue
                suffix=' ON CONFLICT(cnpj,period) DO UPDATE SET transmitted=1 WHERE excluded.transmitted=1' if table=='assisted' else ''
                merge_table(src,db,table,suffix)
            if name==REINF:
                from reinf_api.store import mark_uncertain_on_restore
                mark_uncertain_on_restore(db)
            if name==MONITOR and source_has_table(src,'pending_lot'):
                from lot_store import SCHEMA
                db.execute(SCHEMA)
                needed={'seq','cnpj','period','fingerprint','folder','phase','job','das'}
                if not needed<={row[1] for row in table_info(src,'pending_lot')}:
                    raise ValueError('Tabela inválida')
                if not db.execute('SELECT 1 FROM pending_lot').fetchone():
                    # A historical snapshot cannot prove that a waiting item has never run.
                    rows=src.execute("SELECT seq,cnpj,period,fingerprint,folder,CASE WHEN phase='waiting' THEN 'review' ELSE phase END,job,das FROM pending_lot")
                    db.executemany('INSERT INTO pending_lot VALUES (?,?,?,?,?,?,?,?)',rows)


def restore(base,path,name):
    if name not in verify(path):raise ValueError('Item ausente no backup')
    damaged=None
    local=location(base,name)
    if local.is_symlink():raise ValueError('Link não permitido')
    if name in ('empresas.json', invoice_queue.FILE, 'aparencia.json') and local.exists():
        try:
            if name=='empresas.json':registry.load(local)
            elif name==invoice_queue.FILE:invoice_queue.read(base)
            else:filtered(local)
        except (TypeError,AttributeError,ValueError,KeyError):
            damaged=name
            root=folder(base)/'Recuperacao'
            root.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(local,root/(uuid.uuid4().hex+'-'+name))
    if name==invoice_queue.FILE and not damaged:
        saved=invoice_queue.read(base)
        if saved and invoice_queue.pending(saved):raise ValueError('Há consultas pendentes. Conclua ou descarte a fila atual antes de restaurar.')
    previous=snapshot(base,'anterior',omit=damaged)
    if name in (MONITOR,ASSISTED,LEDGER):merge_locks(base,path)
    if name in TABLES:merge_db(base,path,name)
    elif name=='empresas.json':registry.save(base/name,registry.load(path/name))
    elif name in PREFS:
        current=read(base/name) if not damaged and (base/name).exists() else {}
        current.update(filtered(path/name))
        bridge_control.write(base/name,current)
    elif name==invoice_queue.FILE:invoice_queue.save(base,invoice_queue.read(path))
    return previous
