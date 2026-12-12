import sqlite3
from pathlib import Path
from contextlib import contextmanager
import threading
import os, tempfile, time
from defusedxml.ElementTree import fromstring

_lock=threading.Lock()

@contextmanager
def sat_database(base):
    # The desktop already enforces a single process; this also serializes threads.
    if not _lock.acquire(blocking=False):
        raise RuntimeError('Outra operação SAT está em andamento')
    db=None
    try:
        db=sqlite3.connect(str(Path(base)/'sat.sqlite'),timeout=10)
        db.execute('PRAGMA busy_timeout=10000')
        version=db.execute('PRAGMA user_version').fetchone()[0]
        if version not in (0,1,2):
            raise RuntimeError('Versão do cache SAT incompatível')
        if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
            raise RuntimeError('Cache SAT com falha de integridade; preserve o arquivo')
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('PRAGMA synchronous=FULL')
        if version<2 and db.execute('SELECT count(*) FROM sqlite_master WHERE type="table" AND name="docs"').fetchone()[0]:
            backup_database(db,base,force=True)
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS state (cnpj TEXT PRIMARY KEY, nsu INTEGER, until REAL, status TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS docs (cnpj TEXT, nsu INTEGER, xml BLOB, PRIMARY KEY(cnpj,nsu))')
            db.execute('CREATE TABLE IF NOT EXISTS doc_index (cnpj TEXT, nsu INTEGER, period TEXT, PRIMARY KEY(cnpj,nsu))')
            db.execute('CREATE INDEX IF NOT EXISTS doc_period ON doc_index(cnpj,period,nsu)')
            db.execute('PRAGMA user_version=2')
        yield db
    finally:
        try:
            if db is not None: db.close()
        finally:
            _lock.release()


def backup_database(db,base,force=False):
    root=Path(base)/'sat_backups'
    root.mkdir(exist_ok=True)
    target=root/'sat-latest.sqlite'
    if not force and target.exists() and time.time()-target.stat().st_mtime<86400:
        return
    fd,tmp=tempfile.mkstemp(dir=root,suffix='.tmp')
    os.close(fd)
    try:
        dest=sqlite3.connect(tmp)
        try:
            db.backup(dest)
            if dest.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
                raise RuntimeError('Backup SAT inválido')
        finally: dest.close()
        os.replace(tmp,target)
    finally: Path(tmp).unlink(missing_ok=True)

def index_documents(db,cnpj):
    # Events and unrecognized documents stay visible to all periods.
    with db:
        for nsu,xml in db.execute('SELECT d.nsu,d.xml FROM docs d LEFT JOIN doc_index i ON i.cnpj=d.cnpj AND i.nsu=d.nsu WHERE d.cnpj=? AND i.nsu IS NULL',(cnpj,)):
            root=fromstring(xml)
            ide=root.find('./{*}NFe/{*}infNFe/{*}ide')
            period='' if ide is None else (ide.findtext('{*}dhEmi') or ide.findtext('{*}dEmi') or '')[:7]
            db.execute('INSERT INTO doc_index VALUES (?,?,?)',(cnpj,nsu,period))

def period_documents(db,cnpj,period):
    index_documents(db,cnpj)
    return db.execute('SELECT d.xml FROM doc_index i JOIN docs d ON d.cnpj=i.cnpj AND d.nsu=i.nsu WHERE i.cnpj=? AND i.period IN (?,?) ORDER BY d.nsu',(cnpj,period,''))
