import sqlite3
from pathlib import Path
from contextlib import contextmanager
import threading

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
        if version not in (0,1):
            raise RuntimeError('Versão do cache SAT incompatível')
        if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
            raise RuntimeError('Cache SAT com falha de integridade; preserve o arquivo')
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('PRAGMA synchronous=FULL')
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS state (cnpj TEXT PRIMARY KEY, nsu INTEGER, until REAL, status TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS docs (cnpj TEXT, nsu INTEGER, xml BLOB, PRIMARY KEY(cnpj,nsu))')
            db.execute('PRAGMA user_version=1')
        yield db
    finally:
        try:
            if db is not None: db.close()
        finally:
            _lock.release()
